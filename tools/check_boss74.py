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

from dcpy.object import (B74_EB88_STATE, B74_SPECIES, B74_SPAWN_X, B74_SPAWN_Y, B74_VY_LEAP, B75_VX,
                         B75_SPECIES, B76_SPECIES, B77_SPECIES, ObjectPool,
                         _b74_update, _spawn_b74)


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
    # ---- state 34 ($EA7F): countdown -> zero block, gravity, $38 toggle
    o.state = 0x22
    o.anim_frame = 2
    o.bounce_fx = 0
    o.hops = 0
    o.vy_fx = 0x0100
    o.y_fx = 100 * 256
    _b74_update(pool, o, level, pl)
    if o.anim_frame != 1 or o.state != 0x22:
        errors.append(f"state34 countdown {o.anim_frame:#x}/{o.state:#x}")
    _b74_update(pool, o, level, pl)
    # $3F hits 0: saved=0, hops++, $39=0x40; children updates; then 808D03.
    # $EA8B inc $38 then $EACA toggles it again in the same frame -> 0;
    # $39=$40 is then decremented by $EAD3 -> $3F.
    if (o.saved_state != 0 or o.hops != 0 or o.bounce_fx != 0x3F or
            c77.hops != 1 or c76.state != 0x1E or c76.anim_id != 2 or
            c76.bounce_fx != 1):
        errors.append(f"state34 zero block saved/hops/39/child "
                      f"{o.saved_state}/{o.hops}/{o.bounce_fx}/"
                      f"{c77.hops}/{c76.state:#x}/{c76.anim_id}/"
                      f"{c76.bounce_fx}")
    # gravity with positive vy ($23 bpl) skips 808CBF and applies 808D03.
    if o.vy_fx != 0x0100 - 0x40:
        errors.append(f"state34 gravity vy {o.vy_fx:#x}")
    # Subsequent frame: while $39>0 it decrements and toggles $38.
    o.bounce_fx = 5
    o.hops = 0
    o.anim_frame = 0
    _b74_update(pool, o, level, pl)
    if o.bounce_fx != 4 or o.hops != 1:
        errors.append(f"state34 $39 toggle {o.bounce_fx}/{o.hops}")
    # Landing carry: falling vy<0 over a floor -> state 36, $3F=0x1E, $39=4.
    level2 = fake_level(floor_y=320)
    o.state = 0x22
    o.anim_frame = 0
    o.bounce_fx = 0
    o.vy_fx = -0x100
    o.y_fx = 319 * 256
    _b74_update(pool, o, level2, pl)
    # Landing sets $39=4, then $EACF decrements it to 3 in the same frame.
    if (o.state != 0x24 or o.anim_frame != 0x1E or o.bounce_fx != 3 or
            o.y_fx < 320 * 256):
        errors.append(f"state34 landing state/$3F/$39/y "
                      f"{o.state:#x}/{o.anim_frame:#x}/{o.bounce_fx}/"
                      f"{o.y_fx // 256}")

    # ---- state 36 ($EAF1): $3F countdown -> state 32, $2A=$EA7C ----------
    o.state = 0x24
    o.anim_frame = 2
    o.anim_ptr = 0
    _b74_update(pool, o, level2, pl)
    if o.state != 0x24 or o.anim_frame != 1:
        errors.append("state36 counted down early")
    _b74_update(pool, o, level2, pl)
    if (o.state != 0x20 or o.anim_ptr != 0xEA7C or
            o.anim_frame != 0):
        errors.append(f"state36->32 state/$2A/$3F {o.state:#x}/"
                      f"{o.anim_ptr:#x}/{o.anim_frame:#x}")
    # $39=4 -> dec; at 0 reload 4 and toggle $38.
    o.state = 0x24
    o.anim_frame = 10
    o.bounce_fx = 1
    o.hops = 0
    _b74_update(pool, o, level2, pl)
    if o.bounce_fx != 4 or o.hops != 1 or o.state != 0x24:
        errors.append(f"state36 $39 reload/toggle {o.bounce_fx}/"
                      f"{o.hops}/{o.state:#x}")

    # ---- state 32 ($EB29): state->30, child counters, anim 6 ------------
    o.state = 0x20
    o.anim_id = 0
    o.timer = 99
    c77.hops, c76.state, c76.bounce_fx = 3, 0, 0
    _b74_update(pool, o, level2, pl)
    if (o.state != 0x1E or o.timer != 0 or c77.hops != 4 or
            c76.state != 0x1A or c76.bounce_fx != 1 or o.anim_id != 6):
        errors.append(f"state32 state/timer/c77/c76/anim "
                      f"{o.state:#x}/{o.timer}/{c77.hops}/{c76.state:#x}/"
                      f"{c76.bounce_fx}/{o.anim_id}")

    # ---- state 30 ($EB4B): wait approx. 60 frames, then $EB88 setup ----
    o.attack_flag = 0x40
    o.move_dir = 2
    o.phase = 0
    o.hops = 0
    for _ in range(59):
        _b74_update(pool, o, level2, pl)
    if o.state != 0x1E:
        errors.append(f"state30 fired early at timer {o.timer}")
    _b74_update(pool, o, level2, pl)
    # $EB88 tail (no-carry probe): $38 1->2 -> state 6, $3C=0x32, $4B=0x19,
    # $20=0x4B, $09 ^= 3, $3B=1, child77 $38++.
    if (o.state != 0x06 or o.hops != 2 or o.spit_cd != 0x32 or
            o.tail_b != 0x19 or o.vx_fx != 0x4B or o.move_dir != 1 or
            o.phase != 1 or o.anim_table != 0xEA8C or o.anim_id != 0x0C or
            o.burst != 2 or c76.state != 0x12 or c76.hops != 1 or
            c77.hops != 5 or o.tail != 0x12):
        errors.append(f"state30 trigger state/$38/$3C/$4B/$20/$09/$3B/"
                      f"$28/$0D/$3A/c76/c77/$37 {o.state:#x}/{o.hops}/"
                      f"{o.spit_cd:#x}/{o.tail_b:#x}/{o.vx_fx:#x}/"
                      f"{o.move_dir}/{o.phase}/{o.anim_table:#x}/"
                      f"{o.anim_id:#x}/{o.burst}/{c76.state:#x}/"
                      f"{c76.hops}/{c77.hops}/{o.tail:#x}")
    # ---- state 4/6/16/18 ($EB88) body --------------------------------
    o.state = 0x04
    o.phase = 0
    o.burst = 0
    o.hops = 0
    o.move_dir = 2
    c76.move_dir = 2
    c76.bounce_fx = 2
    _b74_update(pool, o, level2, pl)
    if (o.state != 0x06 or o.hops != 2 or o.phase != 1 or
            o.burst != 4 or c76.state != 0x12 or c76.bounce_fx != 3 or
            o.hide_timer != 0):
        errors.append(f"EB88 match state/$38/$3B/$3A/c76 "
                      f"{o.state:#x}/{o.hops}/{o.phase}/{o.burst}/"
                      f"{c76.state:#x}/{c76.bounce_fx}")
    state_before = o.state
    _b74_update(pool, o, level2, pl)
    if o.state != state_before or o.phase != 1 or o.hide_timer != 1:
        errors.append(f"EB88 tail wait phase/timer {o.state:#x}/"
                      f"{o.phase}/{o.hide_timer}")
    for _ in range(30):
        _b74_update(pool, o, level2, pl)
        if o.phase == 0:
            break
    if o.phase != 0 or o.hide_timer < 24:
        errors.append(f"EB88 tail did not clear $3B after wait "
                      f"(phase {o.phase}, timer {o.hide_timer})")
    c77h = c77.hops
    o.state = 0x04
    o.phase = 0
    o.hops = 0
    o.move_dir = 2
    c76.move_dir = 1
    _b74_update(pool, o, level2, pl)
    if (o.state != 0x0E or o.anim_id != 0x0A or
            o.anim_table != 0xEA8C or c77.hops != c77h + 1):
        errors.append(f"EB88 mismatch state/anim/table/c77 "
                      f"{o.state:#x}/{o.anim_id:#x}/{o.anim_table:#x}/"
                      f"{c77.hops - c77h}")
    c76.move_dir = 2
    o.move_dir = 2
    o.state = 0x04
    o.phase = 0
    o.burst = 1
    o.hops = 0
    o.anim_phase = 0
    o.ret_timer = 0
    o.bounce_fx = 0
    _b74_update(pool, o, level2, pl)
    if o.hops not in (1, 3, 4, 5):
        errors.append(f"EED2 selection hops {o.hops} not in table values")
    if o.hops == 1:
        if o.burst != 1 or o.state != 0x06:
            errors.append(f"EED2 val1 path burst/state {o.burst}/"
                          f"{o.state:#x}")
    elif o.state != B74_EB88_STATE[o.hops]:
        errors.append(f"EED2 val{o.hops} did not select matching state")
    # ---- states 8/10/12/14/20/22/24/26/28 -----------------------------
    # state 8 -> 20, sets vx $0400, timer/tail_a reset.
    o.state = 0x08
    o.vx_fx = 0
    _b74_update(pool, o, level2, pl)
    if (o.state != 0x14 or o.vx_fx != 0x0400 or o.timer != 0 or
            o.tail_a != 0):
        errors.append(f"state8->20 state/vx/timer/tail_a "
                      f"{o.state:#x}/{o.vx_fx:#x}/{o.timer}/{o.tail_a}")

    # state 10 and state 14 approximate cursor waits -> state 4.
    o.state = 0x0A
    o.timer = 0
    for _ in range(20):
        _b74_update(pool, o, level2, pl)
    if o.state != 0x04:
        errors.append(f"state10 did not reach 4: {o.state:#x}")
    o.state = 0x0E
    o.hide_timer = 0
    bf = o.body_flags
    for _ in range(18):
        _b74_update(pool, o, level2, pl)
    if o.state != 0x04 or o.body_flags != (bf ^ 0x40):
        errors.append(f"state14 did not reach 4/toggle $0A "
                      f"{o.state:#x}/{o.body_flags:#x}")

    # state 12 -> 24 (RNG $3E 0/1), state 24 -> 26 dive setup.
    o.state = 0x0C
    o.anim_phase = 5
    o.hide_timer = 0
    _b74_update(pool, o, level2, pl)
    if o.state != 0x18 or o.anim_phase not in (0, 1):
        errors.append(f"state12->24 $3E {o.state:#x}/{o.anim_phase}")
    o.state = 0x18
    o.hide_timer = 0
    o.anim_phase = 1
    o.y_fx = 300 * 256
    o.vy_fx = 0
    o.vx_fx = 0
    o.anim_table = 0
    for _ in range(18):
        _b74_update(pool, o, level2, pl)
    if (o.state != 0x1A or o.anim_phase != 2 or o.vy_fx != 0x06ED or
            o.vx_fx != 0x0180 or o.anim_table != 0xEA8C or
            o.y_fx != 292 * 256):
        errors.append(f"state24->26 state/$3E/$22/$20/$28/y "
                      f"{o.state:#x}/{o.anim_phase}/{o.vy_fx:#x}/"
                      f"{o.vx_fx:#x}/{o.anim_table:#x}/{o.y_fx // 256}")

    # state 26 landing -> EFD7 (5 flags-0 $75 at parent y+32),
    # state 28 with $3F=2, $38=0.
    before = len([c for c in pool.slots
                  if c.active and c.species == B75_SPECIES and c.flags == 0])
    o.state = 0x1A
    o.vy_fx = -0x100
    o.y_fx = 319 * 256
    o.x_fx = 1900 * 256
    _b74_update(pool, o, level2, pl)
    after = [c for c in pool.slots
             if c.active and c.species == B75_SPECIES and c.flags == 0]
    if (o.state != 0x1C or o.anim_frame != 2 or o.hops != 0 or
            len(after) < before + 5):
        errors.append(f"state26 landing state/$3F/$38/children "
                      f"{o.state:#x}/{o.anim_frame}/{o.hops}/"
                      f"{len(after) - before}")
    else:
        new5 = [c for c in after if c.x_fx == 1900 * 256 and
                c.y_fx == 352 * 256]
        if len(new5) < 5:
            errors.append(f"EFD7 children at wrong x/y: {len(new5)}")
        idx_vel = sorted(c.vx_fx for c in new5[-5:])
        if idx_vel != sorted(B75_VX[:5]):
            errors.append(f"EFD7 child indices/velocities {idx_vel}")

    # state 28 -> 4, $2A=$EA7C, y -= 12 px.
    o.state = 0x1C
    o.hide_timer = 0
    o.anim_frame = 3
    o.anim_ptr = 0
    o.y_fx = 300 * 256
    for _ in range(20):
        _b74_update(pool, o, level2, pl)
    if (o.state != 0x04 or o.anim_ptr != 0xEA7C or
            o.y_fx != 288 * 256):
        errors.append(f"state28 state/$2A/y {o.state:#x}/"
                      f"{o.anim_ptr:#x}/{o.y_fx // 256}")

    # state 20: at wait spawns 3 $78 + $39, at end -> 22/children.
    c76.move_dir = 2
    o.move_dir = 2
    o.state = 0x14
    o.timer = 0
    o.tail_a = 0
    o.tail_c = 0
    o.tail = 0
    n78 = len([c for c in pool.slots
               if c.active and c.species == 0x78])
    n39 = len([c for c in pool.slots
               if c.active and c.species == 0x39])
    for _ in range(18):
        _b74_update(pool, o, level2, pl)
    n78b = len([c for c in pool.slots if c.active and c.species == 0x78])
    n39b = len([c for c in pool.slots if c.active and c.species == 0x39])
    if n78b != n78 + 3 or n39b < n39 + 1 or o.tail_a != 1:
        errors.append(f"state20 volley $78/$39/tail_a "
                      f"{n78b - n78}/{n39b - n39}/{o.tail_a}")
    for _ in range(18):
        _b74_update(pool, o, level2, pl)
    if (o.state != 0x16 or o.anim_frame != 0x39 or o.anim_id != 0x08 or
            c76.state != 0x14 or c76.burst != 0):
        errors.append(f"state20 end state/$3F/anim/c76 "
                      f"{o.state:#x}/{o.anim_frame:#x}/{o.anim_id:#x}/"
                      f"{c76.state:#x}/{c76.burst}")
    # state 22 countdown -> state 4.
    o.state = 0x16
    o.anim_frame = 1
    _b74_update(pool, o, level2, pl)
    if o.state != 0x04:
        errors.append(f"state22 did not return to 4: {o.state:#x}")
    return errors


def main() -> int:
    errors = unit_pass()
    if errors:
        print("boss74: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("boss74: PASS (all 19 state slots exercised: init/0/2/4/6/8/10/12/14/16/18/20/22/24/26/28/30/32/34/36; cursor waits approximated)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
