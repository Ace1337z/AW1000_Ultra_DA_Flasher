import pytest

from slotmisc import (MAGIC, MISC_OFFSET, MISC_LEN, SlotRecord, MiscBlock,
                      parse_misc, build_misc, set_slot, active_slot,
                      committed, trial, DENY_WRITE, DA_CANNOT_WRITE)

FACTORY = bytes.fromhex("00414230000000000f0001010e030101")
TRIAL_A = bytes.fromhex("0f010001")


def test_offsets_and_sizes():
    assert MISC_OFFSET == 0x800
    assert MISC_LEN == 16
    assert MAGIC == b"\x00AB0"


def test_parse_factory():
    m = parse_misc(FACTORY)
    assert m.slot_a == SlotRecord(15, 0, 1, 1)
    assert m.slot_b == SlotRecord(14, 3, 1, 1)
    assert active_slot(m) == "a"


def test_roundtrip_factory():
    assert parse_misc(FACTORY).to_bytes() == FACTORY


def test_trial_a_record():
    r = SlotRecord.from_bytes(TRIAL_A)
    assert r == SlotRecord(15, 1, 0, 1)
    assert r.as_hex() == "0f010001"


def test_build_misc_matches_factory():
    m = MiscBlock(slot_a=SlotRecord(15, 0, 1, 1),
                  slot_b=SlotRecord(14, 3, 1, 1))
    assert build_misc(m.slot_a, m.slot_b) == FACTORY


def test_set_trial_keeps_other_slot():
    m = parse_misc(FACTORY)
    t = set_slot(m, "a", commit=False)
    assert t.slot_a.success == 0 and t.slot_a.tries == 1
    assert t.slot_b == m.slot_b  # untouched fallback
    # bytes at +8 should equal trial record
    assert t.to_bytes()[8:12] == TRIAL_A


def test_set_commit():
    m = parse_misc(FACTORY)
    c = set_slot(m, "b", commit=True)
    assert c.slot_b.success == 1 and c.slot_b.tries == 0
    assert c.slot_a == m.slot_a


def test_bad_magic():
    with pytest.raises(ValueError):
        parse_misc(b"\x00" * 16)


def test_short():
    with pytest.raises(ValueError):
        parse_misc(b"\x00AB0\x00" * 2)


def test_deny_lists():
    for p in ("nvdata", "proinfo", "nvram", "para", "fibo_para",
              "board_data", "rootfs_sig"):
        assert p in DENY_WRITE
    assert "boot_a" in DA_CANNOT_WRITE
