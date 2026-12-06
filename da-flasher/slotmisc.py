"""
Arcadyan AW1000 Ultra (MT6890/T750) A/B slot misc record codec.

Ground truth (parent project docs/FINDINGS.md):
- Slot control lives in the `misc` partition at byte offset 0x800, 16 bytes.
- Layout:
    +0x00  magic  "\0AB0"  == 0x00414230 (little-endian read == "0BA\0")
    +0x04  4 reserved bytes (zero)
    +0x08  slot A record, 4 bytes [priority, tries, success, unused]
    +0x0C  slot B record, 4 bytes [priority, tries, success, unused]
- success=1 -> committed, no auto-fallback.
- success=0 & tries>0 -> trial: one boot attempt, auto-fallback on failure.

Known records:
  factory  : 00414230 00000000 0f000101 0e030101
             A prio15/tries0/success1 ; B prio14/tries3/success1
  trial A  : (A record) 0f010001  prio15/tries1/success0
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Optional

MAGIC = b"\x00AB0"            # bytes on flash: 00 41 42 30
MAGIC_U32 = 0x00414230
MISC_OFFSET = 0x800
MISC_LEN = 16

RESERVED = b"\x00\x00\x00\x00"

# Partition names we are allowed to touch for slot control / restore.
# Anything here is a HARD deny for writes.
DENY_WRITE = frozenset({
    "nvdata",
    "proinfo",
    "nvram",
    "para",
    "fibo_para",
    "board_data",
    "rootfs_sig",
})

# The DA refuses these outright (per DA/preloader limits).
DA_CANNOT_WRITE = frozenset({"boot_a"})


@dataclass
class SlotRecord:
    priority: int
    tries: int
    success: int
    unused: int = 1

    def to_bytes(self) -> bytes:
        return bytes([self.priority & 0xFF, self.tries & 0xFF,
                      self.success & 0xFF, self.unused & 0xFF])

    @classmethod
    def from_bytes(cls, b: bytes) -> "SlotRecord":
        if len(b) != 4:
            raise ValueError("slot record must be 4 bytes")
        return cls(priority=b[0], tries=b[1], success=b[2], unused=b[3])

    def as_hex(self) -> str:
        return self.to_bytes().hex()


@dataclass
class MiscBlock:
    slot_a: SlotRecord
    slot_b: SlotRecord
    reserved: bytes = RESERVED

    def to_bytes(self) -> bytes:
        if self.reserved != RESERVED:
            # keep reserved zero unless explicitly constructed otherwise
            pass
        return (MAGIC + self.reserved
                + self.slot_a.to_bytes() + self.slot_b.to_bytes())

    def as_hex(self) -> str:
        return self.to_bytes().hex()


def parse_misc(data: bytes) -> MiscBlock:
    """Parse the 16-byte misc slot-control block."""
    if len(data) < MISC_LEN:
        raise ValueError(f"misc block too short: {len(data)} < {MISC_LEN}")
    if data[0:4] != MAGIC:
        raise ValueError(f"bad misc magic: {data[0:4].hex()} != {MAGIC.hex()}")
    return MiscBlock(
        slot_a=SlotRecord.from_bytes(data[8:12]),
        slot_b=SlotRecord.from_bytes(data[12:16]),
    )


def build_misc(slot_a: SlotRecord, slot_b: SlotRecord) -> bytes:
    return MiscBlock(slot_a=slot_a, slot_b=slot_b).to_bytes()


# ---- convenience slot setters -------------------------------------------

def committed(priority: int) -> SlotRecord:
    """Committed slot: success=1, no auto-fallback."""
    return SlotRecord(priority=priority, tries=0, success=1, unused=1)


def trial(priority: int, tries: int = 1) -> SlotRecord:
    """Trial slot: success=0 -> single attempt then auto-fallback."""
    return SlotRecord(priority=priority, tries=tries, success=0, unused=1)


def set_slot(block: MiscBlock, which: str, *, commit: bool,
             priority: Optional[int] = None) -> MiscBlock:
    """Return a new MiscBlock with slot A or B set to committed/trial.

    The *other* slot is left untouched (always keep a good fallback).
    """
    which = which.lower()
    if which not in ("a", "b"):
        raise ValueError("which must be 'a' or 'b'")
    rec = getattr(block, f"slot_{which}")
    prio = rec.priority if priority is None else priority
    new = committed(prio) if commit else trial(prio)
    kwargs = {"slot_a": block.slot_a, "slot_b": block.slot_b}
    kwargs[f"slot_{which}"] = new
    return MiscBlock(**kwargs)


def active_slot(block: MiscBlock) -> str:
    """Best-effort: slot with the higher priority is 'active'."""
    return "a" if block.slot_a.priority >= block.slot_b.priority else "b"
