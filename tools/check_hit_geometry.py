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
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy import hitboxes  # noqa: E402
from dcpy.consts import (CREST_BASE, CREST_TIME, CREST_ULTIMATE,  # noqa: E402
                         OBJECT_ENEMY)
from dcpy.object import (ObjectPool, _spawn_enemy,  # noqa: E402
                         objects_check_projectiles)
from dcpy.projectile import (  # noqa: E402
    PLAYER_FIREBALL_X_OFFSET, PLAYER_FIREBALL_Y_OFFSET, ProjectilePool)

FX = 256
PLAYER = SimpleNamespace(crest_form=CREST_BASE, on_ground=True,
                         active_talisman=0)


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

    # The generated bank-$81 table also carries the first ten damage columns
    # and the HP byte.  Spot-check the measured rows when the file exists:
    # ghoul/ogre/urn are Fire=1; the all-zero $79 is scripted; the Dark Demon
    # row has Tidal=4 (column 7).
    if hitboxes.has_damage(0x67):
        for sp, column, want in ((0x67, 0, 1), (0x63, 0, 1), (0x57, 0, 1),
                                 (0x79, 0, 0), (0xBC, 7, 4)):
            got = hitboxes.damage(sp, column)
            if got != want:
                errors.append(f"species ${sp:02x} column {column} is {got},"
                              f" want {want}")
        for sp, want in ((0x67, 2), (0x63, 2)):
            got = hitboxes.hp(sp)
            if got != want:
                errors.append(f"species ${sp:02x} HP is {got}, want {want}")
        if hitboxes.half(0x63) is not None:
            errors.append("the ogre's +$28 now validates as a box; update the "
                          "12x12 fallback comment")

        # The native HP byte feeds _spawn_enemy/_spawn_ogre for species
        # without an authored definition ($10 = 4, $67 = 2).
        for sp in (0x10, 0x67):
            want = hitboxes.hp(sp)
            if want is None or want >= 0x80:
                continue
            pool = ObjectPool()
            _spawn_enemy(pool, SimpleNamespace(species=sp, flags=0,
                                               x=0.0, y=0.0))
            target = next((o for o in pool.slots
                           if o.active and o.species == sp), None)
            got = target.hp if target is not None else None
            if got != want:
                errors.append(f"spawned ${sp:02x} HP is {got}, want {want}")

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
        objects_check_projectiles(pool, shots, PLAYER)
        expected = 1 - hit
        if ghoul_obj.hp != expected:
            errors.append(f"ghoul hp after hit {hit + 1} is {ghoul_obj.hp},"
                          f" want {expected}")
    if ghoul_obj.active:
        errors.append("the ghoul survived its measured two hits")

    # The native damage row is indexed by the same ten columns as the boss
    # table: ghoul row $81:DE6C is [1,1,0,1,3,2,1,2,2,1], so base/Time/
    # Ultimate deal 1/2/1 (the port used to give Ultimate 2).  A $1D row
    # starts with Fire=0: the projectile is consumed but nothing happens.
    if hitboxes.has_damage(0x67):
        def row_damage(form: int) -> int:
            pool = ObjectPool()
            target = pool.slots[0]
            target.active = True
            target.type = OBJECT_ENEMY
            target.species = 0x67
            target.hp = 5
            target.x_fx = 100 * FX
            target.y_fx = 100 * FX
            shots = ProjectilePool()
            shot = shots.slots[0]
            shot.active = True
            shot.x_fx = 104 * FX
            shot.y_fx = 104 * FX
            shot.damage = 1
            player = SimpleNamespace(crest_form=form, on_ground=True,
                                     active_talisman=0)
            objects_check_projectiles(pool, shots, player)
            return 5 - target.hp

        for form, want in ((CREST_BASE, 1), (CREST_TIME, 2),
                           (CREST_ULTIMATE, 1)):
            got = row_damage(form)
            if got != want:
                errors.append(f"ghoul row damage for form {form} is {got},"
                              f" want {want}")

        pool = ObjectPool()
        immune = pool.slots[0]
        immune.active = True
        immune.type = OBJECT_ENEMY
        immune.species = 0x1D
        immune.state = 1
        immune.hp = 4
        immune.x_fx = 100 * FX
        immune.y_fx = 100 * FX
        shots = ProjectilePool()
        shot = shots.slots[0]
        shot.active = True
        shot.x_fx = 104 * FX
        shot.y_fx = 104 * FX
        objects_check_projectiles(pool, shots, PLAYER)
        if immune.hp != 4 or immune.hit_flash != 0 or not immune.active:
            errors.append("a Fire=0 row damaged/flashed the target; got "
                          f"hp={immune.hp} flash={immune.hit_flash} "
                          f"active={immune.active}")
        if shots.slots[0].active:
            errors.append("a Fire=0 hit did not consume the projectile")

    # Ogre $63: the init +$28 does not validate as a box, so the port keeps
    # the 12x12 fallback; the extracted row is Fire=1 and HP=2.  A same-level
    # shot must still kill it in two hits (the pending check_ogre kill item).
    pool = ObjectPool()
    ogre = pool.slots[0]
    ogre.active = True
    ogre.type = OBJECT_ENEMY
    ogre.species = 0x63
    ogre.hp = 2
    ogre.x_fx = 100 * FX
    ogre.y_fx = 100 * FX
    for hit in range(2):
        shots = ProjectilePool()
        shot = shots.slots[0]
        shot.active = True
        shot.x_fx = 108 * FX
        shot.y_fx = 108 * FX
        shot.damage = 1
        objects_check_projectiles(pool, shots, PLAYER)
        expected = 1 - hit
        if ogre.hp != expected:
            errors.append(f"ogre hp after hit {hit + 1} is {ogre.hp},"
                          f" want {expected}")
    if ogre.active:
        errors.append("the ogre survived its measured two hits")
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
    print("hit geometry: PASS (sum-of-halves box, ghoul 8x15, spawn 18/-8, "
          "ogre 2-hit kill, ROM damage rows/HP)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
