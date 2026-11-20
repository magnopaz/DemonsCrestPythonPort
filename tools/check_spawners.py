#!/usr/bin/env python3
"""Assert authored room spawners drip on cadence (EDITOR feature 5).

docs/EDITOR_NEXT_FEATURES.md #5: a room's optional ``spawners`` key is
authored-only (the extractor never writes it).  The first entry spawns
at room init, the rest every ``cadence`` frames through the same enemy
path as room records -- so HP/AI/damage come from the authored enemy
definition, and nothing here claims ROM fidelity.

Usage: python3 tools/check_spawners.py
Exit codes: 0 = pass, 1 = failure.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dcpy.level import Level, LevelSpawner  # noqa: E402
from dcpy.object import (  # noqa: E402
    ObjectPool, objects_init, objects_update)


class Player:
    """Minimal player stub for objects_update (platforms read vy_fx)."""

    def __init__(self, x=128.0, y=160.0):
        self.x = x
        self.y = y
        self.x_fx = int(x * 256.0)
        self.y_fx = int(y * 256.0)
        self.vy_fx = 0
        self.crest_form = 0
        self.on_ground = True
        self.active_talisman = 0
        self.invuln_timer = 0
        self.hp = 7
        self.max_hp = 7
        self.gold = 0


def make_level(count: int, cadence: int) -> Level:
    sp = LevelSpawner()
    sp.species = 0x121          # free id, no native handler
    sp.x = 100.0
    sp.y = 160.0
    sp.count = count
    sp.cadence = cadence
    level = Level()
    level.spawners = [sp]
    return level


def live_count(pool: ObjectPool) -> int:
    return sum(1 for o in pool.slots if o.active)


def main() -> int:
    errors: list[str] = []

    def check(label, got, want):
        if got != want:
            errors.append(f"{label}: got {got}, want {want}")
        else:
            print(f"  ok {label} -> {got}")

    # count 3, cadence 5: one at init, one at frame 5, one at frame 10
    player = Player(200.0, 160.0)   # away from the spawn point
    level = make_level(3, 5)
    pool = ObjectPool()
    objects_init(pool, level)
    check("first drop at room init", live_count(pool), 1)
    first = next(o for o in pool.slots if o.active)
    check("spawn lands at the authored x (before any update)",
          round(first.x_fx / 256.0), 100)
    for _ in range(4):
        objects_update(pool, level, player)
    check("still one before the cadence", live_count(pool), 1)
    objects_update(pool, level, player)
    check("second drop on the cadence frame", live_count(pool), 2)
    for _ in range(5):
        objects_update(pool, level, player)
    check("third drop one cadence later", live_count(pool), 3)
    check("queue drained", len(pool.spawner_queue), 0)
    for _ in range(10):
        objects_update(pool, level, player)
    check("nothing more after the count", live_count(pool), 3)

    # the spawned object went through the enemy path: it is a real
    # OBJECT_ENEMY at the authored position
    o = next(o for o in pool.slots if o.active)
    check("species", o.species, 0x121)
    check("type is OBJECT_ENEMY", o.type != 0, True)
    # no late-position assert: the data-driven AI walks the enemy

    # a room without the key stays untouched (generated rooms)
    plain = Level()
    plain.spawners = []
    pool2 = ObjectPool()
    objects_init(pool2, plain)
    check("no spawners -> no spawns", live_count(pool2), 0)
    objects_update(pool2, plain, player)
    check("update without spawners is quiet", live_count(pool2), 0)

    print(f"spawners: {len(errors)} error(s)" + ("" if not errors else ""))
    for err in errors:
        print(f"  FAIL {err}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
