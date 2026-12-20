#!/usr/bin/env python3
"""Species $65 — the boneyard skeletal arms (docs/HANDS_65.md).

Update $83:A727 dispatches on $05 through $A732 (states 0,2,4,6,8):
  * 0 $A73C: sub 0->2 (anim 0, $3A=8) -> 4; at sub 4 the side gate (record
    flags bit 6: $B0 fires for a player on the LEFT, $F0 on the RIGHT),
    4 nested $809CA4 boxes $DD0F/13/17/1B (6/56/96/120 x 80) into $3A zones
    0/0x10/0x20 (6..56 / 56..96 / 96..120; inside 6 or outside 120: return),
    then RNG $BC904B picks $DD1F[$3A + rng&15] (0x81/82/83 -> state 2 with
    $3B=1/2/3, 4 or 6); a player >= 0x2A px below forces state 2/$3B=1.
    Every state-0 frame also probes the wall tile at x +/-0x30 (side from
    $0A bit 6), y+8: attr & $E0 != $E0 -> state 6 sub 0.
  * 2 $A7E7: sub 0 -> anim 2, $3A=0x39, $3D=0, $3C=0x0A (child spawn $AA57
    is NOT modelled); sub 2 timeout -> anim 0, $3A=$3C; sub 4 dec $3B:
    0 -> state 0, else support solid -> sub 0 again; broken -> state 6.
  * 4 $A82F: sub 0 -> anim 4, $3A=0x4E, $3C=0x0E; sub 2 at $3A=$13 stores
    the |dx| band (2/4/6/8/10 for 24/48/74/96/128) in $3D, at 0 -> anim 0,
    $3A=0x10; sub 4 -> state 0.
  * 6 $A891: sub 0 faces the player, anim 6, $3A=0x1E; sub 2 -> $20=0x0175,
    $26=0x40 hop; sub 4 moves with wall/ground collision; contact -> sub 6
    (5 frames) -> flips $09^=3 / $0A^=$40 -> sub 4.

This checker covers:
  unit      spawn fields/HP; state-0 cycle and support probe; side gate
            ($B0 left / $F0 right); zone thresholds and the decision table
            (state 2 $3B, 4, 6) with the LCG; state 2 timers/loop/state-0
            exit; state 4 wound-up band and timers; state 6 face+hop+turn
  runtime   area 9 boot (8 records, HP 5); the 402 hand triggers 0->4->0 and
            then state 2 with the player at (375,310); the 475 ($F0) hand and
            the far $B0 hands stay 0; hidden arms do not hurt a player
            standing right next to them

Usage: python3 tools/check_bonehands.py [--binary tools/demonscrest-py]
                                        [--assets assets/generated]
Exit 77 when the binary or assets are missing.
"""

from __future__ import annotations

import argparse
import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy.consts import OBJECT_ENEMY  # noqa: E402
from dcpy.object import (BONEHANDS_ATTACK_REST,  # noqa: E402
                         BONEHANDS_ATTACK_WIND, BONEHANDS_ALERT,
                         BONEHANDS_DECISION, BONEHANDS_HP, BONEHANDS_SPECIES,
                         BONEHANDS_TIMER_I, BONEHANDS_TIMER_II, ObjectPool,
                         _bonehands_side, _bonehands_state0_probe,
                         _bonehands_update, _spawn_bonehands)

