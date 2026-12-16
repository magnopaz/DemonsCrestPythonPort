#!/usr/bin/env python3
"""Area 7 — the $1D ghost and $73 bat state machines (docs/DARK_ROOM.md).

The handlers were transcribed from the ROM:
  * $1D ghost ($82:BD25): state 0 hidden waiting for the player (120x112) and
    light; state 2 plays animation 0 (78-frame loop, $7F:03C4) and scans for
    the nearest $05 flame at the loop point; state 10 is the 64-frame turn
    animation (mirror flips on update 40); state 4 chases the flame with
    $809D8E/$809EE3 row 7 and switches to state 6 within |dx|+|dy| < 12;
    state 6 plays animation 4 (60 frames, $7F:03EC), clears the flame on
    update 30 and rescans on update 60; state 8 plays animation 8 (62 frames,
    $7F:0406) and hides again.
  * $73 bat ($83:DD06): state 0 perches until dark and the player is inside
    the $81:E9D4 96x80 wake box from a bit-$10-clear direction; state 2 flies
    with $809EE3 row 0, re-aims every 4 frames, only wakeable in the dark,
    retreats to state 4 on light/collision, latches into state 8 (bites,
    follows the player for 140 frames) and detaches with a 60-frame
    re-engage countdown; state 6 is a 60-frame stun back to the perch.

Unit and runtime checks cover those state transitions and the light side
switching (lit = ghost, dark = bats).  The visual sheets are baked from the
dark_place take (`bake_dark_room.py`).

Exit 77 when the binary or assets are missing.

Usage: python3 tools/check_dark_enemies.py [--binary tools/demonscrest-py]
                                          [--assets assets/generated]
                                          [--tmp DIR]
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

from dcpy.consts import LEVEL_OBJECT_UNKNOWN  # noqa: E402
from dcpy.object import (BAT_ATTACH_FRAMES, BAT_SPECIES, GHOST_ABSORB_KILL,  # noqa: E402
                         GHOST_SCAN_FRAMES, GHOST_SPECIES, GHOST_TURN_FRAMES,
                         GHOST_VANISH_FRAMES, LIGHT_SPECIES, ObjectPool,
                         _spawn_light, objects_init, objects_update)

AREA = 7


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--binary", type=Path, default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path, default=ROOT / "assets" / "generated")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def _level(ghost_x=254.0, ghost_y=349.0, bat_x=328.0, bat_y=24.0):
    return SimpleNamespace(
        area_id=AREA,
        objects=[SimpleNamespace(species=LIGHT_SPECIES, flags=0,
                                 type=LEVEL_OBJECT_UNKNOWN, x=120.0, y=136.0),
                 SimpleNamespace(species=LIGHT_SPECIES, flags=0,
                                 type=LEVEL_OBJECT_UNKNOWN, x=184.0, y=136.0),
                 SimpleNamespace(species=GHOST_SPECIES, flags=0x80,
                                 type=LEVEL_OBJECT_UNKNOWN,
                                 x=ghost_x, y=ghost_y),
                 SimpleNamespace(species=BAT_SPECIES, flags=0x80,
                                 type=LEVEL_OBJECT_UNKNOWN,
                                 x=bat_x, y=bat_y)],
        spawners=[], play_min_x=0.0, play_max_x=1024.0, play_min_y=0.0,
        play_max_y=512.0, world_w=1024.0, world_h=512.0, spawns=[],
        collision=SimpleNamespace(cell=16, width=64, height=32,
                                  attrs=bytearray(64 * 32)),
        bg=[], bg_count=0, sprites=[], transitions=[])


def _player(x=48.0, y=188.0):
    return SimpleNamespace(x=x, y=y, x_fx=int(x * 256),
                           y_fx=int(y * 256), hp=20, max_hp=20,
                           invuln_timer=0, crest_form=0, active_talisman=0,
                           hurt_event=False, knockback_timer=0,
                           knockback_dir=0, facing=1, state=0)


def _active(pool, species):
    return [o for o in pool.slots if o.active and o.species == species]


def _ghost_pass() -> list[str]:
    errors: list[str] = []
    level = _level()
    pool = ObjectPool()
    objects_init(pool, level)
    ghost = _active(pool, GHOST_SPECIES)[0]
    if not ghost.hidden or ghost.state != 0:
        errors.append("ghost must start hidden in state 0")
    player = _player(48.0, 188.0)
    objects_update(pool, level, player)
    if not ghost.hidden:
        errors.append("ghost woke while the player was outside its 120x112 box")

    # Move the player inside the wake box: state 2, visible.
    player.x, player.y = 240.0, 300.0
    player.x_fx, player.y_fx = int(player.x * 256), int(player.y * 256)
    objects_update(pool, level, player)
    if ghost.hidden or ghost.state != 2:
        errors.append(f"ghost did not appear in state 2 (hidden={ghost.hidden}, "
                      f"state={ghost.state})")
    # The loop point is 78 frames after entering state 2.
    for _ in range(GHOST_SCAN_FRAMES):
        objects_update(pool, level, player)
    if ghost.state not in (4, 10):
        errors.append(f"ghost did not acquire a flame after the loop "
                      f"(state={ghost.state})")
    if ghost.target_slot < 0:
        errors.append("ghost has no target flame")
    x0, y0 = ghost.x_fx, ghost.y_fx
    for _ in range(GHOST_TURN_FRAMES + 30):
        # Keep the brazier light alive across the long setup; its 164-frame
        # lifetime is tested in check_dark_room.py.
        for o in pool.slots:
            if o.species == LIGHT_SPECIES:
                o.timer = 0
                o.active = True
        objects_update(pool, level, player)
    if (ghost.x_fx, ghost.y_fx) == (x0, y0):
        errors.append("ghost did not move toward its flame")
    if ghost.target_slot < 0:
        errors.append("ghost lost its target flame")
        return errors
    target = pool.slots[ghost.target_slot]
    ghost.x_fx = target.x_fx + 4 * 256
    ghost.y_fx = target.y_fx + 4 * 256
    ghost.move_dir = 0
    ghost.state = 4
    oy = ghost.y_fx
    objects_update(pool, level, player)
    # Because state4 moves first, put it on top and let the next frame check.
    ghost.x_fx = target.x_fx + 4 * 256
    ghost.y_fx = target.y_fx + 4 * 256
    ghost.move_dir = 0
    for _ in range(3):
        if ghost.state == 6:
            break
        ghost.x_fx = target.x_fx + 4 * 256
        ghost.y_fx = target.y_fx + 4 * 256
        ghost.move_dir = 0
        objects_update(pool, level, player)
    if ghost.state != 6:
        errors.append(f"ghost did not enter the absorb state (state={ghost.state})")
    for _ in range(GHOST_ABSORB_KILL):
        objects_update(pool, level, player)
    if target.active:
        errors.append("ghost absorb did not extinguish the target flame")

    # Vanish: remove all lights and force a rescan.
    for o in pool.slots:
        if o.species == LIGHT_SPECIES:
            o.active = False
    ghost.state = 4
    objects_update(pool, level, player)
    if ghost.state != 8:
        errors.append(f"ghost did not vanish without flames (state={ghost.state})")
    for _ in range(GHOST_VANISH_FRAMES):
        objects_update(pool, level, player)
    if ghost.state != 0 or not ghost.hidden:
        errors.append("ghost did not return to hidden state 0 after vanish")
    return errors


def _bat_pass() -> list[str]:
    errors: list[str] = []
    level = _level()
    pool = ObjectPool()
    objects_init(pool, level)
    bat = _active(pool, BAT_SPECIES)[0]
    ghost = _active(pool, GHOST_SPECIES)[0]
    player = _player(360.0, 90.0)
    # Lit room: the bat stays perched.
    objects_update(pool, level, player)
    if bat.state != 0:
        errors.append(f"bat left its perch while the room was lit "
                      f"(state={bat.state})")

    # Dark: the player is down-right inside the wake box -> state 2.
    for o in pool.slots:
        if o.species == LIGHT_SPECIES:
            o.active = False
    objects_update(pool, level, player)
    if bat.state != 2:
        errors.append(f"bat did not wake in the dark (state={bat.state})")
    bx0, by0 = bat.x_fx, bat.y_fx
    for _ in range(12):
        objects_update(pool, level, player)
    if bat.state != 2 or (bat.x_fx, bat.y_fx) == (bx0, by0):
        errors.append("bat did not fly toward the player in state 2")

    # A relit flame sends it into the state-4 retreat.
    _spawn_light(pool, level.objects[0])
    objects_update(pool, level, player)
    if bat.state != 4 or bat.move_dir != 8:
        errors.append(f"light did not send the bat to state 4 "
                      f"(state={bat.state}, dir={bat.move_dir})")
    if bat.reacquire_flag:
        errors.append("light-triggered retreat must clear the re-engage flag")
    # State-4 re-engage after the 60-frame countdown.
    bat.state = 4
    bat.reacquire_flag = 1
    bat.burst = 2
    for _ in range(2):
        objects_update(pool, level, player)
    if bat.state != 2 or not bat.dash_timer:
        errors.append(f"bat state 4 did not re-engage state 2 "
                      f"(state={bat.state}, dash={bat.dash_timer})")
    # Stun: state 6 counts 60 frames to state 0.
    bat.state = 6
    bat.burst = 2
    for _ in range(2):
        objects_update(pool, level, player)
    if bat.state != 0:
        errors.append(f"bat state 6 did not return to the perch "
                      f"(state={bat.state})")

    # Contact latch: put the bat on the player in the dark.
    for o in pool.slots:
        if o.species == LIGHT_SPECIES:
            o.active = False
    player.hp = 20
    player.invuln_timer = 0
    player.x, player.y = 360.0, 90.0
    player.x_fx, player.y_fx = int(player.x * 256), int(player.y * 256)
    bat.x_fx = player.x_fx - 4 * 256
    bat.y_fx = player.y_fx - 4 * 256
    bat.state = 2
    bat.turn_flag = 0
    bat.hidden = False
    hp0 = player.hp
    objects_update(pool, level, player)
    if bat.state != 8:
        errors.append(f"bat contact did not latch state 8 (state={bat.state})")
    if player.hp >= hp0:
        errors.append("bat latch did not damage the player")
    if bat.turn_timer > BAT_ATTACH_FRAMES:
        errors.append("bat attach timer is wrong")
    # Follows the player's position while latched.
    player.x, player.y = 380.0, 100.0
    player.x_fx, player.y_fx = int(player.x * 256), int(player.y * 256)
    objects_update(pool, level, player)
    if abs(bat.x_fx - player.x_fx) > 12 * 256:
        errors.append("latched bat did not follow the player")
    # Detach on light: state 4 with the re-engage flag.
    _spawn_light(pool, level.objects[0])
    objects_update(pool, level, player)
    if bat.state != 4 or not bat.reacquire_flag:
        errors.append(f"bat did not detach to state 4 on light "
                      f"(state={bat.state}, reacquire={bat.reacquire_flag})")
    return errors


def unit_pass() -> list[str]:
    return _ghost_pass() + _bat_pass()


def runtime_pass(args: argparse.Namespace, tmp: Path) -> list[str]:
    trace = tmp / "objects.csv"
    env = dict(os.environ,
               DC_AREA=str(AREA),
               DC_RUN_FRAMES="500",
               DC_TRACE_OBJECTS=str(trace),
               DC_HOLD_PLAYER="240,330",
               DC_START_X="240", DC_START_Y="330",
               DC_NO_AUDIO="1", DC_NO_SAVE="1", DC_NO_STORY="1",
               DC_NO_RENDER="1")
    for key in ("DC_DEMO", "DC_STATE", "DC_TITLE", "DC_CAMPAIGN",
                "DC_DARK_ROOM"):
        env.pop(key, None)
    proc = subprocess.run([str(args.binary), "--assets", str(args.assets)],
                          cwd=ROOT, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=180)
    if proc.returncode != 0:
        return [f"binary exited {proc.returncode}\n" + proc.stdout[-1200:]]
    if not trace.is_file():
        return ["no DC_TRACE_OBJECTS output"]
    rows = list(csv.DictReader(open(trace)))
    ghost_states = {int(r["state"]) for r in rows
                    if int(r["species"]) == GHOST_SPECIES}
    bat_states = {int(r["state"]) for r in rows
                  if int(r["species"]) == BAT_SPECIES}
    if 2 not in ghost_states:
        return [f"the ghost never woke in area 7 runtime (states "
                f"{sorted(ghost_states)})"]
    if 4 not in ghost_states and 10 not in ghost_states:
        return [f"the ghost never acquired a flame (states "
                f"{sorted(ghost_states)})"]
    # Lights expire around frame 164; bats wake in the dark if the player is
    # in their box (the held start position is inside the 255,280 bat's).
    if 2 not in bat_states:
        return [f"the bat never woke after the lights died (states "
                f"{sorted(bat_states)})"]
    return []


def main() -> int:
    args = parse_args()
    if not args.binary.is_file():
        print("dark enemies: no binary (skip)")
        return 77
    if not (args.assets / f"room_area{AREA}.json").is_file():
        print("dark enemies: no assets (skip)")
        return 77
    anim_path = args.assets / "species_anim.json"
    if anim_path.is_file():
        import json
        anim = json.loads(anim_path.read_text()).get("species", {})
        missing = [key for key in ("05", "1d", "73")
                   if not anim.get(key, {}).get("frames")]
        if missing:
            print(f"dark enemies: FAIL missing baked sheets {missing}")
            return 1
    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-dark-enemies-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)
    errors = unit_pass() + runtime_pass(args, tmp)
    if errors:
        print("dark enemies: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("dark enemies: PASS (ghost wake/scan/chase/absorb/vanish; bat "
          "perch/wake/fly/retreat/re-engage/stun/latch)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
