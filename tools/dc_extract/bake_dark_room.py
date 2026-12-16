#!/usr/bin/env python3
"""Bake the dark-room species ($05 flame, $1D ghost, $73 bat) from a capture.

Input is a `capture_live_species.py --dump` directory holding frames of the
real game (`captures/dark_room` in this tree).  Each frame carries the WRAM
camera (`$00C0/$00C4`) so the sprite anchor is derived relative to the object
origin without depending on the player's animation pose.

Sprites are selected as the connected OAM cluster of the same palette nearest
the object screen origin, composed from the captured VRAM/CGRAM, normalised to
face right (the engine mirrors when `o.facing < 0`) and deduplicated per state.
The most frequent pose at each animation cursor is kept, which drops transient
one-frame OAM dumps.  Output is `enemy_<species>_<n>.png` plus a merged
`species_anim.json` entry with `states` keyed by the ROM state numbers.

Usage:
  python3 tools/dc_extract/bake_dark_room.py \
      --dump captures/dark_room --out assets/generated
"""

from __future__ import annotations

import argparse
import collections
import json
import struct
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract import (cgram_colors, compose_oam, parse_oam)  # noqa: E402
from extract_species import (box_distance, intersects,  # noqa: E402
                             sprite_clusters)

SPECIES = (0x05, 0x1D, 0x73)
# Species whose sprites are flipped according to `$0A` bit 6 (the ROM mirror).
MIRRORED = (0x1D, 0x73)
# State -> fallback state when that animation was not captured (state 0 is
# hidden for the ghost; the bat reuses its flight pose while retreating etc.).
FALLBACK = {
    0x1D: {4: 2, 6: 2, 8: 2},
    0x73: {4: 2, 6: 0, 8: 2},
}


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dump", type=Path, default=ROOT / "captures" / "dark_room")
    ap.add_argument("--out", type=Path, default=ROOT / "assets" / "generated")
    ap.add_argument("--radius-x", type=float, default=96.0)
    ap.add_argument("--radius-y", type=float, default=96.0)
    ap.add_argument("--max-distance", type=float, default=24.0)
    return ap.parse_args()


def load_frame(path: Path):
    state = json.loads(path.read_text())
    vram = list(struct.unpack("<32768H",
                              path.with_suffix(".vram.bin").read_bytes()))
    cgram = cgram_colors(bytes.fromhex(state["cgram"].replace(" ", "")))
    ppu = state["ppu"]
    obsel = int(str(ppu["obsel"]), 16)
    oam = bytes.fromhex(state["oam"].replace(" ", ""))
    return state, vram, cgram, obsel, oam


def extract_pose(args: argparse.Namespace, species: int, fr: int, dump: Path):
    path = dump / f"s{species:02x}" / f"f{fr:06d}.json"
    if not path.is_file():
        return None
    state, vram, cgram, obsel, oam = load_frame(path)
    rec = bytes.fromhex(state["slot"])
    if rec[0x0C] & 0x80 or not rec[0]:
        return None
    cam = state.get("camera")
    if not cam or cam == [0, 0]:
        return None
    sprites = parse_oam(oam, obsel)
    offset = (float(cam[0]), float(cam[1]))
    ow = state["object_world"]
    ox = ow[0] - offset[0]
    oy = ow[1] - offset[1]
    # Offscreen objects are culled part-by-part by the game's OAM uploader, so
    # a frame with the anchor outside the 256x224 screen can contain only a
    # clipped fragment (e.g. the ghost's offscreen turn poses).  Keep only
    # frames where the object origin is on-screen.
    if ox < 0.0 or ox > 256.0 or oy < 0.0 or oy > 224.0:
        return None
    pw = state["player_world"]
    px, py = pw[0] - offset[0], pw[1] - offset[1]
    player_box = (px - 24, py - 56, px + 24, py + 10)
    window = (ox - args.radius_x, oy - args.radius_y,
              ox + args.radius_x, oy + args.radius_y)
    cand = [s for s in sprites if s.y < 224
            and intersects(s.x, s.y, s.size, s.size, window)
            and not intersects(s.x, s.y, s.size, s.size, player_box)]
    clusters = sprite_clusters(cand, 0.0, same_palette=True)
    if not clusters:
        return None

    def box_of(c):
        return (min(s.x for s in c), min(s.y for s in c),
                max(s.x + s.size for s in c), max(s.y + s.size for s in c))

    best = min(clusters, key=lambda c: box_distance(box_of(c), ox, oy))
    if box_distance(box_of(best), ox, oy) > args.max_distance:
        return None
    obj_base = (obsel & 7) << 13
    try:
        img, min_x, min_y = compose_oam(
            vram[obj_base:obj_base + 0x2000], cgram, best)
    except SystemExit:
        return None
    bbox = img.getbbox()
    if bbox is None:
        return None
    img = img.crop(bbox)
    min_x += bbox[0]
    min_y += bbox[1]
    anchor_x = round(ox - min_x, 2)
    anchor_y = round(oy - min_y, 2)
    if species in MIRRORED and not (rec[0x0A] & 0x40):
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        anchor_x = round(img.width - anchor_x, 2)
    return {
        "image": img,
        "raw": img.tobytes(),
        "anchor_x": anchor_x,
        "anchor_y": anchor_y,
        "state": rec[5],
        "anim": rec[0x0D],
        "cursor": rec[0x0F],
        "duration": max(1, rec[0x0E]),
        "frame": fr,
    }


