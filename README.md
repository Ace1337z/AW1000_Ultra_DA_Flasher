# AW1000 Ultra — DA Web Flasher + Recovery Initramfs

Private brief/spec repo. Implementation to be built later by an agent. No binaries committed here.

Board: Arcadyan AW1000 Ultra ("Telstra 5G Modem 2"), MediaTek MT6890 / T750, Fibocom FG360-EAU. NOT the Qualcomm IPQ807x "AW1000" (that one has U-Boot; this one does not).

## TL;DR
Deliver two recovery/install tools:
1. **DA Web Flasher** (runs on a PC): a local web app that drives the MediaTek preloader/DA over USB. Backup, slot switch, restore, read. Works at power-on, before any OS.
2. **Recovery Initramfs + Web Flasher** (runs on the router, optional): a tiny Linux that boots from a good A/B slot and serves a web UI to install/update firmware to the inactive slot, restore settings, factory-reset the overlay, show diagnostics.

Core rule: never write per-device or signature partitions; always keep an untouched good slot as fallback.

## Platform ground truth (verify against the parent project docs)
- Boot chain: BootROM -> Preloader -> loader_ext (DRAM) -> SSPM/MCUPM -> LK -> ATF (tee) -> Linux. **No U-Boot.**
- Console: UART ttyS0 **921600 8N1** (not 115200).
- eMMC, GPT, A/B slots. Key partitions (confirm names via GPT): misc (p1), boot_a (p26), rootfs_a (p28), rootfs_b (p41), boot_para, nvram, nvdata, proinfo, rootfs_sig, plus vendor partitions.
- Slot control is in misc at byte offset 0x800 (16 bytes): magic "\0AB0", 4 reserved bytes, then slot A record at +8 and slot B at +12, each [priority, tries, success, unused].
  Factory example: 00414230 00000000 0f000101 0e030101  (A prio15/tries0/success1; B prio14/tries3/success1).
  Trial A: 0f010001 (prio15/tries1/success0). success=1 => no auto-fallback; success=0 with tries=1 => one attempt then auto-fallback on a failed boot.
- Boot images are **signed**: ANDROID! container = header + kernel + dtb + cert1 + cert2 (cert1 signed by root key, cert2 signs the image). MediaTek public SDK test keys; sbc_en=0; LK verifies the chain. One pre-signed image works on any unit of this model.
- rootfs_sig holds certs LK checks; nothing checks rootfs CONTENT at boot. **Never modify rootfs_sig.**
- DA/preloader limits: the DA **cannot write boot_a** ("Security deny for [boot_a]"). DA can read, write misc (slot), and restore allowed partitions. The kernel (boot) must be written from a running good slot via dd, not via the DA.
- There is **no proven USB/BROM write recovery**. The safety net is the A/B slots plus the DA read/backup/slot-switch.

## Component 1 — DA Web Flasher (host/PC)
Stack: Python (FastAPI/Flask) + minimal web UI; wraps mtkclient.

Ground-truth command shape (from the parent project):
~~~
cd <workdir> && rm -f .state && PYTHONPATH=<deps> python3 mtk.py \
  --loader <DA.bin> --preloader <preloader.img> <command>
# commands: printgpt | r <part> <file> | w <part> <file> | wo <off> <len> <file> | reset | multi "wo ..."
~~~

Required capabilities:
- Detect device (usb 0e8d:2000 preloader / BROM) and guide the physical power-on window.
- Full backup: dump all partitions to a dated folder + manifest + sha256.
- Slot tools: read/parse the misc record; set slot (commit / trial / switch). Write misc via wo at 0x800.
- Restore: write back allowed partitions from a backup.
- Read-only info: printgpt, partition sizes, current slot.
- Hard-coded DENY list for dangerous writes; explicit confirmations; read-back verification; audit log.
Acceptance: fully back up a stock unit; flip slot to recover a failed trial; cannot (by design) write boot_a; every write logged and verified.

## Component 2 — Recovery Initramfs + Web Flasher (on-router, optional)
Boots Linux from a good slot (or dedicated recovery slot/initramfs), brings up LAN/Wi-Fi, serves a web UI.
Capabilities:
- Install/update to the INACTIVE slot: write signed boot (dd to inactive boot partition) + rootfs squashfs (dd to inactive rootfs partition) + set misc trial. Requires eMMC writable (ensure unlock/remount if the running system locks partitions).
- Preserve settings on update via /upper sysupgrade.tgz.
- Restore / factory-reset overlay without touching calibration.
- Diagnostics: slot/misc state, partition table, modem status, logs, disk.
- Image verification (sha256 + signature + board/model) before any write.
Acceptance: from a good slot, browser-install firmware to the inactive slot, trial, reboot, auto-fallback if bad; settings preserved on update.

## Safety / never write
nvdata, proinfo, nvram, para, fibo_para, board_data, rootfs_sig. Never run the stock sysupgrade / do_upgrade_ab or firstboot_full. Always verify signature and sha256 before writing. Keep at least one good slot at all times.

## Deliverables
- da-flasher/ : host app (server, UI, mtkclient wrapper, backup/restore, slot tools).
- recovery/ : initramfs + web flasher, slot writer (platform.sh-equivalent), image verifier.
- docs/ : README, AGENT_TASKS, SECURITY, RECOVERY.
- Signing keys + verification tooling; sample sha256 manifests.

## References
- Parent facts: dpusta/telstra-5g-modem-2 (docs/FINDINGS.md) — boot chain, misc, signing, no USB write recovery, partition map.
- This repo is a brief. Do not commit vendor blobs or per-device data.

## Licence
Tooling GPL-2.0. Do not redistribute vendor binaries or calibration.


## Website

AW1000 Ultra firmware, compatibility, pricing and recovery notes: [https://aw1000ultra.cv/](https://aw1000ultra.cv/)
