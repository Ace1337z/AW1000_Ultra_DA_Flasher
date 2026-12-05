# Build tasks (for the implementing agent)

## Phase 0 — verify ground truth on real hardware
- Confirm partition names/sizes (printgpt via DA), misc offset 0x800 and 16-byte record format, DA boot_a denial.
- Confirm whether a running slot can dd the INACTIVE slot (eMMC RO-lock semantics).
- Confirm the signed boot container layout (ANDROID!+dtb+certs) and how to produce a signed boot image.

## Phase 1 — DA host flasher
- Python server + minimal web UI.
- Wrap mtkclient: printgpt, backup-all (manifest+sha256), restore allowed partitions, misc read/write (slot), reset.
- Safety: deny list, confirmations, read-back verify, audit log.
- Device detect + power-on guidance.

## Phase 2 — slot/misc library
- Parse/encode the misc 16-byte record; helpers setSlotA/B, trial(n,success0), commit(success1).
- Unit tests against known records (factory 00414230 00000000 0f000101 0e030101; trial A 0f010001).

## Phase 3 — recovery initramfs + web flasher
- Minimal Linux initramfs (or OpenWrt-based) with network + web server + slot/misc lib + image verifier.
- dd writer to inactive boot + rootfs; set misc trial; settings preservation.
- Web UI: install / update / restore / factory-reset / diagnostics.

## Phase 4 — signing + verify
- Produce/verify signed boot images (SDK test keys). Ship public keys + verify script.
- ed25519/usign (or gpg) for image + installer signatures, like a normal updater.

## Phase 5 — end-to-end + docs
- Real-hardware tests: stock->install->trial->fallback; update; recovery; brick-sim (slot switch).
- Docs: RECOVERY (serial 921600), never-write list, license.

## Open questions
- boot_b / rootfs_b partition ids and sizes.
- Whether a running slot can dd the inactive slot (RO-lock semantics).
- Wi-Fi vs Ethernet transport for the recovery initramfs.
- Optional offline-verifiable license gating.
