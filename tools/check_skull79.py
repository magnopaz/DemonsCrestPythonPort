#!/usr/bin/env python3
"""Species $79 — the bouncing skull-ball (docs/SKULL_79.md).

Update $83:E09B dispatches through $E091: 0=E0C5, 2=E114, 4=E258, 6=E281,
8=E2C3.  Init $83:DF75; secondary hit reaction $83:DFF9; aux $DFD3; the
shards are species $7A (init $83:E318, update $83:E373).

This checker covers:
  unit      spawn fields (HP 1, 5x12 hitbox, $38=3, $0A=0x30, anchor y,
            $3B/$3E timers, facing right/left); state-0 rise / rest / state-2
            fall / rest cycle and the exact timer fields; the 16-frame probe
            (anchor-12 box, 52x80 vs 256x80 for $03 bit 4, launch state 4,
            vertical direction and anim by $03 bit 0); state 4 -> 6 at
            vy==0; state 6 anchor crossing and the $E9EC/$E9EE speed tables;
            state 8 phase/accel/anim flip; the fireball hit reaction
            (knockback stun, restore, saved dir/anim), the side-change
            shatter branch, the strong branch (3 shards + state 8 + hits),
            and the $7A shard spawn offsets/velocities/anim plus its gravity
            arc, -0x600 clamp and removal
  runtime   area 9 spawns the 5 $79 records at their record positions,
            stays in x, oscillates through states 0 and 2, and spawns no
            $7A shard without a hit

Usage: python3 tools/check_skull79.py [--binary tools/demonscrest-py]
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
from dcpy.object import (ObjectPool, SHARD_TABLE,  # noqa: E402
                         SPIKE_FALL_AY,
                         SPIKE_FALL_PHASE, SPIKE_FALL_VY,
                         SPIKE_KNOCK_AX, SPIKE_KNOCK_VX,
                         SPIKE_LAUNCH_VX, SPIKE_LAUNCH_VY,
                         SPIKE_RESTORE_WAIT, SPIKE_SHARD_SPECIES,
                         SPIKE_SPECIES, SPIKE_SPEED_TABLE,
                         _spawn_spike, _spike_on_hit, _spike_shard_update,
                         _spike_update)

AREA = 9
FRAMES = 140


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path,
                    default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path,
                    default=ROOT / "assets" / "generated")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def fake_level(area: int = AREA):
    return SimpleNamespace(world_h=224, play_min_x=0, play_max_x=2048,
                           area_id=area)


def spawn(flags: int = 0x80, x: int = 489, y: int = 124, player=None):
    pool = ObjectPool()
    p = player or SimpleNamespace(x=float(x) + 20.0, y=float(y))
    _spawn_spike(pool, SimpleNamespace(species=SPIKE_SPECIES, flags=flags,
                                       x=x, y=y), p)
    o = next((s for s in pool.slots
              if s.active and s.species == SPIKE_SPECIES), None)
    return pool, o, p


def active(pool, species=SPIKE_SPECIES):
    return [s for s in pool.slots if s.active and s.species == species]


def step(pool, level, player, n: int = 1):
    for _ in range(n):
        for o in active(pool):
            _spike_update(pool, o, level, player)


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = fake_level()

    # ---- spawn ----------------------------------------------------------
    pool, o, p = spawn()
    if o is None:
        return ["the $79 record did not spawn"]
    if (o.type != OBJECT_ENEMY or o.hp != 1 or o.damage != 0 or
            o.hops != 3 or o.phase != 0x10 or o.probe_timer != 0x10 or
            o.spike_ay != 0x10 or o.vy_fx != 0 or o.anim_id != 0x0A or
            o.state != 0 or o.spike_anchor != 124):
        errors.append(f"spawn fields hp/dmg/$38/$3B/$3E/$26/vx/anim/state/"
                      f"anchor {o.hp}/{o.damage}/{o.hops}/{o.phase}/"
                      f"{o.probe_timer}/{o.spike_ay}/{o.vy_fx}/"
                      f"{o.anim_id}/{o.state}/{o.spike_anchor}")
    if (o.body_flags != 0x70 or (o.move_dir & 3) != 1 or
            o.target_x_fx != 1):
        errors.append(f"init facing right: $0A/$09/$3F "
                      f"{o.body_flags:#x}/{o.move_dir:#x}/{o.target_x_fx}")
    _pool2, o_left, _p2 = spawn(player=SimpleNamespace(x=460.0, y=124.0))
    if (o_left.body_flags != 0x30 or (o_left.move_dir & 3) != 2 or
            o_left.target_x_fx != 2):
        errors.append(f"init facing left: $0A/$09/$3F "
                      f"{o_left.body_flags:#x}/{o_left.move_dir:#x}/"
                      f"{o_left.target_x_fx}")

    # ---- state 0 -> rest -> state 2 -> rest -> state 0 ------------------
    far = SimpleNamespace(x=1500.0, y=140.0)
    pool, o, _ = spawn()
    step(pool, level, far)
    if o.vy_fx != 0x10 or o.y_fx != 124 * 256:
        errors.append(f"state0 frame1 vy/y {o.vy_fx}/{o.y_fx / 256.0}, "
                      f"want 0x10/124")
    y0 = o.y_fx
    seen = [0]
    f = 1
    while f < 300 and o.state == 0:
        step(pool, level, far)
        f += 1
        if o.state == 2:
            seen.append(2)
            break
    if o.state != 2:
        errors.append("state 0 never reached state 2")
    else:
        if (o.phase != 8 or o.vy_fx != 0 or o.spike_ay != 8 or
                o.hide_timer != 0 or o.anim_id != 6 or o.spit_cd != 0):
            errors.append(f"state0->2 tail phase/vy/ay/$43/anim/$3C "
                          f"{o.phase}/{o.vy_fx}/{o.spike_ay}/"
                          f"{o.hide_timer}/{o.anim_id}/{o.spit_cd}")
        if o.y_fx >= y0:
            errors.append("state 0 did not rise (y did not decrease)")
    y_top = o.y_fx
    f2 = 0
    while f2 < 300 and o.state == 2:
        step(pool, level, far)
        f2 += 1
    if o.state != 0:
        errors.append("state 2 never reached state 0")
    else:
        if (o.phase != 0x10 or o.vy_fx != 0 or o.spike_ay != 8 or
                o.hide_timer != 0 or o.anim_id != 0x0A or o.spit_cd != 0):
            errors.append(f"state2->0 tail phase/vy/ay/$43/anim/$3C "
                          f"{o.phase}/{o.vy_fx}/{o.spike_ay}/"
                          f"{o.hide_timer}/{o.anim_id}/{o.spit_cd}")
        if o.y_fx <= y_top:
            errors.append("state 2 did not fall (y did not increase)")

    # ---- the 16-frame probe and launch ----------------------------------
    # Player right next to the record, at the anchor-12 height.
    left = SimpleNamespace(x=489.0, y=124.0 - 12.0)
    pool, o, _ = spawn(flags=0x80, player=left)
    step(pool, level, left, 15)
    if o.state != 0:
        errors.append(f"probe launched early (state {o.state} after 15)")
    step(pool, level, left)
    if o.state != 4 or o.spike_anchor != 124 - 12:
        errors.append(f"probe launch state/anchor {o.state}/"
                      f"{o.spike_anchor}, want 4/112")
    if (o.move_dir != 9 or o.anim_id != 0x0A or o.hide_timer != 0 or
            o.vx_fx != SPIKE_LAUNCH_VX or
            o.vy_fx != SPIKE_LAUNCH_VY - 6 or
            o.spike_ay != 6 or o.probe_timer != 0):
        errors.append(f"launch fields dir/anim/$43/vx/vy/ay/$3E "
                      f"{o.move_dir:#x}/{o.anim_id:#x}/{o.hide_timer}/"
                      f"{o.vx_fx:#x}/{o.vy_fx:#x}/{o.spike_ay}/"
                      f"{o.probe_timer}")

    # $03 bit 0 set: launch down (bit 4) with anim 6 and $43=1.
    pool, o, _ = spawn(flags=0x81, player=left)
    step(pool, level, left, 16)
    if (o.state != 4 or o.move_dir != 5 or o.anim_id != 6 or
            o.hide_timer != 1):
        errors.append(f"bit0 launch state/dir/anim/$43 {o.state}/"
                      f"{o.move_dir:#x}/{o.anim_id}/{o.hide_timer}, "
                      f"want 4/5/6/1")

    # $03 bit 2 widens the probe to 256 half-width.
    wide = SimpleNamespace(x=489.0 - 120.0, y=124.0 - 12.0)
    pool, o, _ = spawn(flags=0x80, player=wide)
    step(pool, level, wide, 16)
    if o.state != 0:
        errors.append("narrow probe fired at dx=120")
    pool, o, _ = spawn(flags=0x84, player=wide)
    step(pool, level, wide, 16)
    if o.state != 4:
        errors.append(f"wide probe (bit 2) did not fire at dx=120 "
                      f"(state {o.state})")
    outside = SimpleNamespace(x=489.0 - 300.0, y=124.0 - 12.0)
    pool, o, _ = spawn(flags=0x84, player=outside)
    step(pool, level, outside, 16)
    if o.state != 0:
        errors.append("wide probe fired at dx=300")

    # Player on the left: launch moves left, anim 0x0A.
    left_side = SimpleNamespace(x=489.0 - 30.0, y=124.0 - 12.0)
    pool, o, _ = spawn(flags=0x80, player=left_side)
    step(pool, level, left_side, 16)
    if o.state != 4 or (o.move_dir & 3) != 2 or (o.move_dir & 0x0C) != 0x08:
        errors.append(f"left launch state/dir {o.state}/{o.move_dir:#x}")

    # ---- state 4 -> state 6 at vy == 0 ----------------------------------
    pool, o, _ = spawn()
    o.state = 4
    o.move_dir = 9          # right + up
    o.hide_timer = 0
    o.spike_anchor = 112
    o.vx_fx = 0x0080
    o.vy_fx = 0x0102
    o.spike_ay = 6
    o.anim_id = 0x0A
    frames = 0
    while o.state == 4 and frames < 60:
        step(pool, level, far)
        frames += 1
    if o.state != 6 or frames != 43:
        errors.append(f"state4 vy==0 after {frames} frames -> state "
                      f"{o.state}, want 43/6")
    if (o.move_dir != 5 or o.anim_id != 6):
        errors.append(f"state4->6 dir/anim {o.move_dir:#x}/{o.anim_id}, "
                      f"want 5/6")
    # y kept rising while vy>0: y is above the launch point.
    if o.y_fx >= 112 * 256:
        errors.append("state4 did not rise above the launch")

    # ---- state 6 anchor crossing and speed tables -----------------------
    for bit0, hide, want_vy in ((0, 0, 0x0144), (0, 1, 0x0180),
                                (1, 0, 0x0180), (1, 1, 0x0144)):
        pool, o, _ = spawn(flags=0x80 | bit0)
        o.state = 6
        o.move_dir = 4 | (1 if bit0 else 2)   # down
        o.hide_timer = hide
        o.spike_anchor = 300 if hide else 112
        o.y_fx = 200 * 256
        o.vy_fx = 0
        o.spike_ay = 6
        step(pool, level, far)
        if o.state != 4 or o.hide_timer != (hide ^ 1) or \
                o.vy_fx != want_vy:
            errors.append(f"state6 toggle bit0={bit0} hide={hide}: "
                          f"state/{o.hide_timer}/{o.vy_fx:#x}, "
                          f"want 4/{hide ^ 1}/{want_vy:#x}")
    # No toggle while on the wrong side of the line.
    pool, o, _ = spawn(flags=0x80)
    o.state = 6
    o.move_dir = 9          # up
    o.hide_timer = 0
    o.spike_anchor = 112
    o.y_fx = 100 * 256      # already above the anchor: 112 >= 100 -> return
    o.vy_fx = 12
    o.spike_ay = 6
    step(pool, level, far)
    if o.state != 6:
        errors.append("state 6 toggled while above the anchor with $43=0")
    o.hide_timer = 1
    o.y_fx = 200 * 256      # hide 1 returns while anchor < y
    step(pool, level, far)
    if o.state != 6:
        errors.append("state 6 toggled below the anchor with $43=1")

    # ---- state 8 ---------------------------------------------------------
    pool, o, _ = spawn()
    o.state = 8
    o.phase = 3
    o.hide_timer = 0
    o.spike_ay = 0x2A
    o.vy_fx = 0
    o.move_dir = 4          # down
    o.y_fx = 100 * 256
    o.anim_id = 0x0C
    step(pool, level, far)
    if o.phase != 2 or o.vy_fx != -0x2A:
        errors.append(f"state8 frame1 phase/vy {o.phase}/{o.vy_fx}, "
                      f"want 2/-0x2A")
    step(pool, level, far, 2)
    if (o.phase != 0x18 or o.hide_timer != 1 or o.move_dir != 8 or
            o.anim_id != 0x08):
        errors.append(f"state8 wrap phase/$43/dir/anim {o.phase}/"
                      f"{o.hide_timer}/{o.move_dir:#x}/{o.anim_id:#x}, "
                      f"want 0x18/1/8/0x08")

    # ---- ordinary fireball hit (flags 1): stun, knockback, restore ------
    right = SimpleNamespace(x=600.0, y=140.0)
    pool, o, p = spawn(flags=0x80, x=489, y=124, player=right)
    o.target_x_fx = 1
    x_before = o.x_fx
    _spike_on_hit(pool, o, p, flags=1)
    if (o.turn_flag != 1 or o.state != 4 or o.anim_id != 8 or
            o.vx_fx != SPIKE_KNOCK_VX - SPIKE_KNOCK_AX or
            o.spike_ax != SPIKE_KNOCK_AX or
            o.move_dir != 2 or o.spike_saved_dir != 9 or
            o.spike_saved_anim != 0x0A):
        errors.append(f"ordinary hit turn/state/anim/vx/ax/dir/saved "
                      f"{o.turn_flag}/{o.state}/{o.anim_id:#x}/"
                      f"{o.vx_fx:#x}/{o.spike_ax:#x}/{o.move_dir:#x}/"
                      f"{o.spike_saved_dir:#x}/{o.spike_saved_anim:#x}")
    if len(active(pool, SPIKE_SHARD_SPECIES)) != 0:
        errors.append("ordinary hit spawned shards")
    if o.x_fx >= x_before:
        errors.append("ordinary hit did not move the object left")
    knock_frames = 0
    while o.turn_flag and knock_frames < 80:
        step(pool, level, p)
        knock_frames += 1
    if o.turn_flag != 0:
        errors.append("ordinary hit never restored from the stun")
    elif knock_frames < 15:
        errors.append(f"ordinary stun too short ({knock_frames} frames)")
    elif (o.move_dir != 9 or o.anim_id != 0x0A or o.vx_fx != 0x80):
        errors.append(f"ordinary restore dir/anim/vx {o.move_dir:#x}/"
                      f"{o.anim_id:#x}/{o.vx_fx:#x}, want 9/0x0A/0x80")
    if o.turn_flag == 0 and knock_frames > 30:
        errors.append(f"ordinary stun too long ({knock_frames} frames)")

    # ---- side-change shatter branch ($DFC2) -----------------------------
    pool, o, _ = spawn(flags=0x80, player=right)
    o.target_x_fx = 1
    left_player = SimpleNamespace(x=400.0, y=124.0)
    _spike_on_hit(pool, o, left_player, flags=1)
    shards = active(pool, SPIKE_SHARD_SPECIES)
    if len(shards) != 3 or o.anim_id != 0 or (o.move_dir & 3) != 1 or \
            o.turn_flag != 0:
        errors.append(f"side-change hit dir/anim/turn/shards "
                      f"{o.move_dir:#x}/{o.anim_id}/{o.turn_flag}/"
                      f"{len(shards)}")
    parent_x = (o.x_fx >> 8) << 8
    parent_y = (o.y_fx >> 8) << 8
    for s in shards:
        idx = s.hops
        vx, vy, yoff, xoff, anim = SHARD_TABLE[idx]
        want_x = parent_x + (xoff * 256 if (s.body_flags & 0x40)
                             else -xoff * 256)
        want_y = parent_y - yoff * 256
        if (s.x_fx != want_x or s.y_fx != want_y or s.vx_fx != vx or
                s.vy_fx != vy or s.anim_id != anim or
                s.spike_ay != 0x40 or s.hp != 1 or s.damage != 0):
            errors.append(f"shard {idx} pos/vel/anim/ay/hp "
                          f"({s.x_fx / 256.0:.0f},{s.y_fx / 256.0:.0f})/"
                          f"{s.vx_fx:#x}/{s.vy_fx:#x}/{s.anim_id:#x}/"
                          f"{s.spike_ay}/{s.hp}/{s.damage}")
        if (s.move_dir & 3) != (o.move_dir & 3):
            errors.append(f"shard {idx} did not copy the parent $09")
        if idx == 0 and s.attack_flag != 2:
            errors.append("shard 0 did not set $0B=2")

    # ---- strong hit (flags $0C02): shards, state 8, hits counter --------
    pool, o, p = spawn(flags=0x80, x=489, y=124, player=right)
    o.target_x_fx = 1
    _spike_on_hit(pool, o, p, flags=0x0800)
    if (o.turn_flag != 1 or o.hops != 0 or o.hp != 1 or o.state != 8 or
            o.spike_ay != SPIKE_FALL_AY or o.vy_fx != SPIKE_FALL_VY or
            o.phase != SPIKE_FALL_PHASE or o.hide_timer != 0 or
            o.spike_saved_dir != 5 or o.spike_saved_anim != 4 or
            o.anim_id != 2 or o.spike_hits != 1):
        errors.append(f"strong hit turn/hops/hp/state/ay/vy/phase/$43/"
                      f"saved/anim/hits {o.turn_flag}/{o.hops}/{o.hp}/"
                      f"{o.state}/{o.spike_ay:#x}/{o.vy_fx:#x}/"
                      f"{o.phase:#x}/{o.hide_timer}/{o.spike_saved_dir:#x}/"
                      f"{o.spike_saved_anim}/{o.anim_id}/{o.spike_hits}")
    if len(active(pool, SPIKE_SHARD_SPECIES)) != 3:
        errors.append("strong hit did not spawn 3 shards")
    frames = 0
    while o.turn_flag and frames < 80:
        step(pool, level, p)
        frames += 1
    if o.turn_flag != 0:
        errors.append("strong hit never restored from the stun")
    elif (o.state != 8 or o.move_dir != 5 or o.anim_id != 4 or
            o.vx_fx != 0x80):
        errors.append(f"strong restore state/dir/anim/vx {o.state}/"
                      f"{o.move_dir:#x}/{o.anim_id}/{o.vx_fx:#x}, "
                      f"want 8/5/4/0x80")
    pool, o, p = spawn(flags=0x80, x=489, y=124, player=right)
    o.target_x_fx = 1
    _spike_on_hit(pool, o, p, flags=0x0802)
    if o.spike_hits != 0:
        errors.append("flags bit 1 (0x0002) incremented the hit counter")

    # ---- $7A shard physics ------------------------------------------------
    pool, o, p = spawn(flags=0x80, x=489, y=124, player=right)
    o.target_x_fx = 1
    _spike_on_hit(pool, o, left_player, flags=1)
    shard = next(s for s in active(pool, SPIKE_SHARD_SPECIES)
                 if s.hops == 2)
    x0, y0 = shard.x_fx, shard.y_fx
    _spike_shard_update(pool, shard, level, p)
    want_vy = 0x0200 - 0x40
    if shard.vy_fx != want_vy:
        errors.append(f"shard vy after a step {shard.vy_fx:#x}, "
                      f"want {want_vy:#x}")
    if shard.y_fx != y0 - want_vy or shard.x_fx <= x0:
        errors.append("shard arc: y did not subtract vy or x not right")
    shard.vy_fx = -0x1000
    _spike_shard_update(pool, shard, level, p)
    if shard.vy_fx != -0x0600:
        errors.append(f"shard clamp vy {shard.vy_fx:#x}, want -0x600")
    shard.timer = 601
    _spike_shard_update(pool, shard, level, p)
    if shard.active:
        errors.append("shard survived past its lifetime")
    return errors


def runtime_pass(args: argparse.Namespace, tmp: Path) -> list[str]:
    env = dict(os.environ,
               DC_AREA=str(AREA), DC_START_X="470", DC_START_Y="200",
               DC_RUN_FRAMES=str(FRAMES),
               DC_TRACE_OBJECTS=str(tmp / "objects.csv"),
               DC_TRACE_CSV=str(tmp / "player.csv"),
               DC_NO_AUDIO="1", DC_NO_SAVE="1", DC_NO_STORY="1",
               DC_NO_RENDER="1")
    for key in ("DC_DEMO", "DC_STATE", "DC_TITLE", "DC_CAMPAIGN"):
        env.pop(key, None)
    if not args.binary.is_file():
        return ["no binary"]
    try:
        proc = subprocess.run(
            [str(args.binary), "--assets", str(args.assets)],
            cwd=ROOT, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return ["runtime timed out"]
    if proc.returncode != 0:
        return [f"binary exited {proc.returncode}\n{proc.stdout[-1000:]}"]
    rows = list(csv.DictReader(open(tmp / "objects.csv")))
    spikes = [r for r in rows if int(r["species"]) == SPIKE_SPECIES]
    if not spikes:
        return ["no species $79 records in the area-9 trace"]
    by_slot: dict[str, list] = {}
    for r in spikes:
        by_slot.setdefault(r["slot"], []).append(r)
    errors: list[str] = []
    if len(by_slot) != 5:
        errors.append(f"{len(by_slot)} $79 slots in area 9, want 5")
    starts = {r["x"] for r in (rs[0] for rs in by_slot.values())}
    if starts != {"489.000", "920.000", "958.000", "1366.000",
                  "1454.000"}:
        errors.append(f"$79 record x positions {sorted(starts)}")
    if any(r["type"] != str(int(OBJECT_ENEMY)) for r in spikes):
        errors.append("a $79 record is not OBJECT_ENEMY")
    for slot, rs in by_slot.items():
        states = {int(r["state"]) for r in rs}
        if not ({0, 2} <= states):
            errors.append(f"slot {slot} states {sorted(states)}, "
                          f"want 0 and 2")
        if len({r["x"] for r in rs}) != 1:
            errors.append(f"slot {slot} drifted in x without a hit")
        ys = [float(r["y"]) for r in rs]
        if max(ys) - min(ys) < 0.5:
            errors.append(f"slot {slot} did not bob (y range "
                          f"{min(ys):.1f}..{max(ys):.1f})")
    if any(int(r["species"]) == SPIKE_SHARD_SPECIES for r in rows):
        errors.append("$7A shards appeared without any hit")
    return errors


def main() -> int:
    args = parse_args()
    if not args.binary.is_file():
        print("skull79: no binary (skip)")
        return 77
    if not (args.assets / f"room_area{AREA}.json").is_file():
        print("skull79: no assets (skip)")
        return 77
    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-79-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)
    errors = unit_pass() + runtime_pass(args, tmp)
    if errors:
        print("skull79: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("skull79: PASS (HP1, states 0/2/4/6/8, probe/launch, hit stun, "
          "strong shatter + $7A shards, area-9 trace)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
