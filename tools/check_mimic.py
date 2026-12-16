#!/usr/bin/env python3
"""Species $61 — the player-shaped mimic state machines and animation.

The ROM update starts at $83:9BFF (states 2/4/6 dispatch at $9C6C/$9CD5/$9D0A)
with secondary $83:9D3F ticking the animation ($80F83D) and contact probe.
State 0 probes the player with `$809CA4`/record `$81:DB5E` (64x64 at y-15);
the record variant (`$03`) selects 2/4/6:
  * 2: anim 6 until cursor $0C (15 ticks), then flag $00|=$20 / $2C=$3C with
       a 1-frame hold (or 8 frames when the $3C alert was set), anim 8 for
       $13 recovery, anim 0 -> state 0, $38=0x3C;
  * 4: anim 2 for $26, anim 4 for $17, then the same finish;
  * 6: one RNG ($BC904B & 7) draw into $DB8D picks state 2 or 4.
The $3C alert also makes state 0 choose the next attack directly.

This checker covers:
  unit      spawn/init, 64x64 probe, exact variant timings, animation cursor
            and clip ids, attack flag/timer, alert path, RNG state 6, cooldown
  runtime   area 6 with the player at the first mimic; trace shows reveal
            (2/4/6), attack sub-machines and return to state 0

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
from dcpy.object import (MIMIC_ATTACK_ALERT_HOLD, MIMIC_ATTACK_FLAG,  # noqa: E402
                         MIMIC_ATTACK_HIT_CURSOR, MIMIC_ATTACK_HOLD,
                         MIMIC_ATTACK_RECOVER, MIMIC_ATTACK4_RECOVER,
                         MIMIC_ATTACK4_WINDUP, MIMIC_COOLDOWN,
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
    if o.substate != 0 or o.phase != 2 or o.hops != 0 or o.spit_cd != 0:
        errors.append(f"spawn init sub/phase/cooldown/alert "
                      f"{o.substate}/{o.phase}/{o.hops}/{o.spit_cd}")
    if o.anim_id != 0 or o.anim_cursor != 0:
        errors.append(f"spawn animation {o.anim_id}/{o.anim_cursor}, want 0/0")
    _mimic_update(pool, o, None, far)
    if o.state != 0:
        errors.append(f"the mimic revealed at 300 px (state {o.state})")
    for _ in range(5):
        _mimic_update(pool, o, None, far)
    if o.state != 0:
        errors.append("the mimic revealed while the player was far")

    # Probe origin is y-15; the 64x64 record plus the player's 11 px half
    # height reaches y+60 (100-15+75=160): 159 hits, 160 misses.
    pool, o = spawn(0x82)
    _mimic_update(pool, o, None, SimpleNamespace(x=120.0, y=160.0))
    if o.state != 0:
        errors.append("the mimic accepted a player just outside the probe")
    _mimic_update(pool, o, None, SimpleNamespace(x=120.0, y=159.0))
    if o.state != 2:
        errors.append(f"the mimic missed a player inside the probe "
                      f"(state {o.state})")

    # Variant 2: anim 6 reaches cursor $0C, attack flag $20/$2C, 1-frame hold,
    # anim 8 recovery $13, then state 0 + 0x3C cooldown.
    pool, o = spawn(0x82)
    _mimic_update(pool, o, None, near)
    if o.state != 2 or o.substate != 0:
        errors.append(f"flags 0x82 reveal -> {o.state}/{o.substate}, want 2/0")
    _mimic_update(pool, o, None, near)
    if o.substate != 2 or o.anim_id != 6:
        errors.append(f"state2 sub0 -> sub/anim {o.substate}/{o.anim_id}, "
                      f"want 2/6")
    frames = 0
    while not o.attack_flag and frames < 60:
        _mimic_update(pool, o, None, near)
        frames += 1
    if not o.attack_flag:
        errors.append("state 2 never opened the attack flag")
    elif (o.anim_cursor, o.substate, o.burst, o.attack_timer) != \
            (MIMIC_ATTACK_HIT_CURSOR, 4, MIMIC_ATTACK_HOLD,
             MIMIC_ATTACK_FLAG):
        errors.append(f"attack trigger cursor/sub/burst/timer "
                      f"{o.anim_cursor}/{o.substate}/{o.burst}/"
                      f"{o.attack_timer}, want {MIMIC_ATTACK_HIT_CURSOR}/4/"
                      f"{MIMIC_ATTACK_HOLD}/{MIMIC_ATTACK_FLAG}")
    if frames != 15:
        errors.append(f"state 2 attack trigger at {frames} updates, want 15")
    _mimic_update(pool, o, None, near)
    if o.substate != 6 or o.anim_id != 8 or o.burst != MIMIC_ATTACK_RECOVER:
        errors.append(f"state2 sub4 -> sub/anim/burst "
                      f"{o.substate}/{o.anim_id}/{o.burst}, want 6/8/"
                      f"{MIMIC_ATTACK_RECOVER}")
    for _ in range(MIMIC_ATTACK_RECOVER - 1):
        _mimic_update(pool, o, None, near)
    if o.state != 2:
        errors.append("state 2 finished the recovery early")
    _mimic_update(pool, o, None, near)
    if o.state != 0 or o.substate != 0 or o.hops != MIMIC_COOLDOWN or \
            o.anim_id != 0:
        errors.append(f"state2 finish -> state/sub/cooldown/anim "
                      f"{o.state}/{o.substate}/{o.hops}/{o.anim_id}, want "
                      f"0/0/{MIMIC_COOLDOWN}/0")

    # Alert path ($3C set): state 2 clears the alert and uses an 8-frame hold
    # without setting the attack flag.
    pool, o = spawn(0x82)
    _mimic_update(pool, o, None, near)
    _mimic_update(pool, o, None, near)
    o.spit_cd = 1
    frames = 0
    while o.substate != 4 and frames < 60:
        _mimic_update(pool, o, None, near)
        frames += 1
    if o.substate != 4 or o.spit_cd != 0 or o.burst != MIMIC_ATTACK_ALERT_HOLD:
        errors.append(f"alert attack -> sub/alert/burst "
                      f"{o.substate}/{o.spit_cd}/{o.burst}, want 4/0/"
                      f"{MIMIC_ATTACK_ALERT_HOLD}")
    if o.attack_flag != 0 or o.attack_timer != 0:
        errors.append("alert attack should not set the attack flag/$2C")

    # Variant 4: anim 2 + $26, anim 4 + $17, finish.
    pool, o = spawn(0x84)
    _mimic_update(pool, o, None, near)
    if o.state != 4 or o.substate != 0:
        errors.append(f"flags 0x84 reveal -> {o.state}/{o.substate}, want 4/0")
    _mimic_update(pool, o, None, near)
    if o.substate != 2 or o.anim_id != 2 or o.burst != MIMIC_ATTACK4_WINDUP:
        errors.append(f"state4 sub0 -> sub/anim/burst "
                      f"{o.substate}/{o.anim_id}/{o.burst}, want 2/2/"
                      f"{MIMIC_ATTACK4_WINDUP}")
    for _ in range(MIMIC_ATTACK4_WINDUP - 1):
        _mimic_update(pool, o, None, near)
    if o.substate != 2:
        errors.append("state 4 left windup early")
    _mimic_update(pool, o, None, near)
    if o.substate != 4 or o.anim_id != 4 or \
            o.burst != MIMIC_ATTACK4_RECOVER:
        errors.append(f"state4 sub2 -> sub/anim/burst "
                      f"{o.substate}/{o.anim_id}/{o.burst}, want 4/4/"
                      f"{MIMIC_ATTACK4_RECOVER}")
    for _ in range(MIMIC_ATTACK4_RECOVER - 1):
        _mimic_update(pool, o, None, near)
    if o.state != 4:
        errors.append("state 4 finished the recovery early")
    o.spit_cd = 1
    _mimic_update(pool, o, None, near)
    if o.state != 0 or o.substate != 0 or o.hops != MIMIC_COOLDOWN or \
            o.spit_cd != 0:
        errors.append(f"state4 finish -> state/sub/cooldown/alert "
                      f"{o.state}/{o.substate}/{o.hops}/{o.spit_cd}, want "
                      f"0/0/{MIMIC_COOLDOWN}/0")

    # Cooldown blocks a retrigger for exactly $38 frames; then the probe hits.
    for _ in range(MIMIC_COOLDOWN):
        _mimic_update(pool, o, None, near)
    if o.state != 0:
        errors.append(f"retriggered during cooldown (state {o.state})")
    _mimic_update(pool, o, None, near)
    if o.state != 4:
        errors.append(f"variant 4 did not retrigger after cooldown "
                      f"(state {o.state})")

    # Variant 6: one RNG draw picks state 2 or 4; next frame enters sub 0.
    pool, o = spawn(0x86)
    _mimic_update(pool, o, None, near)
    if o.state != 6:
        errors.append(f"flags 0x86 reveal -> state {o.state}, want 6")
    _mimic_update(pool, o, None, near)
    picked = o.state
    if picked not in (2, 4):
        errors.append(f"state 6 picked state {picked}, want 2 or 4")
    _mimic_update(pool, o, None, near)
    if picked == 2 and (o.substate != 2 or o.anim_id != 6):
        errors.append(f"state6->2 sub/anim {o.substate}/{o.anim_id}")
    if picked == 4 and (o.substate != 2 or o.anim_id != 2 or
                        o.burst != MIMIC_ATTACK4_WINDUP):
        errors.append(f"state6->4 sub/anim/burst "
                      f"{o.substate}/{o.anim_id}/{o.burst}")

    # The $3C alert makes state 0 skip the probe/cooldown into the next attack.
    pool, o = spawn(0x84)
    o.spit_cd = 1
    _mimic_update(pool, o, None, far)
    if o.state != 4 or o.phase != 2:
        errors.append(f"alert variant4 -> state/phase {o.state}/{o.phase}, "
                      f"want 4/2")
    pool, o = spawn(0x86)
    o.spit_cd = 1
    _mimic_update(pool, o, None, far)
    if o.state not in (2, 4) or o.phase != 2:
        errors.append(f"alert variant6 -> state/phase {o.state}/{o.phase}, "
                      f"want 2/4 and phase 2")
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
    print("mimic: PASS (64x64 y-15 probe, variants 2/4/6, attack flags/"
          "timers, animation cursor, alert path, RNG state 6, cooldown)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
