#!/usr/bin/env python3
"""Species $75 — the $74 boss's ice-shard projectile (docs/BOSS_74.md).

Init $83:F01D, update $83:F0EE (spawner when $03 bit 0), secondary $F0A5,
aux $F09E ($828777 free).  Velocity tables $81:EB35 (vx) and $81:EB63 (vy),
18 slots by the caller-set $38; $38 odd flips the facing and $81:EB93 adds a
y offset when $03 == 2; $38=0x12 skips the body flags.

Usage: python3 tools/check_bullet75.py
Exit 0 pass, 1 fail.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy.object import (B75_SPECIES, B75_SPAWN_LAST, B75_VX, B75_VY,
                         B75_YOFF, ObjectPool, _b75_update, _boss74_rng,
                         _spawn_b75)


def fake_level():
    return SimpleNamespace(world_h=512, play_min_x=0, play_max_x=2048)


def parent(x=1984, y=384, body=0x20, move=1):
    return SimpleNamespace(x_fx=x * 256, y_fx=y * 256,
                           body_flags=body, move_dir=move)


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = fake_level()
    player = SimpleNamespace(x=0.0, y=0.0)

    # ---- init: slot 0, facing right --------------------------------------
    pool = ObjectPool()
    seed = pool.boss74_rng
    o = _spawn_b75(pool, parent(), flags=0, index=0, move_dir=1)
    want_anim = ((_boss74_rng(SimpleNamespace(boss74_rng=seed)) & 3) << 1)
    if o is None:
        return ["$75 did not spawn"]
    if (o.species != B75_SPECIES or o.vx_fx != B75_VX[0] or
            o.vy_fx != B75_VY[0] or o.spike_ay != 0x40 or
            o.body_flags != 0x60 or o.move_dir != 1 or o.hops != 0 or
            o.anim_id != want_anim or o.x_fx != 1984 * 256 or
            o.y_fx != 384 * 256):
        errors.append(f"init slot0 vx/vy/ay/body/dir/$38/anim/pos "
                      f"{o.vx_fx:#x}/{o.vy_fx:#x}/{o.spike_ay}/"
                      f"{o.body_flags:#x}/{o.move_dir}/{o.hops}/"
                      f"{o.anim_id}/{o.x_fx}/{o.y_fx}")
    # First update: vy -= 0x40, y -= vy, x += vx.
    y0, x0 = o.y_fx, o.x_fx
    _b75_update(pool, o, level, player)
    if (o.vy_fx != B75_VY[0] - 0x40 or o.y_fx != y0 - (B75_VY[0] - 0x40) or
            o.x_fx != x0 + B75_VX[0] or o.hops != 1 or o.anim_phase != 0):
        errors.append(f"update slot0 vy/y/x/$38/$0C {o.vy_fx:#x}/"
                      f"{o.y_fx - y0}/{o.x_fx - x0}/{o.hops}/"
                      f"{o.anim_phase:#x}")

    # ---- odd slot flips the facing and clears $0A bit 6 ------------------
    pool = ObjectPool()
    o_odd = _spawn_b75(pool, parent(), flags=0, index=1, move_dir=1)
    if (o_odd.move_dir != 2 or o_odd.body_flags != 0x20 or
            o_odd.vx_fx != B75_VX[1] or o_odd.vy_fx != B75_VY[1]):
        errors.append(f"init slot1 dir/body/vx/vy {o_odd.move_dir}/"
                      f"{o_odd.body_flags:#x}/{o_odd.vx_fx:#x}/"
                      f"{o_odd.vy_fx:#x}")
    # Move left now: x -= vx.
    x0 = o_odd.x_fx
    _b75_update(pool, o_odd, level, player)
    if o_odd.x_fx != x0 - B75_VX[1]:
        errors.append("move_dir=2 did not subtract vx from x")

    # ---- $38 >= 0x12 keeps the incoming body flags -----------------------
    pool = ObjectPool()
    parent_bf = 0x70
    o_hi = _spawn_b75(pool, parent(body=parent_bf), flags=0, index=0x12,
                      move_dir=2, body_flags=parent_bf)
    if o_hi.body_flags != parent_bf:
        # $38 >= 0x12 skips the 0x20 write; index falls back to 0 velocity.
        errors.append(f"slot 0x12 body flags {o_hi.body_flags:#x}, "
                      f"want {parent_bf:#x}")
    if o_hi.vx_fx != B75_VX[0x12] or o_hi.vy_fx != B75_VY[0x12]:
        errors.append("slot 0x12 velocity is not $EB35/$EB63[0x12]")

    # ---- the 5-frame hidden/frame cycle ($0C) ----------------------------
    pool = ObjectPool()
    o_c = _spawn_b75(pool, parent(), flags=0, index=0, move_dir=1)
    for _ in range(4):
        _b75_update(pool, o_c, level, player)
    if o_c.hops != 4:
        errors.append(f"$38 before wrap {o_c.hops}, want 4")
    _b75_update(pool, o_c, level, player)
    if o_c.hops != 1 or o_c.anim_phase != 0x80:
        errors.append(f"wrap $38/$0C {o_c.hops}/{o_c.anim_phase:#x}, "
                      f"want 1/0x80")
    _b75_update(pool, o_c, level, player)
    if o_c.anim_phase != 0:
        errors.append("$0C not cleared after the wrap frame")

    # ---- gravity clamp at -0x600 -----------------------------------------
    pool = ObjectPool()
    o_g = _spawn_b75(pool, parent(), flags=0, index=0, move_dir=1)
    o_g.vy_fx = -0x1000
    y0 = o_g.y_fx
    _b75_update(pool, o_g, level, player)
    if o_g.vy_fx != -0x600:
        errors.append(f"gravity clamp vy {o_g.vy_fx:#x}, want -0x600")
    if o_g.y_fx != y0 + 0x600:
        errors.append("clamped y does not add 6 px")

    # ---- $03 == 2: y offset by $3A and anim id from $39 ------------------
    pool = ObjectPool()
    o_v = _spawn_b75(pool, parent(), flags=2, index=0, move_dir=1,
                     burst=1, anchor=0x15)
    if (o_v.y_fx != (384 + B75_YOFF[1]) * 256 or o_v.anim_id != 0x15):
        errors.append(f"$03=2 y/anim {o_v.y_fx // 256}/"
                      f"{o_v.anim_id:#x}, want {384 + B75_YOFF[1]}/0x15")

    # ---- spawner: 13 children ($38 5..0x11) and self-free ---------------
    pool = ObjectPool()
    spawner = _spawn_b75(pool, parent(), flags=1, index=0, move_dir=1)
    frames = 0
    while spawner.active and frames < 100:
        _b75_update(pool, spawner, level, player)
        frames += 1
    kids = [s for s in pool.slots
            if s.active and s.species == B75_SPECIES and s is not spawner]
    if spawner.active:
        errors.append("spawner never freed itself")
    if frames != 24:
        errors.append(f"spawner freed after {frames} updates, want 24")
    if len(kids) != 13:
        errors.append(f"spawner emitted {len(kids)} children, want 13")
    else:
        want_vx = list(B75_VX[5:18])
        got_vx = sorted(k.vx_fx for k in kids)
        got_vy = sorted(k.vy_fx for k in kids)
        if got_vx != sorted(want_vx) or got_vy != sorted(B75_VY[5:18]):
            errors.append("spawner children do not cover velocity slots "
                          "5..0x11")
        if any(k.hops != 0 for k in kids):
            errors.append("spawner child did not reset $38 to 0")
        if any(k.x_fx != 1984 * 256 or k.y_fx != 384 * 256 for k in kids):
            errors.append("spawner child not at the parent's pixel")
        if any(k.anim_id not in (0, 2, 4, 6) for k in kids):
            errors.append("spawner child anim id outside the RNG set")

    # ---- offscreen / lifetime removal ------------------------------------
    pool = ObjectPool()
    o_far = _spawn_b75(pool, parent(x=10, y=10), flags=0, index=0)
    o_far.x_fx = -100 * 256
    _b75_update(pool, o_far, level, player)
    if o_far.active:
        errors.append("offscreen $75 stayed active")
    pool = ObjectPool()
    o_old = _spawn_b75(pool, parent(), flags=0, index=0)
    o_old.timer = 600
    _b75_update(pool, o_old, level, player)
    if o_old.active:
        errors.append("expired $75 stayed active")
    return errors


def main() -> int:
    errors = unit_pass()
    if errors:
        print("bullet75: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("bullet75: PASS (init 23-slot tables/flip/$39-$3A variant, gravity clamp, "
          "$0C cycle, spawner 13 children + free, bounds removal)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
