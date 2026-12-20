#!/usr/bin/env python3
"""Species $76 — the $74 boss's persistent first child (partial port).

Init $83:F125, update $83:F2D8, secondary $83:F151.  Ported: init fields,
the mirror state 16/18 ($F3A6 copies the parent's $05/$0D), the visual state
transitions 20->22, 26->28, 24->12, and the $1DD6 secondary reset.  The aux
$F173 ($1DD8 countdown / $75 volley and the $808CBF motion) is still pending
(see docs/BOSS_74.md); animation-cursor table selection ($28 by $0F) is not
simulated because the port has no $7F animation scripts.

Usage: python3 tools/check_bullet76.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy.object import (B76_SPECIES, ObjectPool, _b76_update, _spawn_b76)


def fake_level():
    return SimpleNamespace(world_h=512, play_min_x=0, play_max_x=2048)


def parent(state=4, anim=6):
    return SimpleNamespace(x_fx=1900 * 256, y_fx=314 * 256,
                           body_flags=0x20, move_dir=2, anim_id=anim,
                           state=state, saved_state=0, burst=0)


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = fake_level()
    player = SimpleNamespace(x=0.0, y=0.0)
    pool = ObjectPool()
    par = parent()
    o = _spawn_b76(pool, par)
    if o is None:
        return ["$76 did not spawn"]
    if (o.species != B76_SPECIES or o.hp != 0 or o.max_hp != 0 or
            o.damage != 0 or o.body_flags != 0x20 or o.spike_ay != 0x40 or
            o.anim_id != 0x0C or o.anim_table != 0xEBB5 or
            o.anim_ptr != 0xEBB1 or o.state != 0 or o.substate != 0 or
            o.bounce_fx != 0 or o.x_fx != 1900 * 256 or
            o.y_fx != 314 * 256 or o.parent_obj is not par):
        errors.append("init fields/pos/link mismatch")

    # Mirror states 16/18 copy parent $05/$0D and clear $39.
    for flag_state in (0x10, 0x12):
        o.state = flag_state
        o.bounce_fx = 5
        par.state, par.anim_id = 10, 7
        _b76_update(pool, o, level, player)
        if (o.state != 10 or o.anim_id != 7 or o.bounce_fx != 0 or
                o.anim_table != 0xEBB5):
            errors.append(f"mirror {flag_state:#x}: state/anim/$39/table "
                          f"{o.state}/{o.anim_id}/{o.bounce_fx}/"
                          f"{o.anim_table:#x}")

    # Transitions 20->22, 26->28, 24->12.
    for src, dst, anim in ((0x14, 0x16, 0x08), (0x1A, 0x1C, 0x06),
                           (0x18, 0x0C, 0x0E)):
        o.state, o.bounce_fx, o.anim_table = src, 9, 0
        _b76_update(pool, o, level, player)
        if (o.state != dst or o.anim_id != anim or o.bounce_fx != 0 or
                o.anim_table != 0xEBBD):
            errors.append(f"state {src:#x}: got state/anim/$39/table "
                          f"{o.state:#x}/{o.anim_id:#x}/{o.bounce_fx}/"
                          f"{o.anim_table:#x}, want {dst:#x}/{anim:#x}/0/"
                          f"0xEBBD")

    # A state with no transition handler is left as-is (index 0..3 -> $F307).
    o.state, o.anim_table = 0x04, 0
    _b76_update(pool, o, level, player)
    if o.state != 0x04:
        errors.append("state 4 should only pick the animation table")

    # Secondary $1DD6 reset.
    o.substate = 2
    o.anim_id = 5
    pool.boss74_1dd6 = 1
    _b76_update(pool, o, level, player)
    if o.substate != 0 or o.anim_id != 0:
        errors.append("$1DD6 secondary did not reset substate/anim")
    return errors


def main() -> int:
    errors = unit_pass()
    if errors:
        print("bullet76: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("bullet76: PASS (partial: init/parent link, mirror 16/18, "
          "20->22/26->28/24->12, $1DD6 reset; aux $F173 pending)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
