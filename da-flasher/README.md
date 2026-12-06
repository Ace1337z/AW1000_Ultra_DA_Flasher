# da-flasher — AW1000 Ultra DA Web Flasher (host/PC)

Component 1 of the brief. A local web app that drives the MediaTek
preloader/Download-Agent over USB to **back up**, **read**, and **switch
A/B slots** on the Arcadyan AW1000 Ultra (MT6890 / T750), at power-on,
before any OS runs.

> Status: **implementation of the host app.** The codec, safety policy,
> server, and UI are here and unit-tested. The mtkclient dependency
> (`mtk.py`, `DA.bin`, `preloader.img`) is **not** bundled — you point the
> server at your own copies. Nothing here has touched real hardware yet;
> run Phase 0 verification from the brief before trusting writes.

## What it does
- Detect the preloader/BROM device (usb `0e8d:2000`).
- `printgpt` — read the GPT / partition table.
- Full backup — dump all configured partitions to a dated folder +
  `manifest.json` + sha256.
- A/B slot tools — read/parse the `misc` record; set **trial**
  (success=0, one attempt then auto-fallback) or **commit**
  (success=1, no fallback) for slot A or B. Written via `wo` at
  misc offset `0x800`, length `0x10`.
- Restore — write back **allow-listed** partitions only, with
  confirmation, sha256, and read-back verify.
- Audit log — every operation appended to `audit.jsonl`.

## What it refuses (by design)
- **Never-write list:** `nvdata`, `proinfo`, `nvram`, `para`,
  `fibo_para`, `board_data`, `rootfs_sig`.
- **DA cannot write** `boot_a` ("Security deny for [boot_a]"). We extend
  the refusal to `boot_b` too — boot images belong on a running good slot
  via `dd`, not through the DA.
- Restore is restricted to an allow-list: `boot_b`, `rootfs_a`,
  `rootfs_b`, `misc`. Anything else is refused.
- Slot writes require an explicit confirm flag; the UI asks twice.

## Layout
```
da-flasher/
  slotmisc.py     # misc@0x800 A/B record codec (+ safety deny sets)
  mtkwrap.py      # subprocess wrapper around mtk.py (argv only, no shell)
  service.py      # backup/restore/slot ops + safety + audit log
  server.py       # FastAPI app + JSON API
  static/index.html
  run.sh          # launcher
  tests/test_slotmisc.py
  requirements.txt
```

## Install
```
pip install -r requirements.txt     # fastapi, uvicorn, pydantic, pytest
```
You also need **mtkclient** somewhere on disk, plus its `DA.bin`
(Download-Agent) and `preloader.img`. Set `PYTHONPATH` to the vendor deps
the parent project uses.

## Run
```
./run.sh /path/to/mtkclient /path/to/DA.bin /path/to/preloader.img 8080
```
Open **http://127.0.0.1:8080**.

Env knobs:
- `DA_STATE` (default `/tmp/da-flasher`) — audit log + scratch.
- `DA_BACKUPS` (default `$DA_STATE/backups`) — backup destination.
- `DA_BACKUP_PARTS` — JSON array of partition names for full backup
  (e.g. `["boot_a","boot_b","rootfs_a","rootfs_b","misc"]`).

## API
| Method | Path | Purpose |
|---|---|---|
| GET  | `/api/detect` | preloader/BROM present? |
| GET  | `/api/gpt` | printgpt |
| GET  | `/api/slots` | read misc slot block |
| POST | `/api/slot` | `{slot:"a"|"b", commit:bool, confirmed:true}` |
| POST | `/api/backup` | full backup (needs `DA_BACKUP_PARTS`) |
| POST | `/api/restore` | `{part, src, confirmed:true}` |
| POST | `/api/reset` | reset device |
| GET  | `/api/audit?n=200` | audit log tail |
| GET  | `/api/denylist` | show never-write / da-cannot-write |

## Tests
```
python3 -m pytest tests/ -q
```
Codec unit tests pass against the known factory record
(`00414230 00000000 0f000101 0e030101`) and trial-A record (`0f010001`).

## Safety notes
- This tool never touches per-device or calibration partitions.
- Always keep one good A/B slot untouched. A trial that fails falls back
  automatically; a commit has no fallback.
- Every write is sha256'd on the way in and read-back verified where the
  DA allows reads.
- No vendor binaries or per-device calibration are committed here.

## Licence
GPL-2.0 (matches the brief). Do not redistribute vendor binaries or
calibration data.
