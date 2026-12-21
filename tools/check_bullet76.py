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

from dcpy.object import (B75_SPECIES, B75_VX, B75_VY, B75_YOFF, B76_EB9F,
                         B76_SPECIES, ObjectPool, _b76_update, _spawn_b76)


def fake_level(floor_y=None):
    w, h = 160, 48
    attrs = [0] * (w * h)
    if floor_y is not None:
        cy = int(floor_y // 16)
        for cx in range(w):
            attrs[cy * w + cx] = 0xE1
    return SimpleNamespace(
        world_h=512, play_min_x=0, play_max_x=2048,
        collision=SimpleNamespace(cell=16, width=w, height=h,
                                  attrs=attrs))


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

    # ---- aux $F173: $1DD8 countdown -> 2x $75 flags 2 (indices 0x16/0x15)
    pool = ObjectPool()
    level = fake_level()
    par = parent()
    par.body_flags = 0x40
    par.x_fx = 1900 * 256
    par.y_fx = 384 * 256
    o = _spawn_b76(pool, par)
    o.body_flags = 0x40
    pool.boss74_1dd8 = 2
    _b76_update(pool, o, level, player)
    if pool.boss74_1dd8 != 1 or o.substate != 0:
        errors.append(f"aux countdown 2->1 got {pool.boss74_1dd8}/"
                      f"{o.substate}")
    _b76_update(pool, o, level, player)
    kids = [s for s in pool.slots
            if s.active and s.species == B75_SPECIES]
    if (pool.boss74_1dd8 != 0 or pool.boss74_1dd6 != 0 or
            o.substate != 2 or len(kids) != 2 or
            o.eye_scale != 384 or o.burst != 1916 or
            o.hops != 5 or o.bounce_fx != 2 or o.spit_left != 4 or
            o.move_dir != 1 or o.vx_fx != 0x49 or o.vy_fx != 0x6ED or
            pool.boss74_1dd7 != 1 or o.anim_id != 0x0E):
        errors.append(f"aux setup: count/1dd6/sub/kids/3E/3A/38/39/40/09/"
                      f"vx/vy/1dd7/anim {pool.boss74_1dd8}/"
                      f"{pool.boss74_1dd6}/{o.substate}/{len(kids)}/"
                      f"{o.eye_scale}/{o.burst}/{o.hops}/{o.bounce_fx}/"
                      f"{o.spit_left}/{o.move_dir}/{o.vx_fx:#x}/"
                      f"{o.vy_fx:#x}/{pool.boss74_1dd7}/{o.anim_id:#x}")
    else:
        for k in range(2):
            r = 2 - k
            idx = 0x16 - k
            want_md = (0x01 if (r & 2) else 0x02) ^ 0x03
            c = kids[k]
            if (c.vx_fx != B75_VX[idx] or c.vy_fx != B75_VY[idx] or
                    c.move_dir != want_md or c.burst != r or
                    c.spike_anchor != (r & 2) or
                    c.anim_id != (r & 2) or c.body_flags != 0x40 or
                    c.x_fx != 1916 * 256 or
                    c.y_fx != (384 + B75_YOFF[r]) * 256):
                errors.append(f"aux shot k={k}: vx/vy/md/burst/anchor/"
                              f"anim/body/x/y {c.vx_fx:#x}/{c.vy_fx:#x}/"
                              f"{c.move_dir}/{c.burst}/{c.spike_anchor}/"
                              f"{c.anim_id}/{c.body_flags:#x}/"
                              f"{c.x_fx // 256}/{c.y_fx // 256}")

    # Four more updates: $40 4->3->2->1->0; at 0 it emits 2 more shots
    # ($38 5,6) at ($3A, $3E+$EB93[5]) with $EB9F anim ids.
    for _ in range(4):
        _b76_update(pool, o, level, player)
    kids = [s for s in pool.slots
            if s.active and s.species == B75_SPECIES]
    if len(kids) != 4 or o.spit_left != 4 or o.bounce_fx != 2:
        errors.append(f"aux volley: kids/40/39 {len(kids)}/"
                      f"{o.spit_left}/{o.bounce_fx}")
    else:
        new = kids[2:]
        got_idx = sorted(k.vx_fx for k in new)
        if got_idx != sorted((B75_VX[5], B75_VX[6])):
            errors.append(f"aux volley indices velocities {got_idx}")
        if any(k.x_fx != 1916 * 256 or
               k.y_fx != (384 + 8) * 256 or k.burst != 5 or
               k.anim_id not in B76_EB9F for k in new):
            errors.append("aux volley shot x/y/burst/anchor mismatch")
        if new[0].anim_id == new[1].anim_id:
            errors.append("aux volley RNG repeated the previous $3C")

    # Carry branch: $808CBF returns carry -> substate 4, anim 0x10, $1DD7++.
    pool = ObjectPool()
    level = fake_level(floor_y=320)
    par = parent()
    when = _spawn_b76(pool, par)
    when.y_fx = 320 * 256
    when.vy_fx = -0x80
    when.substate = 2
    when.spit_left = 4
    _b76_update(pool, when, level, player)
    if (when.substate != 4 or when.anim_id != 0x10 or
            pool.boss74_1dd7 != 1):
        errors.append(f"carry branch sub/anim/1dd7 {when.substate}/"
                      f"{when.anim_id:#x}/{pool.boss74_1dd7}")
    return errors


def main() -> int:
    errors = unit_pass()
    if errors:
        print("bullet76: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("bullet76: PASS (init/parent link, mirror 16/18, transitions, "
          "$1DD6 reset, aux F173 countdown/2-shot setup/volley/carry; "
          "capsule $8287E9 effect and $0F table selection not modelled)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
