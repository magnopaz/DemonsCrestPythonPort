#!/usr/bin/env python3
"""Area 7 — the darkened catacombs' flame/darkness cycle.

Measured from the complete stage-II take (`docs/DARK_ROOM.md`):

  * species $05 is the brazier flame.  Its init raises $1D53 and its expiry
    lowers it; the live trace shows two flames at (120,136)/(184,136), flags
    $52, 0xA4-frame lifetime;
  * while $1D53 > 0 the ROM's color-math fixed colour is 0 (bright); with no
    flame it ramps linearly to $1EF (0x21 every 20 frames);
  * the fireball handler ($82:E4A3) spawns a $05 flame at the projectile when
    its current terrain attribute ($0016) is $1C (plain, near the braziers) or
    $1D (ember parent, dropping four embers every 8 frames at $CAE7 offsets).

This checker covers the port slice:
  unit      two lights spawn, expire, a projectile over a $1C/$1D terrain
            tile spawns the right flame, darkness ramps at 1/300 per frame
  runtime   area 7 for 600 frames: lights 2 -> 0 and darkness > 0.5

Exit 77 when the binary or assets are missing.

Usage: python3 tools/check_dark_room.py [--binary tools/demonscrest-py]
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

from dcpy import game as G  # noqa: E402
from dcpy.consts import LEVEL_OBJECT_UNKNOWN  # noqa: E402
from dcpy.object import (LIGHT_LIFETIME, LIGHT_SPECIES, ObjectPool,  # noqa: E402
                         _count_lights, _spawn_light,
                         objects_fire_shot_lights, objects_init,
                         objects_update)

AREA = 7
FRAMES = 700


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path, default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path, default=ROOT / "assets" / "generated")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def _level():
    width, height = 64, 16
    attrs = bytearray(width * height)
    # Area-7 special terrain tiles: $1C at the two brazier cells and $1D at
    # the ceiling emitter cells in room_area7.json.
    for tx, ty, attr in ((7, 8, 0x1C), (11, 8, 0x1C),
                         (25, 6, 0x1D), (42, 7, 0x1D)):
        attrs[ty * width + tx] = attr
    return SimpleNamespace(
        area_id=AREA,
        objects=[SimpleNamespace(species=LIGHT_SPECIES, flags=0,
                                 type=LEVEL_OBJECT_UNKNOWN,
                                 x=120.0, y=136.0),
                 SimpleNamespace(species=LIGHT_SPECIES, flags=0,
                                 type=LEVEL_OBJECT_UNKNOWN,
                                 x=184.0, y=136.0)],
        spawners=[], play_min_x=0.0, play_max_x=2048.0,
        world_w=2048.0, world_h=512.0, spawns=[],
        collision=SimpleNamespace(cell=16, width=width, height=height,
                                  attrs=attrs),
        bg=[], bg_count=0, sprites=[], transitions=[])


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = _level()
    pool = ObjectPool()
    objects_init(pool, level)
    if _count_lights(pool) != 2:
        errors.append(f"spawned {_count_lights(pool)} flames, want 2")
    objects_update(pool, level, SimpleNamespace(x=0.0, y=0.0))
    if pool.light_count != 2:
        errors.append(f"light_count {pool.light_count}, want 2")

    # Expiry: the measured $38 lifetime is 0xA4 (164 frames).
    for _ in range(LIGHT_LIFETIME):
        objects_update(pool, level, SimpleNamespace(x=0.0, y=0.0))
    if _count_lights(pool) != 0:
        errors.append("the flames did not expire")

    dummy_player = SimpleNamespace(x=0.0, y=0.0)
    # Terrain $1C (brazier cell): the projectile spawns a plain $03=0 flame at
    # its own position and is not consumed; no embers follow.
    proj = SimpleNamespace(active=True, x_fx=int(120 * 256),
                           y_fx=int(136 * 256))
    shots = SimpleNamespace(slots=[proj])
    if objects_fire_shot_lights(pool, level, shots) != 1:
        errors.append("tile $1C did not spawn a flame")
    if _count_lights(pool) != 1:
        errors.append(f"tile $1C spawned {_count_lights(pool)} flames, want 1")
    if not proj.active:
        errors.append("a tile-triggered fireball was consumed")
    for _ in range(32):
        objects_update(pool, level, dummy_player)
    if _count_lights(pool) != 1:
        errors.append("tile $1C plain flame dropped embers")
    if objects_fire_shot_lights(pool, level, shots) != 0:
        errors.append("a light was stacked on the same tile")

    # Empty terrain spawns nothing.
    proj.x_fx, proj.y_fx = int(200 * 256), int(136 * 256)
    if objects_fire_shot_lights(pool, level, shots) != 0:
        errors.append("empty terrain spawned a flame")

    # Terrain $1D (ceiling emitter): parent + four $CAE7 embers on updates
    # 8/16/24/32.
    proj.x_fx, proj.y_fx = int(408 * 256), int(100 * 256)
    if objects_fire_shot_lights(pool, level, shots) != 1:
        errors.append("tile $1D did not spawn an ember parent")
    if _count_lights(pool) != 2:
        errors.append(f"after $1D parent {_count_lights(pool)} flames, want 2")
    for tick, want in ((8, 3), (16, 4), (24, 5), (32, 6)):
        for _ in range(8):
            objects_update(pool, level, dummy_player)
        if _count_lights(pool) != want:
            errors.append(f"after fire update {tick}: {_count_lights(pool)} "
                          f"flames, want {want}")
    ember_pts = {(408.0 + dx, 100.0 + dy) for dx, dy in
                 ((-25.0, -6.0), (25.0, -6.0), (-9.0, 7.0), (9.0, 7.0))}
    present = {(o.x_fx / 256.0, o.y_fx / 256.0)
               for o in pool.slots
               if o.active and o.species == LIGHT_SPECIES}
    missing = ember_pts - present
    if missing:
        errors.append(f"fire light missing embers at {sorted(missing)}")

    # Darkness ramp: 300 frames from 0 to 1 with no flame, and back with one.
    for o in pool.slots:
        if o.species == LIGHT_SPECIES:
            o.active = False
    fake = SimpleNamespace(frame=0, state=0, objects=pool, level=level,
                           darkness=0.0, dark_room=True)
    for _ in range(300):
        G.game_update_darkness(fake)
    if abs(fake.darkness - 1.0) > 1e-6:
        errors.append(f"darkness {fake.darkness:.4f} after 300 dark frames, "
                      f"want 1.0")
    _spawn_light(pool, level.objects[0])
    for _ in range(300):
        G.game_update_darkness(fake)
    if fake.darkness != 0.0:
        errors.append(f"darkness {fake.darkness:.4f} after 300 lit frames, "
                      f"want 0.0")
    return errors


def runtime_pass(args: argparse.Namespace, tmp: Path) -> list[str]:
    trace = tmp / "dark.csv"
    env = dict(os.environ,
               DC_AREA=str(AREA),
               DC_RUN_FRAMES=str(FRAMES),
               DC_TRACE_DARK=str(trace),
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
        return ["no DC_TRACE_DARK output"]
    rows = list(csv.DictReader(open(trace)))
    if not rows:
        return ["empty darkness trace"]
    lights = [int(r["lights"]) for r in rows]
    dark = [float(r["darkness"]) for r in rows]
    if max(lights) < 2:
        return [f"lights never reached 2 (max {max(lights)})"]
    if min(lights) != 0:
        return [f"lights never expired (min {min(lights)})"]
    if max(dark) < 0.5:
        return [f"darkness only reached {max(dark):.3f}"]
    if not any(d >= 0.5 and lights_after == 0
               for d, lights_after in zip(dark, lights)):
        return ["darkness rose while a flame was still lit"]
    return []


def main() -> int:
    args = parse_args()
    if not args.binary.is_file():
        print("dark room: no binary (skip)")
        return 77
    if not (args.assets / f"room_area{AREA}.json").is_file():
        print("dark room: no assets (skip)")
        return 77
    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-dark-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)
    errors = unit_pass() + runtime_pass(args, tmp)
    if errors:
        print("dark room: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("dark room: PASS (two $05 flames, lifetime, tile-triggered "
          "fireballs, 300-frame "
          "darkness ramp)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
