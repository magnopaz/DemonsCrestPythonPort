#!/usr/bin/env python3
"""Species $7D — the catacomb zombie (docs/ZOMBIE_7D.md).

16 records in three areas: areas 6 and 7 (4 records each, flags $80, HP 2) and
area 41 (8 records, flags $FF, HP 6).  Update $83:E43A dispatches on $05 via
$E42E into six handlers:

  0 $E4B4  walk.  Animation 0 (cursor -> duration 15/14/17/11/12, cursors
           0/2/4/6/8); each cursor change moves $EA47[cursor] px (0/3/2/1/2)
            toward $09 bit 0 and bobs y by 0.5 px.  At cursor 8, $0E=1:
           $38 += 1; at 4 the $E676 roll; else the $EA37[$38] RNG gate
           (0x30/0x40/0x80) -> $809E63 faces the player -> same side runs
           $E650 (direction code, $E676 or a turn roll), other side $E531.
  2 $E584  alert (animation 2); at cursor 4, $0E=1: $39=$0A runs the attack
           gate $E5A3, else enters state $39 (6).
  4 $E5DA  attack, 13-frame $3D countdown; $7E child spawn is NOT modelled
           (see docs); exits to 10 when animation 4 leaves cursor 0.
  6 $E56C  $3D = 0x3B countdown; at 0 -> 8 (when $3F) or attack gate.
  8 $E53B  turn (animation 8); cursor 6, $0E=1 -> $0A^=$40, $09^=3, state 0.
 10 $E629  idle (animation 10); $0E=1, cursor!=0 -> state 0.

This checker covers:
  unit      spawn identity/HP/facing/area-41 HP; walk cycle displacements and
            bob (two full 69-frame cycles); wall block -> turn; alert state 2
            -> 6 -> 8 -> 0 flip; attack gate band + probe -> state 4 countdown
            -> 10 -> 0; gate reject -> 10; generation 10 -> 0
  runtime   area 6: 4 records placed at boot as OBJECT_ENEMY; each walks
            >= 30 px; state cycle 2 -> 6 -> 0 seen; at least one attack (4)

Usage: python3 tools/check_zombie.py [--binary tools/demonscrest-py]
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
from dcpy.object import (ZOMBIE_ANIM, ZOMBIE_ATTACK_FRAMES,  # noqa: E402
                         ZOMBIE_SPECIES, ObjectPool, _spawn_zombie,
                         _zombie_alert, _zombie_anim_reset, _zombie_update)

AREA = 6
FRAMES = 620


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path,
                    default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path,
                    default=ROOT / "assets" / "generated")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def fake_level(area_id: int = AREA, solid_cells: tuple = ()) -> SimpleNamespace:
    w, h = 64, 64
    attrs = [0] * (w * h)
    for cx, cy in solid_cells:
        attrs[cy * w + cx] = 1
    return SimpleNamespace(
        collision=SimpleNamespace(cell=16, width=w, height=h, attrs=attrs),
        area_id=area_id)


def spawn(flags: int = 0x80, x: float = 186.0, y: float = 195.0,
          level=None):
    pool = ObjectPool()
    _spawn_zombie(pool,
                  SimpleNamespace(species=ZOMBIE_SPECIES, flags=flags,
                                  x=x, y=y),
                  level or fake_level())
    o = next((s for s in pool.slots
              if s.active and s.species == ZOMBIE_SPECIES), None)
    return pool, o


def step(pool, o, level, player, n: int = 1) -> None:
    for _ in range(n):
        _zombie_update(pool, o, level, player)


def unit_pass() -> list[str]:
    errors: list[str] = []
    far = SimpleNamespace(x=1000.0, y=1000.0)
    level = fake_level()

    # ---- spawn identity ---------------------------------------------------
    pool, o = spawn()
    if o is None:
        return ["the zombie was not spawned as an enemy"]
    if (o.type != OBJECT_ENEMY or o.hp != 2 or o.state != 0 or
            o.move_dir != 2 or o.anim_id != 0 or o.anim_cursor != 0 or
            o.anim_subtimer != ZOMBIE_ANIM[0][0][1]):
        errors.append(
            f"spawn type/hp/state/dir/anim {o.type}/{o.hp}/{o.state}/"
            f"{o.move_dir}/{o.anim_id}/{o.anim_cursor}/{o.anim_subtimer}, "
            f"want {int(OBJECT_ENEMY)}/2/0/2/0/0/15")
    if o.body_flags != 0x20:
        errors.append(f"spawn $0A = {o.body_flags:#04x}, want 0x20")
    if o.facing != -1:
        errors.append(f"spawn facing {o.facing}, want -1 (records flag $80 "
                      f"-> $09 = 2)")
    pool, o2 = spawn(flags=0x81)
    if o2.move_dir != 1 or o2.facing != 1 or o2.body_flags != 0x60:
        errors.append(f"flags $81 -> $09/facing/$0A {o2.move_dir}/"
                      f"{o2.facing}/{o2.body_flags:#04x}, want 1/1/0x60")
    pool, o41 = spawn(level=fake_level(area_id=41))
    if o41.hp != 6:
        errors.append(f"area 41 zombie hp {o41.hp}, want 6")

    # ---- walk cycle: exact cursor timing, displacements and bob ----------
    pool, o = spawn()
    step(pool, o, level, far)                    # frame 1: 15 -> 14
    if o.anim_subtimer != 14:
        errors.append(f"first tick subtimer {o.anim_subtimer}, want 14")
    step(pool, o, level, far, 14)                # frames 2..15 -> cursor 2
    if (o.anim_cursor != 2 or o.anim_subtimer != 14 or
            abs(o.x_fx / 256.0 - 183.0) > 1e-6 or
            abs(o.y_fx / 256.0 - 195.5) > 1e-6):
        errors.append(f"frame 15 cursor/cursorx/x/y {o.anim_cursor}/"
                      f"{o.anim_subtimer}/{o.x_fx / 256.0:.2f}/"
                      f"{o.y_fx / 256.0:.2f}, want 2/14/183.00/195.50")
    if o.anim_phase != 2:
        errors.append(f"$40 latch {o.anim_phase}, want 2")
    step(pool, o, level, far, 14)                # frame 29 -> cursor 4
    if (o.anim_cursor != 4 or abs(o.x_fx / 256.0 - 181.0) > 1e-6 or
            abs(o.y_fx / 256.0 - 195.0) > 1e-6):
        errors.append(f"frame 29 cursor/x/y {o.anim_cursor}/"
                      f"{o.x_fx / 256.0:.2f}/{o.y_fx / 256.0:.2f}, "
                      f"want 4/181.00/195.00")
    step(pool, o, level, far, 17)                # frame 46 -> cursor 6
    if (o.anim_cursor != 6 or abs(o.x_fx / 256.0 - 180.0) > 1e-6 or
            abs(o.y_fx / 256.0 - 195.5) > 1e-6):
        errors.append(f"frame 46 cursor/x/y {o.anim_cursor}/"
                      f"{o.x_fx / 256.0:.2f}/{o.y_fx / 256.0:.2f}, "
                      f"want 6/180.00/195.50")
    step(pool, o, level, far, 11)                # frame 57 -> cursor 8
    if (o.anim_cursor != 8 or abs(o.x_fx / 256.0 - 178.0) > 1e-6 or
            abs(o.y_fx / 256.0 - 195.0) > 1e-6):
        errors.append(f"frame 57 cursor/x/y {o.anim_cursor}/"
                      f"{o.x_fx / 256.0:.2f}/{o.y_fx / 256.0:.2f}, "
                      f"want 8/178.00/195.00")
    step(pool, o, level, far, 12)                # frame 69 -> cursor 0
    if (o.anim_cursor != 0 or abs(o.x_fx / 256.0 - 178.0) > 1e-6 or
            abs(o.y_fx / 256.0 - 195.5) > 1e-6):
        errors.append(f"frame 69 cursor/x/y {o.anim_cursor}/"
                      f"{o.x_fx / 256.0:.2f}/{o.y_fx / 256.0:.2f}, "
                      f"want 0/178.00/195.50")
    # 69 frames/cycle, 8 px/cycle: 2 full cycles = 170.0 and bob back to 0.
    step(pool, o, level, far, 69)
    if (o.anim_cursor != 0 or abs(o.x_fx / 256.0 - 170.0) > 1e-6 or
            abs(o.y_fx / 256.0 - 195.0) > 1e-6):
        errors.append(f"frame 138 cursor/x/y {o.anim_cursor}/"
                      f"{o.x_fx / 256.0:.2f}/{o.y_fx / 256.0:.2f}, "
                      f"want 0/170.00/195.00")

    # ---- wall block -> $E531 turn alert --------------------------------
    # Solid cell at x=176..191 covers the step from 183 to 181.
    wall = fake_level(solid_cells=((11, 11), (11, 12)))  # x=176..191
    pool, o = spawn()
    step(pool, o, wall, far, 15)                 # frame 15 step is blocked
    if o.state != 2 or o.anim_frame != 1 or o.burst != 6 or \
            o.spit_left != 0x3B:
        errors.append(f"wall block state/3F/39/3D {o.state}/{o.anim_frame}/"
                      f"{o.burst}/{o.spit_left:#x}, want 2/1/6/0x3b")
    if abs(o.x_fx / 256.0 - 186.0) > 1e-6:
        errors.append(f"blocked zombie moved to x {o.x_fx / 256.0:.2f}")

    # ---- alert -> 6 -> 8 -> 0 flips the facing --------------------------
    pool, o = spawn()
    _zombie_alert(o, mark_turn=True)
    if (o.state != 2 or o.burst != 6 or o.spit_left != 0x3B or
            o.anim_id != 2 or o.anim_cursor != 0 or
            o.anim_subtimer != 14 or o.anim_frame != 1):
        errors.append(f"alert state/anim fields {o.state}/{o.burst}/"
                      f"{o.spit_left:#x}/{o.anim_id}/{o.anim_cursor}/"
                      f"{o.anim_subtimer}/{o.anim_frame}")
    # State 2 waits for cursor 4, last frame: 14 + 10 + 12 = 36 frames.
    step(pool, o, level, far, 36)
    if o.state != 6 or o.anim_id != 6 or o.spit_left != 0x3B:
        errors.append(f"after anim 2: state/anim/3D {o.state}/{o.anim_id}/"
                      f"{o.spit_left:#x}, want 6/6/0x3b")
    step(pool, o, level, far, 0x3B)              # 59-frame countdown
    if o.state != 8 or o.anim_id != 8:
        errors.append(f"after $3D: state/anim {o.state}/{o.anim_id}, "
                      f"want 8/8")
    step(pool, o, level, far, 56)                # anim 8: 16+15+14+11
    if (o.state != 0 or o.move_dir != 1 or o.facing != 1 or
            o.body_flags != 0x60 or o.anim_frame != 0 or o.anim_id != 0):
        errors.append(f"turn result state/dir/facing/$0A/3F/anim "
                      f"{o.state}/{o.move_dir}/{o.facing}/"
                      f"{o.body_flags:#04x}/{o.anim_frame}/{o.anim_id}, "
                      f"want 0/1/1/0x60/0/0")

    # ---- attack gate -----------------------------------------------------
    # Facing left (move_dir 2, X = $09 & 2 -> band 0x12..0x18 = 18..23):
    # the player 40 px left and 80 px above is direction code 22 and sits
    # inside the $EA60 probe box (dy 80 < 128 + player half).
    pool, o = spawn()
    o.state = 2
    o.burst = 0x0A
    _zombie_anim_reset(o, 2)
    player = SimpleNamespace(x=186.0 - 40.0, y=195.0 - 80.0 + 8.0)
    from dcpy.object import _zombie_dir_code
    code = _zombie_dir_code(o, player)
    if not (0x12 <= code < 0x18):
        errors.append(f"test setup: dir code {code} not in the left band")
    else:
        step(pool, o, level, player, 36)         # state 2 -> gate -> 4
        if o.state != 4 or o.spit_left != ZOMBIE_ATTACK_FRAMES or \
                o.landings != 0 or o.anim_id != 4:
            errors.append(f"gate hit state/3D/3E/anim {o.state}/"
                          f"{o.spit_left:#x}/{o.landings}/{o.anim_id}, "
                          f"want 4/0x0d/0/4")
        step(pool, o, level, player, ZOMBIE_ATTACK_FRAMES)
        if o.landings != 1:
            errors.append(f"attack countdown did not release at 13 frames "
                          f"(state {o.state}, landings {o.landings})")
        # anim 4 cursor 0 lasts 16 frames; 3 more past the release -> cursor 2
        step(pool, o, level, player, 3)
        if o.state != 4 or o.anim_cursor == 0:
            errors.append(f"anim 4 did not leave cursor 0 (state {o.state}, "
                          f"cursor {o.anim_cursor})")
        step(pool, o, level, player, 7)          # subtimer 8 -> 1
        if o.state != 0x0A or o.anim_id != 0x0A:
            errors.append(f"attack exit state/anim {o.state}/{o.anim_id}, "
                          f"want 10/10")
        step(pool, o, level, player, 22)         # anim 10: 15 + 7 frames
        if o.state != 0 or o.anim_id != 0:
            errors.append(f"state 10 exit {o.state}/{o.anim_id}, want 0/0")

    # Gate reject (player below): right into state 10.
    pool, o = spawn()
    o.state = 2
    o.burst = 0x0A
    _zombie_anim_reset(o, 2)
    low = SimpleNamespace(x=146.0, y=495.0)
    step(pool, o, level, low, 36)
    if o.state != 0x0A or o.anim_id != 0x0A:
        errors.append(f"gate reject state/anim {o.state}/{o.anim_id}, "
                      f"want 10/10")

    # ---- state-0 probe rolls with the measured LCG stream ---------------
    pool, o = spawn()
    step(pool, o, level, SimpleNamespace(x=1000.0, y=195.0), 4 * 69)
    if o.state == 0:
        errors.append("the cursor-8 probe never woke the zombie in 4 cycles")
    return errors


def runtime_pass(args: argparse.Namespace, tmp: Path) -> list[str]:
    env = dict(os.environ,
               DC_AREA=str(AREA),
               DC_RUN_FRAMES=str(FRAMES),
               DC_TRACE_OBJECTS=str(tmp / "objects.csv"),
               DC_TRACE_CSV=str(tmp / "player.csv"),
               DC_NO_AUDIO="1", DC_NO_SAVE="1", DC_NO_STORY="1",
               DC_NO_RENDER="1")
    for key in ("DC_DEMO", "DC_STATE", "DC_TITLE", "DC_CAMPAIGN"):
        env.pop(key, None)
    proc = subprocess.run([str(args.binary), "--assets", str(args.assets)],
                          cwd=ROOT, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=180)
    if proc.returncode != 0:
        return [f"binary exited {proc.returncode}\n" + proc.stdout[-1200:]]
    rows = [r for r in csv.DictReader(open(tmp / "objects.csv"))
            if int(r["species"]) == ZOMBIE_SPECIES]
    if not rows:
        return ["no species $7D object in the area-6 trace"]
    first = {}
    for r in rows:
        first.setdefault(r["slot"], r)
    errors = []
    if len(first) != 4:
        errors.append(f"{len(first)} zombie slots in area 6, want 4")
    if any(r["type"] != str(int(OBJECT_ENEMY)) for r in first.values()):
        errors.append("a $7D record did not enter the pool as OBJECT_ENEMY")
    if any(r["hp"] != "2" for r in first.values()):
        errors.append("area-6 zombie HP != 2")
    by_slot: dict[str, list] = {}
    for r in rows:
        by_slot.setdefault(r["slot"], []).append(r)
    seen_attack = False
    seen_turn = False
    for slot, rs in by_slot.items():
        xs = [float(r["x"]) for r in rs]
        if max(xs) - min(xs) < 30.0:
            errors.append(f"slot {slot} walked only "
                          f"{max(xs) - min(xs):.1f} px")
        states = [int(r["state"]) for r in rs]
        seq = [s for i, s in enumerate(states)
               if i == 0 or states[i - 1] != s]
        if any(a == 2 and b == 6 for a, b in zip(seq, seq[1:])):
            seen_turn = True
        if 4 in states:
            seen_attack = True
    if not seen_turn:
        errors.append("no zombie went state 2 -> 6")
    if not seen_attack:
        errors.append("no zombie reached the attack state 4")
    return errors


def main() -> int:
    args = parse_args()
    if not args.binary.is_file():
        print("zombie: no binary (skip)")
        return 77
    if not (args.assets / f"room_area{AREA}.json").is_file():
        print("zombie: no assets (skip)")
        return 77
    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-zombie-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)
    errors = unit_pass() + runtime_pass(args, tmp)
    if errors:
        print("zombie: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print("zombie: PASS (spawn/HP, 69-frame walk cycle 3/2/1/2 px + bob, "
          "wall turn, alert 2->6->8->0 flip, attack gate 4->10->0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