def main() -> int:
    args = parse_args()
    manifest_path = args.dump / "manifest.json"
    if not manifest_path.is_file():
        print(f"bake_dark_room: missing {manifest_path}", file=sys.stderr)
        return 77
    manifest = json.loads(manifest_path.read_text())
    args.out.mkdir(parents=True, exist_ok=True)
    anim_path = args.out / "species_anim.json"
    anim = json.loads(anim_path.read_text()) if anim_path.is_file() \
        else {"species": {}}
    species_map = anim.setdefault("species", {})

    for species in SPECIES:
        key = f"{species:02x}"
        entry = manifest["species"].get(key)
        if not entry:
            print(f"bake_dark_room: no capture for species {key}; skipping")
            continue
        # Group every captured frame by (state, cursor) and keep the most
        # frequent pose for each cursor (transient dumps lose/duplicate parts).
        by_cursor: dict[tuple[int, int], collections.Counter] = \
            collections.defaultdict(collections.Counter)
        samples: dict[bytes, dict] = {}
        for fr in entry["frames"]:
            pose = extract_pose(args, species, fr, args.dump)
            if pose is None:
                continue
            ck = (pose["state"], pose["cursor"])
            by_cursor[ck][pose["raw"]] += 1
            samples.setdefault(pose["raw"], pose)
        if not samples:
            print(f"bake_dark_room: species {key} produced no frames")
            continue

        # Build the ordered per-state pose list; reuse textures across states.
        pose_index: dict[bytes, int] = {}
        poses: list[dict] = []
        state_frames: dict[int, list[int]] = {}
        for (state, cursor) in sorted(by_cursor):
            raw = by_cursor[(state, cursor)].most_common(1)[0][0]
            if raw not in pose_index:
                pose_index[raw] = len(poses)
                poses.append(samples[raw])
            idx = pose_index[raw]
            frames_for_state = state_frames.setdefault(state, [])
            if idx not in frames_for_state:
                frames_for_state.append(idx)
            # Keep durations from the winning sample where sensible.
            poses[idx]["duration"] = max(poses[idx].get("duration", 1),
                                        samples[raw]["duration"])

        # Remove stale textures owned by this species.
        for old in args.out.glob(f"enemy_{key}_[0-9]*.png"):
            old.unlink()
        # Cap at the engine's 64 frames and 8 per state.
        if len(poses) > 64:
            poses = poses[:64]
            state_frames = {st: [i for i in v if i < 64]
                            for st, v in state_frames.items()}
        if not poses:
            continue
        frames_json = []
        for i, pose in enumerate(poses):
            tex = f"enemy_{key}_{i}.png"
            pose["image"].save(args.out / tex)
            frames_json.append({
                "texture": tex,
                "anchor_x": pose["anchor_x"],
                "anchor_y": pose["anchor_y"],
                "duration": min(10, max(1, int(pose["duration"]))),
                "width": pose["image"].width,
                "height": pose["image"].height,
            })
        # Apply state fallbacks (states not captured reuse another pose row).
        for st, src in FALLBACK.get(species, {}).items():
            if st not in state_frames and src in state_frames:
                state_frames[st] = list(state_frames[src])
        states_json = {str(st): frames[:8]
                       for st, frames in sorted(state_frames.items())}
        default_state = 2 if 2 in state_frames else \
            (0 if 0 in state_frames else min(state_frames))
        default_idx = (state_frames.get(default_state) or [0])[0]
        species_map[key] = {
            "species": species,
            "frames": frames_json,
            "states": states_json,
            "default": default_idx,
            "source": f"live capture {args.dump.name} (camera-anchored OAM)",
        }
        print(f"species {key}: {len(frames_json)} poses, states "
              f"{sorted(state_frames)} -> {args.out / key}")

    anim_path.write_text(json.dumps(anim, indent=1))
    print(f"bake_dark_room: wrote {anim_path} "
          f"({len(species_map)} species entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
