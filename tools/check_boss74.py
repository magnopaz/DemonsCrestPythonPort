#!/usr/bin/env python3
"""Species $74 — the boneyard boss (slice: init/state 0/state 2/children).

Full analysis in docs/BOSS_74.md.  Implemented: init $83:E715 (HP 32,
children $76/$77, $09 copy), state 0 entry timer/proximity trigger with the
secondary child copy ($76 = parent-1, $77 = parent-2), state 2 ascent with
the 5-frame $75 stream at (1968,352) and the transition to state 34
($3F=0x14, flags-1 $75, $22=$087C).  State 34 only applies the fall
physics in this slice; the remaining states are pending.

Usage: python3 tools/check_boss74.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy.object import (B74_SPECIES, B74_SPAWN_X, B74_SPAWN_Y, B74_VY_LEAP,
                         B75_SPECIES, B76_SPECIES, B77_SPECIES, ObjectPool,
                         _b74_update, _spawn_b74)


def fake_level():
    return SimpleNamespace(world_h=512, play_min_x=0, play_max_x=2048)


def player(x=1861.0, y=332.0):
    return SimpleNamespace(x=x, y=y)


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = fake_level()
    pool = ObjectPool()
    pl = player()
    o = _spawn_b74(pool, SimpleNamespace(x=1984.0, y=384.0, flags=0x80,
                                         species=B74_SPECIES), pl)
    if o is None:
        return ["$74 did not spawn"]
    if (o.species != B74_SPECIES or o.hp != 0x20 or o.max_hp != 0x20 or
            o.spike_ay != 0x40 or o.ax != 0x10 or o.saved_state != 1 or
            o.anim_ptr != 0xEA7C or o.anim_table != 0xEA8C or
            o.spit_cd != 3 or o.state != 0 or o.move_dir != 2 or
            o.body_flags != 0x20 or o.x_fx != 1984 * 256 or
            o.y_fx != 384 * 256):
        errors.append("init fields/pos/facing mismatch")
    c76 = pool.boss74_child76
    c77 = pool.boss74_child77
    if (c76 is None or c77 is None or c76.species != B76_SPECIES or
            c77.species != B77_SPECIES or c76.parent_obj is not o or
            c77.parent_obj is not o or c76.move_dir != 2 or
            c77.move_dir != 2 or c76.body_flags != 0x20 or
            c77.body_flags != 0x20 or
            c76.x_fx != 1983 * 256 or c76.y_fx != 383 * 256 or
            c77.x_fx != 1982 * 256 or c77.y_fx != 382 * 256):
        errors.append("children spawn/link/position/copy mismatch")

    # State 0: far player never triggers; near player after wait does.
    for _ in range(120):
        _b74_update(pool, o, level, player(x=0.0, y=0.0))
    if o.state != 0:
        errors.append("state 0 triggered with a far player")
    o.timer = 89
    _b74_update(pool, o, level, pl)
    if (o.state != 2 or o.attack_flag != 0x40 or o.bounce_fx != 2 or
            o.spit_cd != 0x0A or o.anim_frame != 0xF0 or o.hops != 0):
        errors.append(f"state 0->2 fields state/flag/$39/$3C/$3F/$38 "
                      f"{o.state}/{o.attack_flag:#x}/{o.bounce_fx}/"
                      f"{o.spit_cd:#x}/{o.anim_frame:#x}/{o.hops}")

    # Child copy follows the parent on every update.
    o.x_fx = 1900 * 256 + 0x40
    o.y_fx = 300 * 256 + 0x40
    _b74_update(pool, o, level, pl)
    if (c76.x_fx != 1899 * 256 or c76.y_fx != 299 * 256 or
            c77.x_fx != 1898 * 256 or c77.y_fx != 298 * 256):
        errors.append("secondary child sync (parent pixel -1/-2)")

    # State 2 tick: $3F--, $39--, $3C--, y frac -= 0x20.
    o.anim_frame, o.bounce_fx, o.spit_cd, o.hops = 0x50, 2, 5, 0
    y0 = o.y_fx
    before_spit = o.spit_cd
    _b74_update(pool, o, level, pl)
    if (o.anim_frame != 0x4F or o.bounce_fx != 1 or
            o.spit_cd != before_spit - 1 or o.y_fx != y0 - 0x20 or
            o.state != 2):
        errors.append(f"state 2 tick $3F/$39/$3C/y "
                      f"{o.anim_frame:#x}/{o.bounce_fx}/"
                      f"{o.spit_cd:#x}/{o.y_fx - y0}")

    # $39 hit 0: reload 2 and toggle $38.
    o.bounce_fx = 1
    _b74_update(pool, o, level, pl)
    if o.bounce_fx != 2 or o.hops != 1:
        errors.append(f"$39 reload/toggle {o.bounce_fx}/{o.hops}")

    # $3C hit 0: spawn a flags-0 $75 at (1968,352) with $38=$3D; cycle 0..7.
    kids0 = lambda: [s for s in pool.slots
                     if s.active and s.species == B75_SPECIES and
                     s.flags == 0]
    base = len(kids0())
    o.spit_cd = 1
    o.spit_left = 0
    _b74_update(pool, o, level, pl)
    kids = kids0()
    if len(kids) != base + 1:
        errors.append(f"state 2 $3C spawn count {len(kids)}")
    else:
        c = kids[-1]
        if (c.flags != 0 or c.x_fx != B74_SPAWN_X * 256 or
                c.y_fx != B74_SPAWN_Y * 256 or c.hops != 0 or
                o.spit_cd != 5 or o.spit_left != 1):
            errors.append(f"state 2 child x/y/$38/3C/3D "
                          f"{c.x_fx // 256}/{c.y_fx // 256}/{c.hops}/"
                          f"{o.spit_cd}/{o.spit_left}")
    # $3D wrap at bit 3.
    o.spit_left = 7
    o.spit_cd = 1
    _b74_update(pool, o, level, pl)
    if o.spit_left != 0:
        errors.append(f"$3D did not wrap at 8: {o.spit_left}")

    # $3F hit 0: state 34, $3F=0x14, $2A=$EA88, $22=$087C, flags-1 $75.
    o.anim_frame = 1
    o.spit_cd = 5
    o.y_fx = 400 * 256
    _b74_update(pool, o, level, pl)
    flags1 = [s for s in pool.slots
              if s.active and s.species == B75_SPECIES and
              s.flags == 1]
    if (o.state != 0x22 or o.anim_frame != 0x14 or
            o.anim_ptr != 0xEA88 or o.vy_fx != B74_VY_LEAP or
            len(flags1) != 1):
        errors.append(f"state 2->34 state/$3F/$2A/$22/$75 "
                      f"{o.state:#x}/{o.anim_frame:#x}/"
                      f"{o.anim_ptr:#x}/{o.vy_fx:#x}/{len(flags1)}")
    # State 34 fall slice moves down with $22 (y +=? ROM $808CBF).
    y0 = o.y_fx
    _b74_update(pool, o, level, pl)
    if o.y_fx == y0:
        errors.append("state 34 fall slice did not move y")
    return errors


def main() -> int:
    errors = unit_pass()
    if errors:
        print("boss74: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("boss74: PASS (slice: init/children/state0 trigger/state2 ascent "
          "+ $75 stream/transition to state34; remaining states pending)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
