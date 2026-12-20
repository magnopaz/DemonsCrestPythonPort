#!/usr/bin/env python3
"""Species $39 — the $74 boss's rising spike/projectile (docs/BOSS_74.md).

Init $85:AE83, update $85:AEC0, auxiliary free $85:AEBA.  Flags $03:
  bit 7 -> vy=$80 (y -= vy each update)
  bit 6 -> $0C ^= $FF each update
  bits 0-1 -> $0B, bits 4-5 -> $0A
  bits 2-3 -> anim id ((v>>2)+2)<<1
The animation cursor reaches $0F=$20/$0E=1 and frees after 32 updates
(measured in the boneyard take).  Parent state 20 spawns it at
(parent_x -16 right / +16 left, parent_y + 37).

Usage: python3 tools/check_bullet39.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy.object import (B39_LIFETIME, B39_SPECIES, ObjectPool, _b39_update,
                         _spawn_b39)


def fake_level():
    return SimpleNamespace(world_h=512, play_min_x=0, play_max_x=2048)


def parent(move=1):
    return SimpleNamespace(x_fx=1918 * 256 + 99, y_fx=314 * 256 + 45,
                           body_flags=0x20, move_dir=move, anim_id=6,
                           burst=0)


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = fake_level()
    player = SimpleNamespace(x=0.0, y=0.0)

    # ---- init from flags $B8 ---------------------------------------------
    pool = ObjectPool()
    o = _spawn_b39(pool, parent(), flags=0xB8)
    if o is None:
        return ["$39 did not spawn"]
    if (o.species != B39_SPECIES or o.body_flags != 0x30 or
            o.attack_flag != 0 or o.anim_id != 8 or o.vy_fx != 0x80 or
            o.damage != 1 or o.x_fx != 1918 * 256 or
            o.y_fx != 314 * 256):
        errors.append(f"init $B8 body/$0B/anim/vy/dmg/pos "
                      f"{o.body_flags:#x}/{o.attack_flag}/{o.anim_id}/"
                      f"{o.vy_fx:#x}/{o.damage}/{o.x_fx}/{o.y_fx}")

    # ---- update: rise 0.5 px/frame, toggle $0C, free at 32 updates -------
    y0 = o.y_fx
    _b39_update(pool, o, level, player)
    if (o.y_fx != y0 - 0x80 or o.anim_phase != 0 or not o.active or
            o.timer != 1):
        errors.append(f"first update y/$0C/timer "
                      f"{o.y_fx - y0}/{o.anim_phase:#x}/{o.timer}")
    # $40 (bit 6) toggles $0C every update.
    pool = ObjectPool()
    o_t = _spawn_b39(pool, parent(), flags=0x40)
    _b39_update(pool, o_t, level, player)
    if o_t.anim_phase != 0xFF:
        errors.append("$0C did not toggle to 0xFF with flag $40")
    _b39_update(pool, o_t, level, player)
    if o_t.anim_phase != 0:
        errors.append("$0C toggle did not return to 0")
    pool = ObjectPool()
    o = _spawn_b39(pool, parent(), flags=0xB8)
    y0 = o.y_fx
    _b39_update(pool, o, level, player)
    _b39_update(pool, o, level, player)
    for _ in range(2, B39_LIFETIME):
        if not o.active:
            errors.append(f"$39 freed early at timer {o.timer}")
            break
        _b39_update(pool, o, level, player)
    if o.active:
        errors.append(f"$39 still active at timer {o.timer}")
    if o.y_fx != y0 - B39_LIFETIME * 0x80:
        errors.append(f"$39 rose {y0 - o.y_fx} fx units, want "
                      f"{B39_LIFETIME * 0x80}")

    # ---- flags 0: static, no toggle, still free at 32 -------------------
    pool = ObjectPool()
    o_s = _spawn_b39(pool, parent(), flags=0)
    y0 = o_s.y_fx
    for _ in range(B39_LIFETIME):
        _b39_update(pool, o_s, level, player)
    if o_s.active or o_s.y_fx != y0 or o_s.anim_phase != 0:
        errors.append("static $39 moved/toggled or survived")

    # ---- anim id and $0B from the flag bit fields -----------------------
    for flags, want_attack, want_anim in ((0x01, 1, 4), (0x02, 2, 4),
                                          (0x04, 0, 6), (0x0C, 0, 10),
                                          (0x14, 0, 6), (0x28, 0, 8)):
        pool = ObjectPool()
        ov = _spawn_b39(pool, parent(), flags=flags)
        if ov.attack_flag != want_attack or ov.anim_id != want_anim:
            errors.append(f"flags {flags:#x}: $0B/anim "
                          f"{ov.attack_flag}/{ov.anim_id}, "
                          f"want {want_attack}/{want_anim}")
        if flags & 0x30 and ov.body_flags != (flags & 0x30):
            errors.append(f"flags {flags:#x}: $0A {ov.body_flags:#x}")

    # ---- parent state-20 placement: +37 y, x -16 right / +16 left -------
    for move, off in ((1, -16), (2, 16)):
        pool = ObjectPool()
        op = _spawn_b39(pool, parent(move), flags=0xB8,
                        parent_offset=True)
        if (op.x_fx != (1918 + off) * 256 or
                op.y_fx != (314 + 37) * 256):
            errors.append(f"state20 offset move={move}: "
                          f"({op.x_fx // 256},{op.y_fx // 256}), "
                          f"want ({1918 + off},{314 + 37})")
    return errors


def main() -> int:
    errors = unit_pass()
    if errors:
        print("bullet39: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("bullet39: PASS (init flags/anim, rise 0.5 px/frame, $0C toggle, "
          "32-update free, state-20 placement)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
