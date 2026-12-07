#!/usr/bin/env python3
"""Area 7 — the $1D ghost / $73 bat visibility switch.

The `dark_place` take (frames + `saves/dark_place.sav`) shows the measured
side switch:

  * the initial $05 brazier flames keep the room lit; the white `$1D` ghost
    is in the pool and the `$73` bats are hidden;
  * when the flames expire the fixed colour ramps to $1EF (dark); the ghosts
    leave and the bats drop from their ceiling perches;
  * the next fire creates new $05 flames, the room brightens, the bats hide
    and the ghost returns.

The full ROM movement/attack machines are not transcribed yet; this checker
guards the measured visibility side, the respawn at the room records and the
contact damage.  See docs/DARK_ROOM.md.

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
from dcpy.object import (BAT_SPECIES, GHOST_SPECIES, LIGHT_SPECIES,  # noqa: E402
                         ObjectPool, _spawn_light, objects_init,
                         objects_update)

AREA = 7
FRAMES = 600


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--binary", type=Path, default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path, default=ROOT / "assets" / "generated")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def _level():
    return SimpleNamespace(
        area_id=AREA,
        objects=[SimpleNamespace(species=LIGHT_SPECIES, flags=0,
                                 type=LEVEL_OBJECT_UNKNOWN, x=120.0, y=136.0),
                 SimpleNamespace(species=LIGHT_SPECIES, flags=0,
                                 type=LEVEL_OBJECT_UNKNOWN, x=184.0, y=136.0),
                 SimpleNamespace(species=GHOST_SPECIES, flags=0,
                                 type=LEVEL_OBJECT_UNKNOWN, x=254.0, y=349.0),
                 SimpleNamespace(species=BAT_SPECIES, flags=0x80,
                                 type=LEVEL_OBJECT_UNKNOWN, x=255.0, y=280.0)],
        spawners=[], play_min_x=0.0, play_max_x=1024.0, play_min_y=0.0,
        play_max_y=512.0, world_w=1024.0, world_h=512.0, spawns=[],
        collision=SimpleNamespace(cell=16, width=1, height=1,
                                  attrs=bytearray(1)),
        bg=[], bg_count=0, sprites=[], transitions=[])


def _active(pool, species):
    return [o for o in pool.slots if o.active and o.species == species]


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = _level()
    pool = ObjectPool()
    objects_init(pool, level)
    player = SimpleNamespace(x=200.0, y=300.0,
                             x_fx=int(200.0 * 256),
                             y_fx=int(300.0 * 256),
                             hp=10, max_hp=10,
                             invuln_timer=0, crest_form=0, active_talisman=0,
                             hurt_event=False, knockback_timer=0,
                             knockback_dir=0)
    # Two lights are lit: the ghost side.
    objects_update(pool, level, player)
    if not _active(pool, GHOST_SPECIES):
        errors.append("ghost did not appear with the braziers lit")
    if _active(pool, BAT_SPECIES):
        errors.append("bat stayed visible with the braziers lit")

    # Expire the flames: dark side, bats return, ghost hides.
    for o in pool.slots:
        if o.species == LIGHT_SPECIES:
            o.active = False
    objects_update(pool, level, player)
    if _active(pool, GHOST_SPECIES):
        errors.append("ghost stayed visible in the dark")
    if not _active(pool, BAT_SPECIES):
        errors.append("bat did not return in the dark")

    # Relight: the ghost returns and the bat hides again.
    _spawn_light(pool, level.objects[0])
    objects_update(pool, level, player)
    if not _active(pool, GHOST_SPECIES):
        errors.append("ghost did not return after relighting")
    if _active(pool, BAT_SPECIES):
        errors.append("bat stayed visible after relighting")

    # Contact damage from the ghost once it reaches the player.
    ghost = _active(pool, GHOST_SPECIES)[0]
    ghost.x_fx = int(player.x * 256)
    ghost.y_fx = int((player.y - 10.0) * 256)
    hp0 = player.hp
    objects_update(pool, level, player)
    if player.hp >= hp0:
        errors.append("ghost contact did not damage the player")
    return errors


def runtime_pass(args: argparse.Namespace, tmp: Path) -> list[str]:
    trace = tmp / "objects.csv"
    env = dict(os.environ,
               DC_AREA=str(AREA),
               DC_RUN_FRAMES=str(FRAMES),
               DC_TRACE_OBJECTS=str(trace),
               DC_NO_AUDIO="1", DC_NO_SAVE="1", DC_NO_STORY="1",
               DC_NO_RENDER="1")
    for key in ("DC_DEMO", "DC_STATE", "DC_TITLE", "DC_CAMPAIGN",
                "DC_START_X", "DC_START_Y", "DC_DARK_ROOM"):
        env.pop(key, None)
    proc = subprocess.run([str(args.binary), "--assets", str(args.assets)],
                          cwd=ROOT, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=180)
    if proc.returncode != 0:
        return [f"binary exited {proc.returncode}\n" + proc.stdout[-1200:]]
    if not trace.is_file():
        return ["no DC_TRACE_OBJECTS output"]
    rows = list(csv.DictReader(open(trace)))
    ghost_frames = [int(r["frame"]) for r in rows
                    if int(r["species"]) == GHOST_SPECIES]
    bat_frames = [int(r["frame"]) for r in rows
                  if int(r["species"]) == BAT_SPECIES]
    if not ghost_frames:
        return ["the area-7 ghost never entered the trace"]
    if not bat_frames:
        return ["the area-7 bat never entered the trace after the lights died"]
    if min(ghost_frames) > 120:
        return [f"the ghost only appeared at frame {min(ghost_frames)}"]
    if max(ghost_frames) > 400:
        return [f"the ghost was still active in the dark (frame "
                f"{max(ghost_frames)})"]
    if min(bat_frames) < 200:
        return [f"the bat appeared while the braziers were lit (frame "
                f"{min(bat_frames)})"]
    return []


def main() -> int:
    args = parse_args()
    if not args.binary.is_file():
        print("dark enemies: no binary (skip)")
        return 77
    if not (args.assets / f"room_area{AREA}.json").is_file():
        print("dark enemies: no assets (skip)")
        return 77
    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-dark-enemies-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)
    errors = unit_pass() + runtime_pass(args, tmp)
    if errors:
        print("dark enemies: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("dark enemies: PASS (light hides bats / shows ghost; dark reverses; "
          "respawn and contact damage)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
