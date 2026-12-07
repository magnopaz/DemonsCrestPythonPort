#!/usr/bin/env python3
"""Water crest — submerged physics and the no-water-damage rule.

Measured from `captures/level2/rec_20261206_205800`:

  * `$1045` is 1 from g7040 to g8480 (area 5, the reservoir);
  * HP `$1062` stays 19/20 across the whole submerged stretch; the only
    change is an enemy hit in g6670 and a pickup in g7320;
  * the Water form swims vertically and uses the ROM's `$02CE` jump /
    `$002A` gravity / `$0300` terminal constants.

This checker exercises the port's player state machine directly on a
water-only grid with a floor, so it stays fast and deterministic:
  * Water form: 300 idle frames leave HP untouched and the player underwater;
  * Water form: up input lifts the player at `0x180` fixed;
  * base form: the same up input does not swim.

Exit 77 when the Python port cannot import.

Usage: python3 tools/check_water_crest.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy import consts as C  # noqa: E402
from dcpy.player import (PLAYER_GRAVITY_WATER_FX, PLAYER_JUMP_WATER_FX,  # noqa: E402
                         PLAYER_TERMINAL_FALL_WATER_FX, Player, player_update)

FLOOR_Y = 400
GRID = 40
CELL = 16


def _level():
    attrs = bytearray([0x60] * (GRID * GRID))
    for cy in range(FLOOR_Y // CELL, GRID):
        for cx in range(GRID):
            attrs[cy * GRID + cx] = 0x01
    return SimpleNamespace(
        collision=SimpleNamespace(cell=CELL, width=GRID, height=GRID,
                                  attrs=attrs),
        play_min_x=8.0, play_max_x=float(GRID * CELL - 8),
        play_min_y=8.0, play_max_y=float(FLOOR_Y + 40),
        world_w=float(GRID * CELL), world_h=float(GRID * CELL),
        spawn_x=64.0, spawn_y=200.0,
        bg_count=0, bg=[], objects=[], spawners=[], sprites=[],
        transitions=[], spawns=[])


def _input(**kw):
    base = dict(left=False, right=False, up=False, down=False,
                jump_pressed=False, jump_held=False, shot_pressed=False,
                special_pressed=False, form_next_pressed=False,
                subscreen_pressed=False, pause_pressed=False,
                start_pressed=False)
    base.update(kw)
    return SimpleNamespace(**base)


def _player(form, x=64.0, y=200.0):
    p = Player()
    p.x = x
    p.y = y
    p.x_fx = int(x * 256)
    p.y_fx = int(y * 256)
    p.hp = 10
    p.max_hp = 10
    p.crest_form = form
    p.on_ground = False
    return p


def unit_pass() -> list[str]:
    errors: list[str] = []
    level = _level()
    inp = _input()

    p = _player(C.CREST_WATER)
    hp0 = p.hp
    for _ in range(300):
        player_update(p, level, inp)
    if not p.underwater:
        errors.append("the water-only grid did not set player.underwater")
    if p.hp != hp0:
        errors.append(f"water changed HP {hp0} -> {p.hp}")

    # Up input in Water form: the ROM sets vy = -0x180 and leaves the floor.
    p = _player(C.CREST_WATER)
    y0 = p.y
    up = _input(up=True)
    for _ in range(30):
        player_update(p, level, up)
    if p.y >= y0 - 4.0:
        errors.append(f"Water form did not swim up (y {y0:.1f} -> {p.y:.1f})")
    if p.vy_fx != -0x0180 + PLAYER_GRAVITY_WATER_FX:
        errors.append(f"Water vertical velocity {p.vy_fx}, want "
                      f"{-0x0180 + PLAYER_GRAVITY_WATER_FX}")

    # Base form with the same input: no free swimming.
    p = _player(C.CREST_BASE)
    y0 = p.y
    for _ in range(30):
        player_update(p, level, up)
    if p.y < y0 - 4.0:
        errors.append(f"base form swam without the Water crest "
                      f"(y {y0:.1f} -> {p.y:.1f})")

    # The recovered water constants are still the ones the state machine uses.
    if (PLAYER_JUMP_WATER_FX, PLAYER_GRAVITY_WATER_FX,
            PLAYER_TERMINAL_FALL_WATER_FX) != (0x02CE, 0x002A, 0x0300):
        errors.append("the recovered underwater constants changed")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.parse_args()
    errors = unit_pass()
    if errors:
        print("water crest: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("water crest: PASS (submerged HP stable, Water vertical swim, "
          "base form does not swim)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
