#!/usr/bin/env python3
"""Species $77 — the $74 boss's persistent second child (docs/BOSS_74.md).

Init $83:F3CD, update $83:F486, secondary $83:F3F1, aux $83:F406.  Follows
the parent via parent_obj (the parent's secondary copies $1DD2); update only
reloads the parent's animation id when $38 != 0 and ticks animation when the
parent's $42 is 0.  When the global $1DDB is set the aux spawns five $75
flags-2 projectiles ($38 = 0x12..0x16, $3A = 4..0, $39/$81:EC39, $09/$81:EC3E
with the parent-$0A bit 0x40 flip, x shifted by $81:EC43 with the same flip,
y offset by the $75 $81:EB93 words), sets $1DD8 = 0x0A and frees $77.

Usage: python3 tools/check_bullet77.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy.object import (B75_SPECIES, B75_VX, B75_VY, B75_YOFF, B77_EC39,
                         B77_EC3E, B77_EC43, B77_SPECIES, ObjectPool,
                         _b77_update, _spawn_b77)


def fake_level():
    return SimpleNamespace(world_h=512, play_min_x=0, play_max_x=2048)


def parent(body=0x40, attack=0):
    return SimpleNamespace(x_fx=1900 * 256, y_fx=314 * 256,
                           body_flags=body, move_dir=2, anim_id=6,
                           saved_state=attack, burst=0)


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = fake_level()
    player = SimpleNamespace(x=0.0, y=0.0)

    pool = ObjectPool()
    par = parent()
    o = _spawn_b77(pool, par)
    if o is None:
        return ["$77 did not spawn"]
    if (o.species != B77_SPECIES or o.body_flags != 0x20 or
            o.spike_ay != 0x40 or o.anim_id != 0x0C or
            o.anim_ptr != 0xEC1D or o.hops != 0 or
            o.x_fx != 1900 * 256 or o.y_fx != 314 * 256 or
            o.parent_obj is not par):
        errors.append(f"init body/ay/anim/anim_ptr/$38/pos/link "
                      f"{o.body_flags:#x}/{o.spike_ay:#x}/{o.anim_id}/"
                      f"{o.anim_ptr:#x}/{o.hops}/{o.x_fx}/{o.y_fx}/"
                      f"{o.parent_obj is par}")

    # $38 != 0 reloads anim from the parent then clears it; no spawn without
    # $1DDB.
    par.anim_id = 0x0A
    o.hops = 3
    _b77_update(pool, o, level, player)
    if o.hops != 0 or o.anim_id != 0x0A or not o.active:
        errors.append(f"update reload $38/anim/active "
                      f"{o.hops}/{o.anim_id:#x}/{o.active}")
    if any(s.active and s.species == B75_SPECIES for s in pool.slots):
        errors.append("spawned $75 without $1DDB")

    # Secondary $1DD6 sets the flag bit in $00 (port $0A proxy).
    pool.boss74_1dd6 = 1
    _b77_update(pool, o, level, player)
    if not (o.body_flags & 0x08):
        errors.append("$1DD6 did not set the secondary flag bit")
    if not o.active:
        errors.append("$1DD6 freed $77")

    # $1DDB triggers the five-projectile volley and self-free.
    for body in (0x00, 0x40):
        pool = ObjectPool()
        par = parent(body=body)
        o2 = _spawn_b77(pool, par)
        pool.boss74_1ddb = 1
        _b77_update(pool, o2, level, player)
        if o2.active:
            errors.append(f"body {body:#x}: $77 survived the volley")
        if pool.boss74_1dd8 != 0x0A:
            errors.append(f"body {body:#x}: $1DD8={pool.boss74_1dd8:#x}, "
                          f"want 0x0A")
        kids = [s for s in pool.slots
                if s.active and s.species == B75_SPECIES]
        if len(kids) != 5:
            errors.append(f"body {body:#x}: {len(kids)} children, want 5")
            continue
        for k in kids:
            idx = k.anim_id                       # subtype 2: anim == anchor
            # Find the child by its $38 index via the spike anchor and slot
            # position: recompute from the ordered spray below.
            pass
        # Order-independent checks over the five children.
        got_idx = sorted(k.anim_id for k in kids)
        if got_idx != sorted(B77_EC39):
            errors.append(f"body {body:#x}: anchors {got_idx}, want "
                          f"{sorted(B77_EC39)}")
        # r values by anchor multiplicity (0x12 twice = r4/r3, 0x10 twice =
        # r2/r0, 0x0E once = r1) -- verify each expected r exists.
        for k in range(5):
            r = 4 - k
            want_vx, want_vy = B75_VX[0x12 + k], B75_VY[0x12 + k]
            want_md = B77_EC3E[r] ^ (0x03 if (body & 0x40) else 0)
            off = B77_EC43[r]
            want_x = (1900 - off) if not (body & 0x40) else (1900 + off)
            want_y = 314 + B75_YOFF[r]
            match = [c for c in kids
                     if c.vx_fx == want_vx and c.vy_fx == want_vy and
                     c.anim_id == B77_EC39[r] and c.burst == r]
            if not match:
                errors.append(f"body {body:#x}: missing child r={r} "
                              f"(vx {want_vx:#x} vy {want_vy:#x} "
                              f"anchor {B77_EC39[r]:#x})")
                continue
            c = match[0]
            if (c.move_dir != want_md or
                    c.body_flags != (body & 0xFF) or
                    c.x_fx != want_x * 256 or c.y_fx != want_y * 256 or
                    c.flags != 2 or c.spike_anchor != B77_EC39[r]):
                errors.append(f"body {body:#x} r={r}: md/body/x/y/flags "
                              f"{c.move_dir}/{c.body_flags:#x}/"
                              f"{c.x_fx // 256}/{c.y_fx // 256}/{c.flags}, "
                              f"want {want_md}/{body:#x}/{want_x}/"
                              f"{want_y}/2")
    return errors


def main() -> int:
    errors = unit_pass()
    if errors:
        print("bullet77: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("bullet77: PASS (init fields/parent link, $38 reload, $1DD6 flag, "
          "$1DDB volley 5x$75 flags2 tables/offsets/dir, $1DD8=0A, self-free)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
