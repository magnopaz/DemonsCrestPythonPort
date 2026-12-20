#!/usr/bin/env python3
"""Species $78 — the three satellites orbiting the $74 boss.

Init $83:F4B7, update $83:F4FE, secondary $83:F4E7, aux $83:F4F9
(docs/BOSS_74.md).  Each satellite copies the parent's pixel position and
animation id; every 2 frames it cycles $38 0..2 and places x at the parent's
pixel x plus the words at $81:EC4D (+16, -16, 0); it is freed when the
parent's $3A is 0 or the shared $1DD6 flag is set.

Usage: python3 tools/check_bullet78.py
Exit 0 pass, 1 fail.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy.object import (B78_SPECIES, ObjectPool, _b78_update,
                         _spawn_b78)


def fake_level():
    return SimpleNamespace(world_h=512, play_min_x=0, play_max_x=2048)


def parent():
    return SimpleNamespace(x_fx=1984 * 256 + 77, y_fx=384 * 256 + 55,
                           body_flags=0x20, move_dir=1, anim_id=6,
                           burst=2)


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = fake_level()
    player = SimpleNamespace(x=0.0, y=0.0)
    pool = ObjectPool()
    par = parent()
    o = _spawn_b78(pool, par, index=0x2A)
    if o is None:
        return ["$78 did not spawn"]
    if (o.species != B78_SPECIES or o.x_fx != 1984 * 256 or
            o.y_fx != 384 * 256 or o.body_flags != 0x20 or
            o.move_dir != 1 or o.hops != 0 or o.phase != 2 or
            o.anim_id != 6 or o.anim_subtimer != 1 or
            o.anim_cursor != 0x12 or o.attack_flag != 2 or
            o.parent_obj is not par or o.hp != 1 or o.damage != 0):
        errors.append(f"init fields x/y/body/dir/$38/$3F/anim/$0E/$0F/"
                      f"$0B/parent/hp/dmg {o.x_fx}/{o.y_fx}/"
                      f"{o.body_flags:#x}/{o.move_dir}/{o.hops}/"
                      f"{o.phase}/{o.anim_id}/{o.anim_subtimer}/"
                      f"{o.anim_cursor:#x}/{o.attack_flag}/"
                      f"{o.hp}/{o.damage}")
    want = [  # (updates, x, hops, phase)
        (1, 1984, 0, 1),
        (2, 2000, 1, 2),
        (3, 2000, 1, 1),
        (4, 1968, 2, 2),
        (5, 1968, 2, 1),
        (6, 1984, 0, 2),
        (7, 1984, 0, 1),
        (8, 2000, 1, 2),
    ]
    for n in range(1, 9):
        _b78_update(pool, o, level, player)
        _, wx, wh, wp = want[n - 1]
        if (o.x_fx != wx * 256 or o.y_fx != 384 * 256 or
                o.hops != wh or o.phase != wp or not o.active):
            errors.append(f"update {n}: x/y/$38/$3F/active "
                          f"{o.x_fx // 256}/{o.y_fx // 256}/{o.hops}/"
                          f"{o.phase}/{o.active}, want {wx}/384/{wh}/{wp}/"
                          f"True")
    # $1DD6 set frees it immediately.
    pool.boss74_1dd6 = 1
    _b78_update(pool, o, level, player)
    if o.active:
        errors.append("satellite survived with $1DD6 set")
    pool.boss74_1dd6 = 0
    # Parent $3A == 0 frees it too.
    pool = ObjectPool()
    par = parent()
    o2 = _spawn_b78(pool, par, index=0x2B)
    par.burst = 0
    _b78_update(pool, o2, level, player)
    if o2.active:
        errors.append("satellite survived with parent $3A == 0")
    return errors


def main() -> int:
    errors = unit_pass()
    if errors:
        print("bullet78: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("bullet78: PASS (parent link/pixel copy, +16/-16/0 orbit every "
          "2 frames, $38 cycle, $1DD6/$3A free)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
