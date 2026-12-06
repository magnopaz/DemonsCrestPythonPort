"""Per-species hit boxes, measured from the ROM (bank $81 records).

The hit pass at `$82:880F` does not use a fixed box: the attacker and the
target each point `+$28` at a record in bank `$81` whose first two words are
the half width and half height.  The test is the sum of the two halves::

    |target.x - attacker.x| < att.half_w + tgt.half_w
    |target.y - attacker.y| < att.half_h + tgt.half_h

`tools/dc_extract/extract_hitboxes.py` reads the species init code and writes
the validated records to `assets/generated/hitboxes.json`.  The built-in
fallback below is the ROM measurement for the player fireball and the species
whose behaviour the port has verified, so a tree without the generated file
keeps the authentic vertical reach instead of the old fixed +/-12 box.

Origin convention: both objects' `y` is the same origin field the room record
spawns (`$33` in the ROM slot).  The box is symmetric around it.
"""

from __future__ import annotations

import json
import os

# Fireball record $81:D614 = 4x4 half extents (the ROM projectile box).
FIREBALL_HALF = (4, 4)

# Measured from the ROM init records; only species whose port origin has been
# checked against the oracle belong here.  The generated JSON carries the full
# validated table for future species work.
_BUILTIN: dict[int, tuple[int, int]] = {
    0x67: (8, 15),   # ghoul: record $81:DE87
}

_table: dict[int, tuple[int, int]] = {}
_path: str | None = None


def load(directory: str) -> None:
    """Load ``<assets>/hitboxes.json`` once, at asset load time."""
    global _path
    _table.clear()
    path = os.path.join(directory, "hitboxes.json")
    _path = path
    try:
        with open(path, "r", encoding="utf-8") as fh:
            root = json.load(fh)
    except (OSError, ValueError):
        return
    species = root.get("species") if isinstance(root, dict) else None
    if not isinstance(species, dict):
        return
    for key, entry in species.items():
        if not isinstance(entry, dict):
            continue
        try:
            sp = int(str(key), 16)
            half_w = int(entry.get("half_w"))
            half_h = int(entry.get("half_h"))
        except (TypeError, ValueError):
            continue
        if 1 <= half_w <= 64 and 1 <= half_h <= 64:
            _table[sp] = (half_w, half_h)


def loaded() -> bool:
    return bool(_table)


def half(species: int) -> tuple[int, int] | None:
    """The [half_w, half_h] record for a species, or None if not measured."""
    return _table.get(int(species)) or _BUILTIN.get(int(species))


def boxes_overlap(ax: float, ay: float, a_half: tuple[int, int],
                  bx: float, by: float, b_half: tuple[int, int]) -> bool:
    """The ROM's sum-of-halves test (strict: touching an edge is a miss).

    The ROM compares the integer bytes at slot `+$31`/`+$34`, so the 8.8
    fractions are truncated before the subtraction.  Comparing the floats
    directly would let a shot on an edge pixel connect a frame early/late.
    """
    return (abs(int(ax) - int(bx)) < a_half[0] + b_half[0] and
            abs(int(ay) - int(by)) < a_half[1] + b_half[1])
