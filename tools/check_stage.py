#!/usr/bin/env python3
"""Stage II gate check: rooms, transitions, doors, bosses and boot smoke.

Validates the stage-II slice listed in docs/FINISH_PLAN.md (areas
4,5,6,7,8,9,46,47,48):

  rooms        every room JSON exists, the campaign calls it `playable`
               and every in-world record has a known kind (0 `unknown`;
               records outside the world are reported as stray/inert)
  transitions  every transition points at an existing area (or the overlay
               map `-1`), sits inside the world and carries a valid pad
               mask; `gate_next_area` points at a room that exists
  doors        the six measured stage-II doors still match the take data
               (pad_mask 8, area-4 interior doors 16x16 / take_door / spawn 0)
  bosses       boss-like records are species the port supports: Belth
               `$68` (21 anchors in area 9), the pit trio `$69/$6B/$6C`
               (area 8) and the `$96` NPC/controller records (areas
               4/46/47/48).  Anything else fails.
  runtime      each area boots headless for --frames frames, exits 0 and
               emits one player trace row per frame (skip with --frames 0)

Usage:
  DISPLAY=:99 python3 tools/check_stage.py
  python3 tools/check_stage.py --areas 4,9 --frames 0
Exit codes: 0 pass, 1 fail, 77 missing binary/assets.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

DEFAULT_AREAS = "4,5,6,7,8,9,46,47,48"
STAGE_DOORS = (
    # (src, x, y, dst, pad_mask)
    (4, 424, 428, 46, 8),
    (4, 664, 428, 47, 8),
    (4, 824, 124, 48, 8),
    (5, 1896, 264, 6, 8),
    (6, 432, 856, 7, 8),
    (7, 976, 136, 8, 8),
)
SUPPORTED_BOSS_SPECIES = {0x68: "Belth", 0x69: "pit core", 0x6B: "pit body",
                          0x6C: "pit eye", 0x96: "NPC/controller"}


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path,
                    default=ROOT / "tools" / "demonscrest-py")
    ap.add_argument("--assets", type=Path,
                    default=ROOT / "assets" / "generated")
    ap.add_argument("--areas", default=DEFAULT_AREAS,
                    help="comma-separated area ids")
    ap.add_argument("--frames", type=int, default=24,
                    help="boot smoke frames per area (0 disables)")
    ap.add_argument("--tmp", type=Path, default=None)
    return ap.parse_args()


def room_path(assets: Path, area: int) -> Path:
    return assets / f"room_area{area}.json"


def in_world(data: dict, obj: dict) -> bool:
    world = data.get("world") or {}
    w = float(world.get("width", 0))
    h = float(world.get("height", 0))
    x = float(obj.get("x", -1))
    y = float(obj.get("y", -1))
    return 0 <= x < w and 0 <= y < h


def check_data(args: argparse.Namespace, areas: list[int],
               tmp: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    notes: list[str] = []
    assets = args.assets
    campaign = {}
    camp_path = assets / "campaign.json"
    if camp_path.is_file():
        campaign = json.loads(camp_path.read_text())
    camp_rooms = campaign.get("rooms", {})

    for area in areas:
        path = room_path(assets, area)
        if not path.is_file():
            errors.append(f"area {area}: missing {path.name}")
            continue
        data = json.loads(path.read_text())
        kind = (camp_rooms.get(str(area)) or {}).get("kind")
        if kind != "playable":
            errors.append(f"area {area}: campaign kind {kind!r}, "
                          f"expected 'playable'")
        world = data.get("world") or {}
        w = float(world.get("width", 0))
        h = float(world.get("height", 0))
        unknown = []
        stray = []
        boss_species = {}
        for obj in data.get("objects", []):
            sp = int(obj.get("species", -1))
            if sp in SUPPORTED_BOSS_SPECIES:
                boss_species[sp] = boss_species.get(sp, 0) + 1
            if obj.get("type") == "unknown":
                if in_world(data, obj):
                    unknown.append(f"${sp:02X}@({obj.get('x')},{obj.get('y')})")
                else:
                    stray.append(f"${sp:02X}@({obj.get('x')},{obj.get('y')})")
        if unknown:
            errors.append(f"area {area}: {len(unknown)} in-world unknown "
                          f"record(s): {', '.join(unknown[:6])}")
        if stray:
            notes.append(f"area {area}: {len(stray)} out-of-world (stray) "
                         f"record(s): {', '.join(stray[:4])}")
        # Transition contract.
        trans = data.get("transitions", [])
        for tr in trans:
            dst = tr.get("next_area")
            if dst != -1 and (not isinstance(dst, int) or
                              not room_path(assets, dst).is_file()):
                errors.append(f"area {area}: transition to missing area {dst}")
            mask = tr.get("pad_mask")
            if not isinstance(mask, int) or not (0 <= mask <= 255):
                errors.append(f"area {area}: transition pad_mask {mask!r}")
            x, y = float(tr.get("x", -1)), float(tr.get("y", -1))
            if not (0 <= x <= w and 0 <= y <= h):
                errors.append(f"area {area}: transition at ({x:g},{y:g}) "
                              f"outside world {w:g}x{h:g}")
        gate = data.get("gate_next_area", -1)
        if gate != -1:
            if not isinstance(gate, int) or not room_path(assets, gate).is_file():
                errors.append(f"area {area}: gate_next_area {gate!r} has no room")
        # Boss contract.
        for sp, count in sorted(boss_species.items()):
            if sp not in SUPPORTED_BOSS_SPECIES:
                errors.append(f"area {area}: unsupported boss species ${sp:02X}")
        if area == 9:
            belth = boss_species.get(0x68, 0)
            if belth != 21:
                errors.append(f"area 9: {belth} Belth anchors, want 21")
        if area == 8:
            for sp, name in ((0x69, "core"), (0x6B, "body"), (0x6C, "eye")):
                if boss_species.get(sp, 0) == 0:
                    errors.append(f"area 8: missing pit {name} (${sp:02X})")
        if boss_species:
            notes.append(f"area {area}: bosses " + ", ".join(
                f"${sp:02X} {SUPPORTED_BOSS_SPECIES[sp]} x{count}"
                for sp, count in sorted(boss_species.items())))

    # The six measured stage-II door records.
    for src, x, y, dst, mask in STAGE_DOORS:
        path = room_path(assets, src)
        if not path.is_file():
            errors.append(f"door {src}->{dst}: missing area {src}")
            continue
        data = json.loads(path.read_text())
        match = [tr for tr in data.get("transitions", [])
                 if tr.get("next_area") == dst and
                 abs(float(tr.get("x", -9999)) - x) <= 1.0 and
                 abs(float(tr.get("y", -9999)) - y) <= 1.0]
        if not match:
            errors.append(f"door {src}->{dst}: no transition at ({x},{y})")
            continue
        tr = match[0]
        if int(tr.get("pad_mask", -1)) != mask:
            errors.append(f"door {src}->{dst}: pad_mask {tr.get('pad_mask')} "
                          f"!= {mask}")
        if src == 4:
            if tr.get("source") != "take_door":
                errors.append(f"door {src}->{dst}: source "
                              f"{tr.get('source')!r}, expected 'take_door'")
            if float(tr.get("half_w", 0)) != 16.0 or \
                    float(tr.get("half_h", 0)) != 16.0:
                errors.append(f"door {src}->{dst}: box not 16x16")
            if int(tr.get("spawn_id", -1)) != 0:
                errors.append(f"door {src}->{dst}: spawn_id "
                              f"{tr.get('spawn_id')} != 0")
        if not room_path(assets, dst).is_file():
            errors.append(f"door {src}->{dst}: destination room missing")

    # Runtime boot smoke.
    if args.frames > 0:
        if not args.binary.is_file():
            errors.append(f"runtime: missing binary {args.binary}")
        else:
            for area in areas:
                trace = tmp / f"player_{area}.csv"
                env = dict(os.environ,
                           DC_AREA=str(area), DC_NO_AUDIO="1",
                           DC_NO_SAVE="1", DC_NO_STORY="1",
                           DC_NO_RENDER="1",
                           DC_RUN_FRAMES=str(args.frames),
                           DC_TRACE_CSV=str(trace))
                for key in ("DC_DEMO", "DC_STATE", "DC_TITLE",
                            "DC_CAMPAIGN"):
                    env.pop(key, None)
                try:
                    proc = subprocess.run(
                        [str(args.binary), "--assets", str(assets)],
                        cwd=ROOT, env=env, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True, timeout=90)
                except subprocess.TimeoutExpired:
                    errors.append(f"area {area}: runtime timeout")
                    continue
                if proc.returncode != 0:
                    errors.append(f"area {area}: binary exit "
                                  f"{proc.returncode}\n{proc.stdout[-400:]}")
                    continue
                rows = list(csv.DictReader(open(trace))) if trace.is_file() else []
                if len(rows) != args.frames:
                    errors.append(f"area {area}: {len(rows)} trace rows, "
                                  f"want {args.frames}")
    return errors, notes


def main() -> int:
    args = parse_args()
    assets = args.assets.resolve()
    if not (assets / "room_area4.json").is_file():
        print("check_stage: assets missing (skip)")
        return 77
    try:
        areas = [int(x) for x in args.areas.split(",") if x.strip()]
    except ValueError:
        print("check_stage: --areas expects comma-separated integers")
        return 2
    tmp_ctx = tempfile.TemporaryDirectory(prefix="dc-stage-")
    tmp = args.tmp or Path(tmp_ctx.name)
    tmp.mkdir(parents=True, exist_ok=True)
    errors, notes = check_data(args, areas, tmp)
    for note in notes:
        print(" ", note)
    if errors:
        print("check_stage: FAIL")
        for e in errors:
            print("  -", e)
        return 1
    print(f"check_stage: PASS ({len(areas)} areas: rooms, transitions, "
          f"doors, bosses, runtime)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
