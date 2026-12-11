# Recovering a bricked unit (panic loop, slot A unbootable)

Field-proven on an AW1000 Ultra (Telstra 5G Modem 2, MT6890/T750) on 2026‑12‑11.
Written from the exact commands that worked, including the DA workaround.

## Symptom

UART shows the kernel booting, then:

```
/dev/root: Can't lookup blockdev
VFS: Unable to mount root fs on unknown-block(0,0)
Kernel panic - not syncing
```

and the platform watchdog resets the board every ~40 s. LK keeps selecting the
same (broken) slot:

```
[AB] ab_suffix: _a, ab_retry: 0, ab_boot_success: 1
```

`ab_boot_success: 1` means **no automatic fallback to the other slot**. Typical
cause: a boot image whose DTB/cmdline has no `root=` (or a wrong root). The
rootfs itself is usually fine — verify before assuming otherwise.

## What does NOT work

| Attempt | Why it fails |
|---|---|
| `slot-b.sh switch` / `slot-a.sh` | Needs a running Linux; these are userspace scripts and additionally refuse unless already running from the other slot |
| UART shell commands | No OS to run them; LK ignores console input |
| LK fastboot | Only entered via the USB "enter fastboot" event / GPIO178 button; not reachable over UART |
| DA write of `boot_a` | Security-denied by design on this unit |
| `mtk.py --loader <vendor DA>` | In preloader mode the client ignores `--loader` and uploads its bundled DA |

## Prerequisites

- `mtkclient` (bkerler) with `pyusb`, `pycryptodomex`, `colorama`, `pyserial`
- This unit's vendor DA, e.g. `_AW1000_KEEP/DA_vendor_992_full.bin`
- The unit's factory `misc` (or a 16-byte slot record), e.g. `_AW1000_KEEP/misc_factory_512k.bin`
- USB cable from the router's device port to the host; UART at **921600 8N1** for observation

The bundled `MTK_DA_V6.bin` connects but is a **NAND** DA for this project and
fails with `Load is NAND project … All storage init fail`. The vendor DA is the
eMMC one.

## The DA workaround (required)

`--loader` changes the client's pre-handshake behaviour and the device never
enumerates. Instead force the DA **after** the normal handshake. Patch
`mtkclient/Library/DA/mtk_daloader.py`:

```python
import os as _os
_ld = _os.environ.get("MTK_DA_OVERRIDE") or self.mtk.config.loader
self.daconfig = DAconfig(mtk=self.mtk, loader=_ld,
                         preloader=self.mtk.config.preloader, loglevel=loglevel)
```

Then export `MTK_DA_OVERRIDE=/path/DA_vendor_992_full.bin` for every command.

## Procedure

1. **Catch the preloader.** The device enumerates as `0e8d:2000` only in the
   first seconds after reset. Start the command first, then power-cycle the
   router (unplug ~5 s, plug in, **no buttons**):

   ```bash
   cd mtkclient
   MTK_DA_OVERRIDE=/path/DA_vendor_992_full.bin python3 mtk.py printgpt
   ```

   Expected: `Using custom loader: …`, `DAXML - Successfully booted to stage 2`,
   then the full GPT. If it reports the NAND error, the override is not applied.

2. **Note the misc offset** from the GPT, normally:

   ```
   misc: Offset 0x0000000000008000, Length 0x0000000000080000
   ```

3. **Write the slot record** (16 bytes at `misc + 0x800` = `0x8800`). Use this
   unit's factory record; it selects slot B:

   ```bash
   printf '\x00\x41\x42\x30\x00\x00\x00\x00\x00\x00\x00\x01\x0f\x03\x01\x01' > /tmp/rec16.bin
   MTK_DA_OVERRIDE=/path/DA_vendor_992_full.bin python3 mtk.py wo 0x8800 16 /tmp/rec16.bin
   ```

   Record layout (16 bytes at misc+0x800):

   ```
   +0  "AB0\0" magic      +4  reserved (zero)
   +8  slot A: priority, tries, success, unused
   +12 slot B: priority, tries, success, unused
   ```

   The bytes above are `A prio 0 / success 0`, `B prio 15 / success 1`.
   Expected output: `Wrote /tmp/rec16.bin to offset 0x8800 with length 0x10.`

   Alternative (also valid, larger blast radius): write the full factory misc
   with `w misc`, but note that `w misc` fails on some DA builds with
   `Couldn't detect partition: misc` — the offset write above is more reliable.

4. **Power-cycle again.** LK picks slot B; the vendor OpenWrt comes up on
   `192.168.0.1` (console prompt `root@5G_modem_Gen2`).

5. **Repair slot A from the running good slot.** Only `boot_a` is normally
   wrong; the rootfs was already verified when it was written:

   ```sh
   dd if=/path/boot-<profile>-preempt-a.img of=/dev/mmcblk0p26 bs=1M conv=fsync
   sync
   ```

   Verify before re-arming:

   ```sh
   sha256sum /dev/mmcblk0p26     # must equal the expected boot image sha256
   ```

6. **Re-arm slot A** (only after the checksum matches). Either run the slot
   helper from the good slot, or write the selector record from Linux:

   ```sh
   # A priority 15, tries 0, success 1 ; B priority 14, tries 0, success 1
   printf '\x00\x41\x42\x30\x00\x00\x00\x00\x0f\x00\x01\x01\x0e\x00\x01\x01' \
     | dd of=/dev/mmcblk0p1 bs=1 seek=2048 conv=notrunc,fsync
   ```

   Reboot and confirm `bootslot=a` and a mounted squashfs root.

## Safety rules

- Never write `nvdata`, `proinfo`, `nvram`, `para`, `fibo_para`,
  `board_data*`, `cert*`, `rootfs_sig*`. They hold identity/calibration or
  the signatures LK checks.
- The DA cannot write `boot_a`; flash boot only from a running good slot.
- Always keep one bootable slot. Arming a new slot as `success=1` removes the
  A/B fallback — use a **trial** record (`tries=1, success=0`) so one failed
  boot falls back automatically.
- Verify with `sha256sum` after every write and before re-arming.

## Prevention (already implemented)

- `make-boot.sh` refuses to build unless the DTB and the finished boot image
  contain `root=/dev/mmcblk0p28` (plus `rootfstype=squashfs` and `init=`).
- Boot image receipts should record `fdtget … /chosen bootargs`, not just
  hashes: a signed image can still be unbootable.
- Arm new images as **trial**, commit only after a clean boot.

## Incident record (2026‑12‑11)

- Broken image: boot built from a DTB without `root=` (`rdinit=/init`, `panic=0`).
- Fixed image: `boot-612-profile16-preempt-a.img`, sha256
  `5e6e6dd5786a4c0b929975b6c889788ddd67903d96afa5feaad6115fb74dd8c4`,
  bootargs `… loglevel=4 root=/dev/mmcblk0p28 rootfstype=squashfs rootwait ro
  init=/etc/preinit panic=10 …`.
- Slot A rootfs was correct (`8e78d786…`), only `boot_a` was wrong.
- Recovery used `MTK_DA_OVERRIDE` + `wo 0x8800 16` as above.