AREA = 9
START_X = 375
START_Y = 310
FRAMES = 420


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path,
                    default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path,
                    default=ROOT / "assets" / "generated")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def set_tile(level, x: float, y: float, attr: int = 0xE1) -> None:
    c = level.collision
    cx, cy = int(x // c.cell), int(y // c.cell)
    if 0 <= cx < c.width and 0 <= cy < c.height:
        c.attrs[cy * c.width + cx] = attr


def fake_level(area_id: int = AREA, support: bool = True) -> SimpleNamespace:
    w, h = 96, 48
    attrs = [0] * (w * h)
    level = SimpleNamespace(
        collision=SimpleNamespace(cell=16, width=w, height=h, attrs=attrs),
        area_id=area_id)
    if support:
        # Wall side of the $B0 record at (402,302): +0x30 tiles.
        for x in range(440, 464, 8):
            set_tile(level, x, 310.0)
        # The $F0 record at (475,301): -0x30 tiles.
        for x in range(416, 440, 8):
            set_tile(level, x, 309.0)
        # Ground row at y=320 for the state-6 hop.
        for cx in range(w):
            set_tile(level, cx * 16 + 8.0, 320.0)
    return level


def spawn(flags: int = 0xB0, x: float = 402.0, y: float = 302.0,
          level=None):
    pool = ObjectPool()
    _spawn_bonehands(pool,
                     SimpleNamespace(species=BONEHANDS_SPECIES, flags=flags,
                                     x=x, y=y),
                     level or fake_level())
    o = next((s for s in pool.slots
              if s.active and s.species == BONEHANDS_SPECIES), None)
    return pool, o


def step(pool, o, level, player, n: int = 1) -> None:
    for _ in range(n):
        _bonehands_update(pool, o, level, player)


def unit_pass() -> list[str]:
    errors: list[str] = []
    far = SimpleNamespace(x=1500.0, y=302.0)
    level = fake_level()

    # ---- spawn -----------------------------------------------------------
    pool, o = spawn()
    if o is None:
        return ["the $65 arm was not spawned as an enemy"]
    if (o.type != OBJECT_ENEMY or o.hp != BONEHANDS_HP or o.state != 0 or
            o.substate != 0 or o.body_flags != 0xB0):
        errors.append(f"spawn type/hp/state/sub/$0A {o.type}/{o.hp}/"
                      f"{o.state}/{o.substate}/{o.body_flags:#04x}")
    if _bonehands_side(o) != 0x30:
        errors.append(f"$B0 side {_bonehands_side(o)}, want +0x30")
    pool, o_f = spawn(flags=0xF0, x=475.0, y=301.0)
    if _bonehands_side(o_f) != -0x30:
        errors.append(f"$F0 side {_bonehands_side(o_f)}, want -0x30")

    # ---- state 0: cycle and support -------------------------------------
    pool, o = spawn()
    step(pool, o, level, far)
    if o.substate != 2 or o.burst != 8 or o.anim_id != 0:
        errors.append(f"state0 sub0 -> sub/burst/anim {o.substate}/"
                      f"{o.burst}/{o.anim_id}, want 2/8/0")
    step(pool, o, level, far, 7)
    if o.substate != 2:
        errors.append(f"state0 sub2 left after 7 frames (sub {o.substate})")
    step(pool, o, level, far)
    if o.substate != 4 or o.state != 0:
        errors.append(f"state0 sub2 timeout -> {o.state}/{o.substate}, "
                      f"want 0/4")
    no_support = fake_level(support=False)
    pool, o = spawn(level=no_support)
    step(pool, o, no_support, far)
    if o.state != 6 or o.substate != 0:
        errors.append(f"lost support -> {o.state}/{o.substate}, want 6/0")

    # ---- side gate and zones ---------------------------------------------
    pool, o = spawn()
    o.substate = 4
    _bonehands_state0_probe(o, pool, SimpleNamespace(x=432.0, y=302.0))
    if o.state != 0:
        errors.append("$B0 arm fired with the player on the right")
    pool, o = spawn()
    o.substate = 4
    _bonehands_state0_probe(o, pool, SimpleNamespace(x=403.0, y=302.0))
    if o.state != 0:
        errors.append("$B0 arm fired with the player inside the 6 px box")
    pool, o = spawn()
    o.substate = 4
    _bonehands_state0_probe(o, pool, SimpleNamespace(x=402.0 - 140.0,
                                                     y=302.0))
    if o.state != 0:
        errors.append("$B0 arm fired with the player outside 120 px")

    # Zones: dx 30 -> 0x00, dx 80 -> 0x10, dx 110 -> 0x20.
    for dx, zone in ((30.0, 0x00), (80.0, 0x10), (110.0, 0x20)):
        pool, o = spawn()
        o.substate = 4
        player = SimpleNamespace(x=402.0 - dx, y=302.0)
        _bonehands_state0_probe(o, pool, player)
        if o.burst != zone:
            errors.append(f"dx {dx:.0f} zone {o.burst:#04x}, want {zone:#04x}")
    # $F0 fires for a player on the right, same zones.
    pool, o = spawn(flags=0xF0, x=475.0, y=301.0)
    o.substate = 4
    _bonehands_state0_probe(o, pool, SimpleNamespace(x=475.0 + 30.0,
                                                     y=301.0 + 20.0))
    if o.state == 0:
        errors.append("$F0 arm did not fire with the player on the right")

    # Decision table: use a seed whose next LCG low nibble is 0 for zone 0
    # (index 0 -> $83: state 2, $3B=3) and for zone 0x20 (index 32 -> $83).
    def seed_for_nibble(want: int) -> int:
        for seed in range(0x10000):
            high = ((seed * 3) >> 8) & 0xFF
            low = (high + (seed & 0xFF)) & 0xFF
            if (low & 0x0F) == want and seed > 0x100:
                return seed
        raise AssertionError("no seed")

    pool, o = spawn()
    pool.bonehands_rng = seed_for_nibble(0)
    o.substate = 4
    _bonehands_state0_probe(o, pool, SimpleNamespace(x=402.0 - 30.0,
                                                     y=302.0))
    if o.state != 2 or o.phase != 3 or o.substate != 0:
        errors.append(f"table idx0 -> state/3B/sub {o.state}/{o.phase}/"
                      f"{o.substate}, want 2/3/0")
    pool, o = spawn()
    pool.bonehands_rng = seed_for_nibble(6)
    o.substate = 4
    _bonehands_state0_probe(o, pool, SimpleNamespace(x=402.0 - 30.0,
                                                     y=302.0))
    if o.state != BONEHANDS_DECISION[6]:
        errors.append(f"table idx6 -> state {o.state}, "
                      f"want {BONEHANDS_DECISION[6]}")
    # Downward gate: the player >= 0x2A below forces state 2/$3B=1.
    pool, o = spawn()
    o.substate = 4
    _bonehands_state0_probe(o, pool, SimpleNamespace(x=402.0 - 30.0,
                                                     y=302.0 + 0x2A + 5))
    if o.state != 2 or o.phase != 1:
        errors.append(f"below gate -> state/3B {o.state}/{o.phase}, "
                      f"want 2/1")

    # ---- state 2 timers, loop and exit ----------------------------------
    pool, o = spawn()
    o.state = 2
    o.substate = 0
    o.phase = 1
    step(pool, o, level, far)
    if (o.substate != 2 or o.anim_id != 2 or
            o.burst != BONEHANDS_TIMER_I or o.spit_cd != BONEHANDS_TIMER_II):
        errors.append(f"state2 sub0 -> sub/anim/burst/3C {o.substate}/"
                      f"{o.anim_id}/{o.burst}/{o.spit_cd}")
    step(pool, o, level, far, BONEHANDS_TIMER_I - 1)
    if o.substate != 2:
        errors.append("state2 sub2 left early")
    step(pool, o, level, far)
    if o.substate != 4 or o.anim_id != 0 or o.burst != BONEHANDS_TIMER_II:
        errors.append(f"state2 sub2 timeout -> sub/anim/burst "
                      f"{o.substate}/{o.anim_id}/{o.burst}")
    step(pool, o, level, far, BONEHANDS_TIMER_II)
    if o.state != 0 or o.substate != 0:
        errors.append(f"state2 phase 1 exit -> {o.state}/{o.substate}")

    # phase 2 with support: loops back to sub 0 once, then exits.
    pool, o = spawn()
    o.state = 2
    o.substate = 0
    o.phase = 2
    step(pool, o, level, far, 1 + BONEHANDS_TIMER_I + BONEHANDS_TIMER_II)
    if o.substate != 0 or o.phase != 1 or o.state != 2:
        errors.append(f"state2 loop -> state/sub/phase {o.state}/"
                      f"{o.substate}/{o.phase}, want 2/0/1")
    step(pool, o, level, far, 1 + BONEHANDS_TIMER_I + BONEHANDS_TIMER_II)
    if o.state != 0:
        errors.append(f"state2 phase 2 did not exit (state {o.state})")

    # broken support in the loop -> state 6.
    broken = fake_level(support=False)
    pool, o = spawn(level=broken)
    o.state = 2
    o.substate = 0
    o.phase = 2
    step(pool, o, broken, far, 1 + BONEHANDS_TIMER_I + BONEHANDS_TIMER_II)
    if o.state != 6 or o.substate != 0:
        errors.append(f"state2 broken support -> {o.state}/{o.substate}")

    # ---- state 4 band and timers ----------------------------------------
    pool, o = spawn()
    o.state = 4
    o.substate = 0
    player = SimpleNamespace(x=402.0 - 30.0, y=302.0)
    step(pool, o, level, player)
    if (o.substate != 2 or o.anim_id != 4 or
            o.burst != BONEHANDS_ATTACK_WIND):
        errors.append(f"state4 sub0 -> sub/anim/burst {o.substate}/"
                      f"{o.anim_id}/{o.burst}")
    step(pool, o, level, player,
         BONEHANDS_ATTACK_WIND - 0x13 - 1)
    if o.burst != 0x14:
        errors.append(f"state4 burst before band {o.burst:#x}, want 0x14")
    step(pool, o, level, player)              # 0x14 -> 0x13
    if o.burst != 0x13:
        errors.append(f"state4 burst at band frame {o.burst:#x}, want 0x13")
    step(pool, o, level, player)              # band computed, 0x13 -> 0x12
    if o.spit_left != 4 or o.burst != 0x12:   # dx 30: < 48 -> band Y = 4
        errors.append(f"state4 band for dx 30: $3D={o.spit_left} "
                      f"burst {o.burst:#x}, want 4/0x12")
    step(pool, o, level, player, 0x12)
    if o.substate != 4 or o.anim_id != 0 or \
            o.burst != BONEHANDS_ATTACK_REST:
        errors.append(f"state4 timeout -> sub/anim/burst {o.substate}/"
                      f"{o.anim_id}/{o.burst}")
    step(pool, o, level, player, BONEHANDS_ATTACK_REST)
    if o.state != 0 or o.substate != 0:
        errors.append(f"state4 rest exit -> {o.state}/{o.substate}")

    # ---- state 6: face, hop on the ground, turn -------------------------
    pool, o = spawn()
    o.state = 6
    o.substate = 0
    o.y_fx = 302 * 256
    player = SimpleNamespace(x=402.0 - 30.0, y=302.0)
    step(pool, o, level, player)
    if (o.substate != 2 or o.anim_id != 6 or o.burst != BONEHANDS_ALERT or
            o.move_dir != 2 or (o.body_flags & 0x40) != 0):
        errors.append(f"state6 sub0 -> sub/anim/burst/dir/$0A {o.substate}/"
                      f"{o.anim_id}/{o.burst}/{o.move_dir}/"
                      f"{o.body_flags:#04x}, want 2/6/30/2/0xb0")
    step(pool, o, level, player, BONEHANDS_ALERT)
    if o.substate != 4 or o.vx_fx != 0x0175 or o.vy_fx != 0:
        errors.append(f"state6 hop start -> sub/vx/vy {o.substate}/"
                      f"{o.vx_fx:#x}/{o.vy_fx}")
    x0 = o.x_fx
    turned = False
    for _ in range(80):
        step(pool, o, level, player)
        if o.move_dir == 1:
            turned = True
            break
    if not turned:
        errors.append("state6 never turned around after landing")
    if o.x_fx >= x0:
        errors.append("state6 hop did not move toward the player (left)")
    if abs(o.y_fx / 256.0 - 320.0) > 2.0:
        errors.append(f"state6 landed at y {o.y_fx / 256.0:.2f}, want ~320")
    if o.body_flags & 0x40 == 0:
        errors.append("state6 turn did not flip $0A bit 6")
    return errors


def runtime_pass(args: argparse.Namespace, tmp: Path) -> list[str]:
    def run(tag: str, sx: int, sy: int, frames: int):
        env = dict(os.environ,
                   DC_AREA=str(AREA),
                   DC_START_X=str(sx), DC_START_Y=str(sy),
                   DC_RUN_FRAMES=str(frames),
                   DC_TRACE_OBJECTS=str(tmp / f"objects_{tag}.csv"),
                   DC_TRACE_CSV=str(tmp / f"player_{tag}.csv"),
                   DC_NO_AUDIO="1", DC_NO_SAVE="1", DC_NO_STORY="1",
                   DC_NO_RENDER="1")
        for key in ("DC_DEMO", "DC_STATE", "DC_TITLE", "DC_CAMPAIGN"):
            env.pop(key, None)
        proc = subprocess.run([str(args.binary), "--assets", str(args.assets)],
                              cwd=ROOT, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True,
                              timeout=180)
        if proc.returncode != 0:
            raise RuntimeError(f"binary exited {proc.returncode}\n"
                               + proc.stdout[-1000:])
        objs = [r for r in csv.DictReader(open(tmp / f"objects_{tag}.csv"))
                if int(r["species"]) == BONEHANDS_SPECIES]
        pl = list(csv.DictReader(open(tmp / f"player_{tag}.csv")))
        return objs, pl

    errors: list[str] = []
    try:
        objs, _pl = run("main", START_X, START_Y, FRAMES)
    except RuntimeError as exc:
        return [str(exc)]
    if not objs:
        return ["no species $65 object in the area-9 trace"]
    first: dict[str, dict] = {}
    by_slot: dict[str, list] = {}
    for r in objs:
        first.setdefault(r["slot"], r)
        by_slot.setdefault(r["slot"], []).append(r)
    if len(first) != 8:
        errors.append(f"{len(first)} $65 slots in area 9, want 8")
    if any(r["type"] != str(int(OBJECT_ENEMY)) for r in first.values()):
        errors.append("a $65 record did not enter the pool as OBJECT_ENEMY")
    if any(r["hp"] != str(BONEHANDS_HP) for r in first.values()):
        errors.append("area-9 arm HP != 5")
    around = {r["x"]: slot for slot, r in first.items()}
    slot402 = around.get("402.000")
    slot475 = around.get("475.000")
    if slot402 is None:
        errors.append("the (402,302) $65 record did not spawn")
    else:
        states = [int(r["state"]) for r in by_slot[slot402]]
        seq = [s for i, s in enumerate(states)
               if i == 0 or states[i - 1] != s]
        if 4 not in seq:
            errors.append(f"(402) arm never took the state-4 attack "
                          f"(states {seq})")
        if 2 not in seq:
            errors.append(f"(402) arm never took the state-2 loop "
                          f"(states {seq})")
        if any(a != 0 and b == 0 for a, b in zip(seq, seq[1:])):
            pass
        elif 0 not in seq:
            errors.append("(402) arm never returned to state 0")
        if seq[:4] != [0, 4, 0, 2]:
            errors.append(f"(402) state order {seq[:6]}, want 0,4,0,2,...")
        if max(float(r["x"]) for r in by_slot[slot402]) != 402.0:
            errors.append("(402) arm moved in state 0/2/4")
    for x, slot in around.items():
        if x in ("475.000", "755.000", "1175.000", "1192.000"):
            states = {int(r["state"]) for r in by_slot[slot]}
            if states != {0}:
                errors.append(f"arm at x={x} left state 0 "
                              f"(states {sorted(states)})")

    # Hidden arm directly under a standing player must not hurt: player at
    # (395,310) lands on the ground right beside the (402,302) arm.
    try:
        objs2, pl2 = run("near", 395, 310, 90)
    except RuntimeError as exc:
        return errors + [str(exc)]
    if not pl2:
        errors.append("no player trace for the hidden-arm probe")
    else:
        hp0 = int(pl2[0]["hp"])
        hp_min = min(int(r["hp"]) for r in pl2)
        if hp_min < hp0:
            errors.append(f"hidden arm hurt the player (hp {hp0} -> {hp_min})")
    return errors


def main() -> int:
    args = parse_args()
    if not args.binary.is_file():
        print("bonehands: no binary (skip)")
        return 77
    if not (args.assets / f"room_area{AREA}.json").is_file():
        print("bonehands: no assets (skip)")
        return 77
    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-65-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)
    errors = unit_pass() + runtime_pass(args, tmp)
    if errors:
        print("bonehands: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("bonehands: PASS (HP5, side/zone decision table, states 0/2/4/6, "
          "hop, area-9 trace)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
