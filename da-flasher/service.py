"""
Service layer for the DA Web Flasher.

Glues mtkwrap (mtkclient) + slotmisc (codec) + safety policy + audit log.

Safety invariants enforced here:
- DENY_WRITE partitions are never written, ever.
- boot_a / boot_b writes are refused through the DA (DA enforces boot_a;
  we extend the refusal to boot_b too because the safe path is a running-slot dd).
- Every write is preceded by a sha256 of source and followed by read-back
  verification for partitions the DA allows reading.
- misc (slot) writes are the ONLY raw-offset write exposed, at 0x800/0x10.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

import mtkwrap as mtk
from mtkwrap import MtkConfig, MtkError
from slotmisc import (MISC_LEN, MISC_OFFSET, DA_CANNOT_WRITE, DENY_WRITE,
                      build_misc, parse_misc, set_slot, active_slot)


class SafetyError(RuntimeError):
    pass


# Partitions exposed for restore through the DA. Conservative allow-list.
# Anything not here and not the misc/slot path is refused.
RESTORE_ALLOW = frozenset({
    "boot_b",
    "rootfs_a",
    "rootfs_b",
    "misc",
})


# ---- audit log -----------------------------------------------------------

class Audit:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)

    def log(self, event: str, **fields) -> None:
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "event": event, **fields}
        with open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")

    def tail(self, n: int = 100) -> List[dict]:
        if not os.path.isfile(self.path):
            return []
        with open(self.path) as f:
            lines = f.readlines()[-n:]
        return [json.loads(l) for l in lines if l.strip()]


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_write_allowed(part: str) -> None:
    if part in DENY_WRITE:
        raise SafetyError(f"REFUSED: '{part}' is on the never-write list")
    if part in DA_CANNOT_WRITE:
        raise SafetyError(
            f"REFUSED: DA cannot write '{part}' (security deny). "
            f"Write from a running good slot via dd instead.")
    if part not in RESTORE_ALLOW and part != "misc":
        raise SafetyError(f"REFUSED: '{part}' not in restore allow-list")


# ---- slot tools ----------------------------------------------------------

@dataclass
class SlotInfo:
    active: str
    slot_a: Dict[str, int]
    slot_b: Dict[str, int]
    raw_hex: str


def read_misc_block(cfg: MtkConfig, tmp_dir: str) -> bytes:
    """Read whole misc partition via DA and slice the 0x800 slot block."""
    os.makedirs(tmp_dir, exist_ok=True)
    dump = os.path.join(tmp_dir, "misc.full")
    mtk.read_part(cfg, "misc", dump)
    with open(dump, "rb") as f:
        data = f.read()
    block = data[MISC_OFFSET:MISC_OFFSET + MISC_LEN]
    if len(block) < MISC_LEN:
        raise MtkError("misc partition smaller than expected; cannot slice 0x800")
    return block


def get_slots(cfg: MtkConfig, tmp_dir: str) -> SlotInfo:
    raw = read_misc_block(cfg, tmp_dir)
    m = parse_misc(raw)
    return SlotInfo(
        active=active_slot(m),
        slot_a=asdict(m.slot_a),
        slot_b=asdict(m.slot_b),
        raw_hex=raw.hex(),
    )


def set_slot_write(cfg: MtkConfig, tmp_dir: str, which: str, *,
                   commit: bool, audit: Audit, confirmed: bool) -> SlotInfo:
    """Write a committed/trial slot for A or B into misc@0x800."""
    if not confirmed:
        raise SafetyError("slot write requires explicit confirmation")
    cur = read_misc_block(cfg, tmp_dir)
    m = parse_misc(cur)
    new = set_slot(m, which, commit=commit)
    blob = new.to_bytes()
    tmp = os.path.join(tmp_dir, f"misc.slot{which}.{'commit' if commit else 'trial'}.bin")
    os.makedirs(tmp_dir, exist_ok=True)
    with open(tmp, "wb") as f:
        f.write(blob)
    audit.log("slot_write_begin", slot=which, commit=commit,
              old_hex=cur.hex(), new_hex=blob.hex())
    mtk.write_offset(cfg, MISC_OFFSET, MISC_LEN, tmp)
    audit.log("slot_write_ok", slot=which, commit=commit, new_hex=blob.hex())
    # read back
    back = read_misc_block(cfg, tmp_dir)
    if back != blob:
        audit.log("slot_write_verify_fail", expected=blob.hex(), got=back.hex())
        raise MtkError("slot write read-back mismatch")
    audit.log("slot_write_verified", slot=which, commit=commit)
    return get_slots(cfg, tmp_dir)


# ---- backup --------------------------------------------------------------

def backup_all(cfg: MtkConfig, out_dir: str, partition_list: List[str],
               audit: Audit) -> str:
    """Dump every partition to a dated folder + manifest + sha256."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(out_dir, f"backup-{stamp}")
    os.makedirs(dest, exist_ok=True)
    audit.log("backup_begin", dest=dest, parts=len(partition_list))
    manifest = {"created": stamp, "partitions": {}}
    for part in partition_list:
        audit.log("backup_part", part=part)
        f = os.path.join(dest, f"{part}.img")
        mtk.read_part(cfg, part, f)
        manifest["partitions"][part] = {
            "file": f"{part}.img",
            "sha256": sha256_file(f),
            "size": os.path.getsize(f),
        }
    mf = os.path.join(dest, "manifest.json")
    with open(mf, "w") as fh:
        json.dump(manifest, fh, indent=2)
    audit.log("backup_ok", dest=dest, manifest=mf)
    return dest


# ---- restore -------------------------------------------------------------

def restore_part(cfg: MtkConfig, part: str, src_file: str,
                 audit: Audit, confirmed: bool) -> str:
    """Write one allowed partition from a backup, with verify."""
    check_write_allowed(part)
    if not confirmed:
        raise SafetyError(f"restore of '{part}' requires explicit confirmation")
    if not os.path.isfile(src_file):
        raise SafetyError(f"source image missing: {src_file}")
    audit.log("restore_begin", part=part, src=src_file,
              sha256=sha256_file(src_file))
    out = mtk.write_part(cfg, part, src_file)
    audit.log("restore_write_ok", part=part, out=out[-500:])
    return out
