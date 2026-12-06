#!/usr/bin/env python3
"""Extract the ROM's per-species hitbox records (bank $81) from the init code.

Every object species has an init routine in the `$82:8300` dispatch table.  A
damageable species sets three fields on its own slot:

    +$28  16-bit pointer to a record in bank $81:
          word 0 = half width, word 1 = half height (pixels)
    +$2E  16-bit pointer to an 8-bit damage row in bank $81; the row is
          indexed by the attacker's +$36 (Fire = 0, ...).  The first ten
          bytes are the same columns as the boss damage table and are
          embedded in hitboxes.json as `damage`.
    +$36  hit points (0x00..0x7F; a negative byte like 0xFF means "not a
          damage target")

The hit pass at `$82:880F` runs with DB = $81 and proves the record layout
(docs/COMBAT_HIT.md): it subtracts the two half widths/heights and tests the
sign, then reads the damage row byte and subtracts it from the target's HP.

This tool follows the init table and the `JSL` stubs into the real init body,
then scans the first 0x80 bytes for the immediate stores.  A species is emitted
when its box, its damage row or its HP validates against the ROM; entries
without `half_w`/`half_h` are data-only (the `+$28` pointer is not a hitbox,
as with the ogre `$63`) and the runtime loader ignores them.  A false positive
from an unrelated immediate is dropped instead of poisoning the port.  The
output is `assets/generated/hitboxes.json`; the port keeps a tiny built-in
fallback for the few species that matter when the file is absent.

Usage:
  python3 tools/dc_extract/extract_hitboxes.py \
      --rom "../roms/Demon's Crest (USA).sfc" --out assets/generated
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

BANK_RECORD = 0x81
INIT_TABLE_BANK = 0x82
INIT_TABLE_ADDR = 0x8300
INIT_SCAN = 0x80


class Rom:
    def __init__(self, path: Path):
        self.data = path.read_bytes()

    def offset(self, bank: int, addr: int) -> int:
        return (bank & 0x7F) * 0x8000 + (addr & 0x7FFF)

    def read(self, bank: int, addr: int) -> int:
        return self.data[self.offset(bank, addr)]

    def word(self, bank: int, addr: int) -> int:
        return self.read(bank, addr) | (self.read(bank, addr + 1) << 8)

    def bytes(self, bank: int, addr: int, n: int) -> bytes:
        off = self.offset(bank, addr)
        return self.data[off:off + n]


def validate_box(rom: Rom, addr: int) -> tuple[int, int] | None:
    """A box record is two little-endian words in 1..64 pixels."""
    if not 0x8000 <= addr < 0x10000:
        return None
    half_w = rom.word(BANK_RECORD, addr)
    half_h = rom.word(BANK_RECORD, addr + 2)
    if 1 <= half_w <= 64 and 1 <= half_h <= 64:
        return half_w, half_h
    return None


def validate_damage_row(rom: Rom, addr: int) -> bool:
    """Rows are mostly small bytes; the 16th byte can be unrelated data.

    The ogre's row ($81:DC08) is `01 01 00 01 03 02 01 02 02 01 05 05 01 04
    07 68` -- the first twelve are the damage columns and the tail differs.
    Code read as data starts with opcodes/immediates, so requiring ten small
    bytes in the first twelve separates the two cases.
    """
    if not 0x8000 <= addr < 0x10000:
        return False
    row = rom.bytes(BANK_RECORD, addr, 16)
    if len(row) != 16:
        return False
    return sum(1 for b in row[:12] if b <= 20) >= 10


def scan_init(rom: Rom, bank: int, addr: int) -> dict:
    """Find `LDA/LDX #imm16 -> STA/STX $28|$2A|$2E` in the init prologue.

    The stores are 16-bit (`85`/`86` direct-page); the HP store is 8-bit
    (`85 36`) after a `SEP #$20`.  A 16-bit immediate store is also accepted.
    """
    win = rom.bytes(bank, addr, INIT_SCAN)
    found: dict[int, int] = {}
    # 16-bit A/X immediate stores (the record pointers).
    for i in range(len(win) - 5):
        op = win[i]
        if op not in (0xA9, 0xA2):
            continue
        if win[i + 3] in (0x85, 0x86) and win[i + 4] in (0x28, 0x2A, 0x2E):
            found.setdefault(win[i + 4], win[i + 1] | win[i + 2] << 8)
    # 8-bit and 16-bit HP stores: A9 imm [imm] 85 36.
    for i in range(len(win) - 4):
        if win[i] != 0xA9:
            continue
        if win[i + 2] == 0x85 and win[i + 3] == 0x36:
            found.setdefault(0x36, win[i + 1])
        elif win[i + 3] == 0x85 and win[i + 4] == 0x36:
            found.setdefault(0x36, (win[i + 1] | win[i + 2] << 8) & 0xFF)
    return found


def resolve_init(rom: Rom, entry: int) -> tuple[int, int]:
    """Follow the usual `JSL $bb:aaaa; RTS` stub into the real init body."""
    bank, addr = INIT_TABLE_BANK, entry
    # A stub is exactly JSL (4 bytes) + RTS.
    if rom.read(bank, addr) == 0x22:
        target = rom.bytes(bank, addr, 4)
        bank = target[3]
        addr = target[1] | target[2] << 8
    return bank, addr


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=Path("assets/generated"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    rom = Rom(args.rom)
    species: dict[str, dict] = {}
    for sp in range(0x100):
        entry = rom.word(INIT_TABLE_BANK, INIT_TABLE_ADDR + sp * 2)
        if entry == 0:
            continue
        bank, addr = resolve_init(rom, entry)
        fields = scan_init(rom, bank, addr)
        p28 = fields.get(0x28)
        box = validate_box(rom, p28) if p28 else None
        row = fields.get(0x2E)
        row_ok = bool(row and validate_damage_row(rom, row))
        has_hp = 0x36 in fields
        # A species can have a damage row/HP even when the +$28 pointer does
        # not validate as a hitbox (the ogre $63 is the measured case).  Keep
        # that data in the file; the runtime loader only consumes entries with
        # half_w/half_h.
        if box is None and not row_ok and not has_hp:
            continue
        data = {"init": f"{bank:02x}:{addr:04x}"}
        if box is not None:
            data["half_w"] = box[0]
            data["half_h"] = box[1]
        if p28:
            data["record"] = f"81:{p28:04x}"
            if box is None:
                data["note"] = "+$28 does not validate as a hitbox record"
        # +$2A and +$2E are adjacent records used by the solid probe and
        # the damage row; only expose values that validate against the ROM.
        p2a = fields.get(0x2A)
        if p2a and validate_box(rom, p2a):
            data["probe_record"] = f"81:{p2a:04x}"
        if row_ok:
            data["damage_row"] = f"81:{row:04x}"
            # The first ten bytes are the same ten columns as the boss
            # damage table (Fire, Buster, Claw, Demon Fire, Earth ground,
            # Earth air, Aerial, Tidal, Legendary, Ultimate).  Embed the
            # values so the runtime does not need the ROM to read a row.
            data["damage"] = list(rom.bytes(BANK_RECORD, row, 10))
        if has_hp:
            data["hp"] = fields[0x36]
        species[f"{sp:02x}"] = data

    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / "hitboxes.json"
    out.write_text(json.dumps({
        "source": "rom bank $81 init records",
        "docs": "docs/COMBAT_HIT.md",
        "species": species,
    }, indent=1) + "\n")
    if not args.quiet:
        boxes = sum(1 for d in species.values() if "half_w" in d)
        print(f"hitboxes: {len(species)} species ({boxes} with a valid box) "
              f"-> {out}")
        for key in ("67", "2c", "40", "57", "63", "50", "7b", "a5", "bc"):
            if key in species:
                d = species[key]
                box = (f"{d['half_w']}x{d['half_h']}"
                       if "half_w" in d else "no box")
                print(f"  ${key}: {box}"
                      f" row={d.get('damage_row', '-')} hp={d.get('hp', '-')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
