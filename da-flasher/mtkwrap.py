"""
Thin subprocess wrapper around mtkclient (mtk.py).

Ground-truth command shape (parent project):
    cd <workdir> && rm -f .state && PYTHONPATH=<deps> python3 mtk.py \
        --loader <DA.bin> --preloader <preloader.img> <command>
    commands: printgpt | r <part> <file> | w <part> <file>
              | wo <off> <len> <file> | reset | multi "wo ..."

We never shell out with a shell; argv list only. Device is the MediaTek
preloader/BROM (usb 0e8d:2000). Every invocation is logged by the caller.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import List, Optional, Sequence


class MtkError(RuntimeError):
    pass


@dataclass
class MtkConfig:
    workdir: str                  # dir containing mtk.py
    loader: str                   # DA.bin path
    preloader: str                # preloader.img path
    deps: Optional[str] = None    # PYTHONPATH for vendor deps
    python: str = "python3"
    timeout: int = 600            # seconds per operation


def _resolve(c: MtkConfig) -> str:
    mtk_py = os.path.join(c.workdir, "mtk.py")
    if not os.path.isfile(mtk_py):
        raise MtkError(f"mtk.py not found at {mtk_py}")
    for p in (c.loader, c.preloader):
        if not os.path.isfile(p):
            raise MtkError(f"required image missing: {p}")
    return mtk_py


def _env(c: MtkConfig) -> dict:
    env = dict(os.environ)
    if c.deps:
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{c.deps}:{existing}" if existing else c.deps
    return env


def _run(c: MtkConfig, args: Sequence[str], timeout: Optional[int] = None) -> str:
    mtk_py = _resolve(c)
    argv: List[str] = [c.python, mtk_py,
                       "--loader", c.loader,
                       "--preloader", c.preloader]
    argv.extend(args)
    try:
        proc = subprocess.run(
            argv,
            cwd=c.workdir,
            env=_env(c),
            capture_output=True,
            text=True,
            timeout=timeout or c.timeout,
        )
    except FileNotFoundError as e:
        raise MtkError(f"python/mtk.py not runnable: {e}") from e
    except subprocess.TimeoutExpired as e:
        raise MtkError(f"mtk timeout after {timeout or c.timeout}s: {e}") from e

    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        raise MtkError(f"mtk exit {proc.returncode}: {out[-2000:]}")
    return out


# ---- high level ops ------------------------------------------------------

def detect(c: MtkConfig) -> bool:
    """True if a preloader/BROM device is present on USB (0e8d:2000)."""
    if shutil.which("lsusb") is None:
        return False
    try:
        out = subprocess.run(["lsusb"], capture_output=True, text=True,
                             timeout=10).stdout
    except Exception:
        return False
    return "0e8d:2000" in out.lower()


def printgpt(c: MtkConfig) -> str:
    return _run(c, ["printgpt"])


def read_part(c: MtkConfig, part: str, out_file: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(out_file)) or ".", exist_ok=True)
    return _run(c, ["r", part, out_file])


def write_part(c: MtkConfig, part: str, in_file: str) -> str:
    return _run(c, ["w", part, in_file])


def write_offset(c: MtkConfig, off: int, length: int, in_file: str) -> str:
    """Raw write at byte offset, e.g. misc slot block at 0x800 len 0x10."""
    return _run(c, ["wo", str(off), str(length), in_file])


def read_offset(c: MtkConfig, off: int, length: int, out_file: str) -> str:
    # mtkclient exposes offset read via the same command set? No — offset ops
    # are write-only (wo). For offset reads we read the whole partition and
    # slice in Python (caller handles partition -> offset math).
    raise NotImplementedError(
        "offset read not supported by DA; read whole partition and slice")


def reset(c: MtkConfig) -> str:
    return _run(c, ["reset"])
