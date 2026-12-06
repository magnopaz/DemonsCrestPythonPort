#!/usr/bin/env python3
"""Species $61 — the player-shaped mimic's reveal/cooldown slice.

The ROM update starts at $83:9BFF.  State 0 sets `+$28 = $DB62`, and if a
`$3C` flag is set it runs the attack variants; otherwise it counts `$38`,
probes the player with `$809CA4`/record `$81:DB5E` (64x64), and on a hit sets
the state to the room record's flags (`$05 = $03`, values 2/4/6).  The state
handlers at $9C6C/$9CD5/$9D0A run per-variant animation sub-machines; those
are not ported yet.

This checker covers:
  unit      spawn, idle, the 64x64 trigger, flags -> 2/4/6, the variant timer
            and the 0x3C cooldown
  runtime   area 6 with the player at the first mimic; the trace must show a
            real OBJECT_ENEMY of species 97 revealing (state 2/4/6) and later
            returning to state 0 (cooldown)

Exit 77 when the binary or assets are missing.

Usage: python3 tools/check_mimic.py [--binary tools/demonscrest-py]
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

from dcpy.consts import OBJECT_ENEMY  # noqa: E402
from dcpy.object import (MIMIC_ATTACK_BY_STATE, MIMIC_COOLDOWN,  # noqa: E402
                         MIMIC_SPECIES, ObjectPool, _mimic_update,
                         _spawn_enemy)

AREA = 6
START_X = 173
START_Y = 738
FRAMES = 220


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path, default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path, default=ROOT / "assets" / "generated")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def unit_pass() -> list[str]:
    errors: list[str] = []
    far = SimpleNamespace(x=400.0, y=100.0)
    near = SimpleNamespace(x=120.0, y=100.0)

    def spawn(flags: int):
        pool = ObjectPool()
        _spawn_enemy(pool, SimpleNamespace(species=MIMIC_SPECIES, flags=flags,
                                           x=100.0, y=100.0))
        o = next((s for s in pool.slots
                  if s.active and s.species == MIMIC_SPECIES), None)
        return pool, o

    pool, o = spawn(0x82)
    if o is None:
        return ["the mimic was not spawned as an enemy"]
    if o.type != OBJECT_ENEMY or o.state != 0:
        errors.append(f"spawned type/state {o.type}/{o.state}, want "
                      f"{OBJECT_ENEMY}/0")
    _mimic_update(pool, o, None, far)
    if o.state != 0:
        errors.append(f"the mimic revealed at 300 px (state {o.state})")
    for _ in range(5):
        _mimic_update(pool, o, None, far)
    if o.state != 0:
        errors.append("the mimic revealed while the player was far")

    for flags, want in ((0x82, 2), (0x84, 4), (0x86, 6)):
        pool, o = spawn(flags)
        _mimic_update(pool, o, None, near)
        if o.state != want:
            errors.append(f"flags {flags:#x}: state {o.state}, want {want}")
        if o.phase != MIMIC_ATTACK_BY_STATE[want]:
            errors.append(f"flags {flags:#x}: phase {o.phase}, want "
                          f"{MIMIC_ATTACK_BY_STATE[want]}")
        for _ in range(MIMIC_ATTACK_BY_STATE[want]):
            _mimic_update(pool, o, None, near)
        if o.state != 0 or o.phase != MIMIC_COOLDOWN:
            errors.append(f"flags {flags:#x}: after the attack state/phase "
                          f"{o.state}/{o.phase}, want 0/{MIMIC_COOLDOWN}")
        # The cooldown is a timer: the player must not re-trigger it early.
        for _ in range(MIMIC_COOLDOWN):
            _mimic_update(pool, o, None, near)
        if o.state != 0:
            errors.append(f"flags {flags:#x}: re-triggered during cooldown")
        _mimic_update(pool, o, None, near)
        if o.state != want:
            errors.append(f"flags {flags:#x}: did not re-trigger after the "
                          f"cooldown (state {o.state})")
    return errors


def runtime_pass(args: argparse.Namespace, tmp: Path) -> list[str]:
    env = dict(os.environ,
               DC_AREA=str(AREA),
               DC_START_X=str(START_X),
               DC_START_Y=str(START_Y),
               DC_RUN_FRAMES=str(FRAMES),
               DC_TRACE_OBJECTS=str(tmp / "objects.csv"),
               DC_TRACE_CSV=str(tmp / "player.csv"),
               DC_NO_AUDIO="1",
               DC_NO_SAVE="1",
               DC_NO_STORY="1",
               DC_NO_RENDER="1")
    for key in ("DC_DEMO", "DC_STATE", "DC_TITLE", "DC_CAMPAIGN"):
        env.pop(key, None)
    proc = subprocess.run([str(args.binary), "--assets", str(args.assets)],
                          cwd=ROOT, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=180)
    if proc.returncode != 0:
        return [f"binary exited {proc.returncode}\n" + proc.stdout[-1200:]]
    rows = [r for r in csv.DictReader(open(tmp / "objects.csv"))
            if int(r["species"]) == MIMIC_SPECIES]
    if not rows:
        return ["no species $61 object in the area-6 trace (spawn branch)"]
    if not any(r["type"] == str(int(OBJECT_ENEMY)) for r in rows):
        return ["species $61 did not enter the pool as OBJECT_ENEMY"]
    states = [int(r["state"]) for r in rows]
    if not any(s in (2, 4, 6) for s in states):
        return [f"the mimic never revealed (states {sorted(set(states))})"]
    # Return to 0 after a reveal: idle state appears after a nonzero state.
    returned = False
    prev = 0
    for s in states:
        if s in (2, 4, 6):
            prev = s
        elif prev and s == 0:
            returned = True
            break
    if not returned:
        return ["the mimic never returned to state 0 after a reveal"]
    return []


def main() -> int:
    args = parse_args()
    if not args.binary.is_file():
        print("mimic: no binary (skip)")
        return 77
    if not (args.assets / f"room_area{AREA}.json").is_file():
        print("mimic: no assets (skip)")
        return 77
    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-mimic-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)
    errors = unit_pass() + runtime_pass(args, tmp)
    if errors:
        print("mimic: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("mimic: PASS (64x64 reveal, flags 2/4/6, 0x3C cooldown; "
          "attack sub-machines pending)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
