#!/usr/bin/env python3
"""Assert the port uses the ROM's hit boxes, not a fixed +/-12 square.

The ROM's target-side pass ($82:880F) subtracts the attacker's and the
target's half extents before the sign test (docs/COMBAT_HIT.md).  The player
fireball's record ($81:D614) is 4x4 and the ghoul's ($81:DE87) is 8x15, so a
shot 18 px above the ghoul's origin still hits while a 12x12 box would miss.

This checker has two passes:

  unit      builds one ghoul and one projectile and drives
            objects_check_projectiles at several offsets
  runtime   boots area 2 (the floating ghoul over the x=1000 ledge), reads
            DC_TRACE_PROJECTILES/DC_TRACE_OBJECTS and proves a real hit plus
            the measured spawn offset (player.x +/- 18, player.y - 8)

Exit 77 when the binary or the assets are missing.

Usage: python3 tools/check_hit_geometry.py [--binary tools/demonscrest-py]
                                          [--assets assets/generated] [--tmp DIR]
"""

from __future__ import annotations

import argparse
import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy import hitboxes  # noqa: E402
from dcpy.consts import OBJECT_ENEMY  # noqa: E402
from dcpy.object import ObjectPool, objects_check_projectiles  # noqa: E402
from dcpy.projectile import (  # noqa: E402
    PLAYER_FIREBALL_X_OFFSET, PLAYER_FIREBALL_Y_OFFSET, ProjectilePool)

FX = 256


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path, default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path, default=ROOT / "assets" / "generated")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def unit_pass(assets: Path) -> list[str]:
    errors: list[str] = []
    hitboxes.load(str(assets))

    if hitboxes.FIREBALL_HALF != (4, 4):
        errors.append(f"fireball half is {hitboxes.FIREBALL_HALF}, want (4, 4)")
    ghoul = hitboxes.half(0x67)
    if ghoul != (8, 15):
        errors.append(f"ghoul half is {ghoul}, want (8, 15) (record $81:DE87)")
    if (PLAYER_FIREBALL_X_OFFSET, PLAYER_FIREBALL_Y_OFFSET) != (18, 8):
        errors.append("fireball spawn offsets are "
                      f"{(PLAYER_FIREBALL_X_OFFSET, PLAYER_FIREBALL_Y_OFFSET)},"
                      " want (18, 8)")

    def trial(dx: float, dy: float) -> bool:
        pool = ObjectPool()
        ghoul_obj = pool.slots[0]
        ghoul_obj.active = True
        ghoul_obj.type = OBJECT_ENEMY
        ghoul_obj.species = 0x67
        ghoul_obj.hp = 5
        ghoul_obj.x_fx = 100 * FX
        ghoul_obj.y_fx = 100 * FX
        shots = ProjectilePool()
        shot = shots.slots[0]
        shot.active = True
        shot.x_fx = int((100.0 + dx) * FX)
        shot.y_fx = int((100.0 + dy) * FX)
        shot.damage = 1
        objects_check_projectiles(pool, shots, None)
        return ghoul_obj.hp < 5

    # |dx| 8 < 4+8, |dy| 18 < 4+15: the ROM box hits where the old
    # +/-12 box missed (18 > 12).
    if not trial(8.0, 18.0):
        errors.append("a shot at dy=18 missed the ghoul (sum-of-halves box)")
    if not trial(11.9, 0.0):
        errors.append("a shot at dx=11.9 missed the ghoul")
    if trial(12.0, 0.0):
        errors.append("a shot at dx=12 hit the ghoul (edge must miss)")
    if trial(8.0, 19.0):
        errors.append("a shot at dy=19 hit the ghoul (edge must miss)")

    # HP 2 and the Fire column's 1 damage (row $81:DE6C byte 0): exactly two
    # hits kill the ghoul, the measured rhythm from the ROM.
    pool = ObjectPool()
    ghoul_obj = pool.slots[0]
    ghoul_obj.active = True
    ghoul_obj.type = OBJECT_ENEMY
    ghoul_obj.species = 0x67
    ghoul_obj.hp = 2
    ghoul_obj.x_fx = 100 * FX
    ghoul_obj.y_fx = 100 * FX
    for hit in range(2):
        shots = ProjectilePool()
        shot = shots.slots[0]
        shot.active = True
        shot.x_fx = 104 * FX
        shot.y_fx = 104 * FX
        shot.damage = 1
        objects_check_projectiles(pool, shots, None)
        expected = 1 - hit
        if ghoul_obj.hp != expected:
            errors.append(f"ghoul hp after hit {hit + 1} is {ghoul_obj.hp},"
                          f" want {expected}")
    if ghoul_obj.active:
        errors.append("the ghoul survived its measured two hits")
    return errors


def runtime_pass(args: argparse.Namespace, tmp: Path) -> list[str]:
    errors: list[str] = []
    env = dict(os.environ,
               DC_AREA="2",
               DC_START_X="1000",
               DC_START_Y="300",
               DC_DEMO="10",
               DC_RUN_FRAMES="140",
               DC_TRACE_CSV=str(tmp / "player.csv"),
               DC_TRACE_OBJECTS=str(tmp / "objects.csv"),
               DC_TRACE_PROJECTILES=str(tmp / "projectiles.csv"),
               DC_NO_AUDIO="1",
               DC_NO_SAVE="1",
               DC_NO_STORY="1",
               DC_NO_RENDER="1")
    for key in ("DC_STATE", "DC_TITLE", "DC_CAMPAIGN"):
        env.pop(key, None)
    proc = subprocess.run([str(args.binary), "--assets", str(args.assets)],
                          cwd=ROOT, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=180)
    if proc.returncode != 0:
        return [f"runtime: binary exited {proc.returncode}\n"
                + proc.stdout[-1200:]]

    players = {int(r["frame"]): r for r in csv.DictReader(open(tmp / "player.csv"))}
    shots = list(csv.DictReader(open(tmp / "projectiles.csv")))
    if not shots:
        return ["runtime: no projectile trace rows"]

    # Spawn offset: the first row of a shot is its spawn frame.  Compare it
    # with the player's y at that frame (the trail record measured -8).
    first = shots[0]
    frame = int(first["frame"])
    player = players.get(frame)
    if player is None:
        errors.append(f"runtime: no player row at projectile frame {frame}")
    else:
        dy = float(player["player_y"]) - float(first["y"])
        if abs(dy - 8.0) > 1.0:
            errors.append(f"runtime: fireball spawns {dy:.1f} px above the feet,"
                          " want 8")

    ghouls: dict[str, list[tuple[int, int]]] = {}
    for r in csv.DictReader(open(tmp / "objects.csv")):
        if int(r["species"]) != 0x67:
            continue
        ghouls.setdefault(r["slot"], []).append((int(r["frame"]), int(r["hp"])))
    if not ghouls:
        errors.append("runtime: no ghoul spawned")
    elif not any(any(b < a for (_fa, a), (_fb, b) in zip(v, v[1:]))
                 for v in ghouls.values()):
        errors.append("runtime: the floating ghoul took no fireball damage")
    return errors


def main() -> int:
    args = parse_args()
    if not args.binary.is_file():
        print("hit geometry: no binary (skip)")
        return 77
    if not (args.assets / "room_area2.json").is_file():
        print("hit geometry: no assets (skip)")
        return 77

    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-hit-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)

    errors = unit_pass(args.assets)
    errors += runtime_pass(args, tmp)
    if errors:
        print("hit geometry: FAIL")
        for message in errors:
            print(f"  - {message}")
        return 1
    print("hit geometry: PASS (sum-of-halves box, ghoul 8x15, spawn 18/-8)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
