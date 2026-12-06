"""
DA Web Flasher — host/PC server (FastAPI).

Serves a local web UI and exposes a small JSON API that drives mtkclient
over USB against the AW1000 Ultra preloader/BROM (0e8d:2000).

Run:
    pip install fastapi uvicorn
    python3 server.py --workdir /path/to/mtkclient \
        --loader /path/to/DA.bin --preloader /path/to/preloader.img \
        --host 127.0.0.1 --port 8080

Then open http://127.0.0.1:8080

Safety: this server REFUSES writes to the never-write list and to boot_a
(by DA policy) / boot_b (extended). Slot (misc@0x800) writes require an
explicit confirm flag from the UI. Every operation is audit-logged.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import mtkwrap as mtk
from mtkwrap import MtkConfig, MtkError
import service
from service import Audit, SafetyError

app = FastAPI(title="AW1000 Ultra DA Web Flasher")

CFG: Optional[MtkConfig] = None
AUDIT: Optional[Audit] = None
STATE_DIR = os.environ.get("DA_STATE", "/tmp/da-flasher")
BACKUP_DIR = os.environ.get("DA_BACKUPS", os.path.join(STATE_DIR, "backups"))


def init(cfg: MtkConfig) -> None:
    global CFG, AUDIT
    CFG = cfg
    AUDIT = Audit(os.path.join(STATE_DIR, "audit.jsonl"))
    os.makedirs(BACKUP_DIR, exist_ok=True)
    os.makedirs(os.path.join(STATE_DIR, "tmp"), exist_ok=True)


# ---- request models ------------------------------------------------------

class ConfirmOp(BaseModel):
    confirmed: bool = False


class SlotOp(ConfirmOp):
    slot: str            # "a" or "b"
    commit: bool         # True=commit(success1), False=trial(success0)


class RestoreOp(ConfirmOp):
    part: str
    src: str             # path to image on host


# ---- helpers -------------------------------------------------------------

def _cfg() -> MtkConfig:
    if CFG is None:
        raise HTTPException(500, "server not initialised")
    return CFG


def _err(e: Exception) -> HTTPException:
    return HTTPException(400, str(e))


def _tmp() -> str:
    return os.path.join(STATE_DIR, "tmp")


# ---- routes --------------------------------------------------------------

@app.get("/")
def index():
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"))


@app.get("/api/detect")
def detect():
    try:
        return {"present": mtk.detect(_cfg())}
    except Exception as e:
        raise _err(e)


@app.get("/api/gpt")
def gpt():
    try:
        return {"output": mtk.printgpt(_cfg())}
    except MtkError as e:
        raise _err(e)


@app.get("/api/slots")
def slots():
    try:
        info = service.get_slots(_cfg(), _tmp())
        return {
            "active": info.active,
            "slot_a": info.slot_a,
            "slot_b": info.slot_b,
            "raw_hex": info.raw_hex,
        }
    except (MtkError, ValueError) as e:
        raise _err(e)


@app.post("/api/slot")
def set_slot(op: SlotOp):
    try:
        info = service.set_slot_write(
            _cfg(), _tmp(), op.slot, commit=op.commit,
            audit=AUDIT, confirmed=op.confirmed)
        AUDIT.log("api_slot", slot=op.slot, commit=op.commit)
        return {
            "active": info.active,
            "slot_a": info.slot_a,
            "slot_b": info.slot_b,
            "raw_hex": info.raw_hex,
        }
    except (SafetyError, MtkError, ValueError) as e:
        AUDIT.log("api_slot_refused" if isinstance(e, SafetyError) else "api_slot_error",
                  slot=op.slot, commit=op.commit, reason=str(e))
        raise _err(e)


@app.post("/api/backup")
def backup():
    # partition list comes from printgpt normally; here accept a caller-provided
    # list via env or default to a safe known set.
    try:
        parts = json.loads(os.environ.get("DA_BACKUP_PARTS", "[]"))
        if not parts:
            raise HTTPException(400, "no partition list; set DA_BACKUP_PARTS")
        dest = service.backup_all(_cfg(), BACKUP_DIR, parts, AUDIT)
        return {"dest": dest}
    except (SafetyError, MtkError) as e:
        raise _err(e)


@app.post("/api/restore")
def restore(op: RestoreOp):
    try:
        out = service.restore_part(_cfg(), op.part, op.src,
                                   AUDIT, op.confirmed)
        return {"ok": True, "output": out[-2000:]}
    except (SafetyError, MtkError) as e:
        AUDIT.log("api_restore_refused" if isinstance(e, SafetyError) else "api_restore_error",
                  part=op.part, reason=str(e))
        raise _err(e)


@app.post("/api/reset")
def reset():
    try:
        return {"output": mtk.reset(_cfg())}
    except MtkError as e:
        raise _err(e)


@app.get("/api/audit")
def audit_tail(n: int = 100):
    return {"entries": AUDIT.tail(n)}


@app.get("/api/denylist")
def denylist():
    from slotmisc import DENY_WRITE, DA_CANNOT_WRITE
    return {"never_write": sorted(DENY_WRITE),
            "da_cannot_write": sorted(DA_CANNOT_WRITE)}


# static
_static = os.path.join(os.path.dirname(__file__), "static")
if os.path.isdir(_static):
    app.mount("/static", StaticFiles(directory=_static), name="static")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True, help="dir containing mtk.py")
    ap.add_argument("--loader", required=True, help="DA.bin path")
    ap.add_argument("--preloader", required=True, help="preloader.img path")
    ap.add_argument("--deps", default=None, help="PYTHONPATH for vendor deps")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args()
    init(MtkConfig(workdir=a.workdir, loader=a.loader,
                   preloader=a.preloader, deps=a.deps))
    import uvicorn
    uvicorn.run(app, host=a.host, port=a.port)


if __name__ == "__main__":
    main()
