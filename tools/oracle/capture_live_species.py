#!/usr/bin/env python3
"""Capture live species frames from a save state (optionally replaying inputs).

Unlike `capture_species.py` (which injects a bare object record), this tool
resumes a real save state where the species is already spawned by the game and
dumps OAM/CGRAM/VRAM in the format `tools/dc_extract/extract_species.py` bakes.
An optional `--replay-log` replays a take's `input_log.jsonl` from the save's
resume frame, so a savestate recorded mid-take can reach later rooms/states
without replaying from boot.

Only one object per species is written per frame (the first matching slot, or
the slot selected by `--slots`); the manifest therefore never mixes two
objects in one frame record.  Hidden objects (`$0C` bit 7 set) are skipped
unless `--include-hidden` is given.

Usage:
  python3 tools/oracle/capture_live_species.py \
      --save ../DemonsCrestSNESRecomp/build-trace/saves/dark_place.sav \
      --replay-log ../DemonsCrestSNESRecomp/build-trace/captures/rec_20261206_232307/input_log.jsonl \
      --species 0x05,0x1d,0x73 --slots 8,10,11,12 \
      --frames "22598:22660:2,23340:23980:4" --out captures/dark_room

Frame specs are comma-separated `N`, `START:END` or `START:END:STEP`, inclusive.
The output directory gets `manifest.json` plus `s<hex>/f<frame>.json` and
`f<frame>.vram.bin`; run `bake_dark_room.py --dump <out> --out assets/generated`
for the dark-room set (or `extract_species.py --dump <out> --out ... --cluster`).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECOMP = Path(os.environ.get("RECOMP_DIR", ROOT.parent / "DemonsCrestSNESRecomp"))
ROM = Path(os.environ.get("ROM", ROOT.parent / "roms" / "Demon's Crest (USA).sfc"))
OBJ_BASE, OBJ_STRIDE, OBJ_SLOTS = 0x1080, 0x50, 41


class Client:
    def __init__(self, sock: socket.socket):
        self.f = sock.makefile("rwb")

    def cmd(self, text: str) -> dict:
        self.f.write((text + "\n").encode())
        self.f.flush()
        line = self.f.readline()
        if not line:
            raise RuntimeError(f"debug server closed after {text!r}")
        msg = json.loads(line)
        if "error" in msg:
            raise RuntimeError(f"{text!r}: {msg['error']}")
        return msg

    def frame(self) -> int:
        return int(self.cmd("frame")["frame"])

    def run_to(self, target: int) -> None:
        if self.frame() >= target:
            return
        self.cmd(f"run_to_frame {target}")
        deadline = time.monotonic() + 1800.0
        while self.frame() < target:
            if time.monotonic() > deadline:
                raise RuntimeError(f"timeout waiting for frame {target}")
            time.sleep(0.02)

    def read(self, addr: int, n: int) -> bytes:
        out = b""
        for a in range(addr, addr + n, 0x100):
            out += bytes.fromhex(
                self.cmd(f"read_ram {a:x} {min(0x100, addr + n - a)}")
                ["hex"].replace(" ", ""))
        return out[:n]

    def dump(self, command: str) -> bytes:
        return bytes.fromhex(self.cmd(command)["hex"].replace(" ", ""))


def connect(port: int, timeout: float = 90.0) -> Client:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            return Client(socket.create_connection(("127.0.0.1", port),
                                                   timeout=3))
        except OSError:
            time.sleep(0.1)
    raise SystemExit(f"capture_live_species: no debug server on port {port}")


def find_exe() -> Path:
    for rel in ("build-trace/DemonsCrestSNESRecomp",
                "build/DemonsCrestSNESRecomp",
                "build-trace/DemonsCrestSNESRecomp.exe"):
        if (RECOMP / rel).is_file():
            return RECOMP / rel
    raise SystemExit(f"capture_live_species: no recomp build under {RECOMP}")


def parse_frames(spec: str) -> list[int]:
    out: list[int] = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        parts = [int(x, 0) for x in item.split(":")]
        if len(parts) == 1:
            out.append(parts[0])
        else:
            start, end = parts[0], parts[1]
            step = parts[2] if len(parts) > 2 else 1
            out.extend(range(start, end + 1, max(1, step)))
    return sorted(set(out))


def fx(raw: bytes, off: int) -> float:
    return (raw[off] | raw[off + 1] << 8 | raw[off + 2] << 16) / 256.0


def build_replay(log_path: Path, out_path: Path) -> None:
    samples = [json.loads(line) for line in
               log_path.read_text().splitlines() if line.strip()]
    if not samples:
        raise SystemExit(f"capture_live_species: empty input log {log_path}")
    rows = [json.dumps({"frame": f, "inputs": 0, "active": 3},
                       separators=(",", ":"))
            for f in range(0, samples[0].get("gframe", samples[0]["frame"]))]
    for sample in samples:
        rows.append(json.dumps({
            "frame": sample.get("gframe", sample["frame"]),
            "inputs": sample.get("inputs", 0),
            "active": sample.get("active", 3),
        }, separators=(",", ":")))
    out_path.write_text("\n".join(rows) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--save", type=Path, required=True)
    ap.add_argument("--replay-log", type=Path, default=None)
    ap.add_argument("--species", required=True,
                    help="comma-separated species ids (hex or decimal)")
    ap.add_argument("--slots", default="",
                    help="optional comma-separated pool slot filter")
    ap.add_argument("--frames", required=True,
                    help="comma-separated N or START:END[:STEP] ranges")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-frames", type=int, default=48,
                    help="max captured frames per species (0 = unlimited)")
    ap.add_argument("--include-hidden", action="store_true")
    ap.add_argument("--port", type=int, default=4690)
    ap.add_argument("--rom", type=Path, default=ROM)
    args = ap.parse_args()

    species = {int(x, 0) for x in args.species.split(",") if x.strip()}
    slots = ({int(x, 0) for x in args.slots.split(",") if x.strip()}
             if args.slots else None)
    frames = parse_frames(args.frames)
    if not frames:
        raise SystemExit("capture_live_species: no frames selected")
    save = args.save.resolve()
    if not save.is_file():
        raise SystemExit(f"capture_live_species: missing save {save}")
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    for sp in species:
        sub = args.out / f"s{sp:02x}"
        if sub.is_dir():
            for old in list(sub.glob("f*.json")) + list(sub.glob("f*.vram.bin")):
                old.unlink()
    resume = Path(f"/tmp/capture_live_{args.port}.sav")
    shutil.copyfile(save, resume)
    replay = None
    if args.replay_log:
        replay = Path(f"/tmp/capture_live_{args.port}.jsonl")
        build_replay(args.replay_log.resolve(), replay)

    env = dict(os.environ, SNESRECOMP_DEBUG_PORT=str(args.port),
               SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    log = open(f"/tmp/capture_live_{args.port}.log", "wb")
    proc = subprocess.Popen([str(find_exe()), str(args.rom.resolve()),
                             "--paused", "--resume-state", str(resume)],
                            cwd=str(RECOMP), env=env, stdout=log, stderr=log)
    manifest_path = args.out / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text())
            manifest.setdefault("species", {})
            manifest["save"] = str(save)
        except (OSError, ValueError):
            manifest = {"save": str(save), "species": {}}
    else:
        manifest = {"save": str(save), "species": {}}
    captured: dict[int, list[int]] = {sp: [] for sp in species}
    try:
        client = connect(args.port)
        client.run_to(client.frame() + 2)
        if replay is not None:
            reply = client.cmd(f"replay_input {replay.as_posix()}")
            if not reply.get("samples"):
                raise SystemExit("capture_live_species: replay loaded 0 samples")
        for frame in frames:
            client.run_to(frame)
            pool = client.read(OBJ_BASE, OBJ_STRIDE * OBJ_SLOTS)
            task = client.read(0x1000, 0x80)
            head = client.read(0x00B8, 0x10)
            cam = [head[0x08] | head[0x09] << 8,
                   head[0x0C] | head[0x0D] << 8]  # $00C0 / $00C4 camera
            player = [fx(task, 0x30), fx(task, 0x33)]
            for slot in range(OBJ_SLOTS):
                if slots is not None and slot not in slots:
                    continue
                rec = pool[slot * OBJ_STRIDE:(slot + 1) * OBJ_STRIDE]
                sp = rec[2]
                if sp not in species or not rec[0]:
                    continue
                if not args.include_hidden and (rec[0x0C] & 0x80):
                    continue
                if args.max_frames and len(captured[sp]) >= args.max_frames:
                    continue
                if frame in captured[sp]:
                    continue  # one object record per species/frame
                captured[sp].append(frame)
                state = {
                    "species": sp,
                    "frame": frame,
                    "slot_index": slot,
                    "slot": rec.hex(),
                    "object_world": [fx(rec, 0x30), fx(rec, 0x33)],
                    "player_world": player,
                    "camera": cam,
                    "ppu": client.cmd("get_ppu_state"),
                    "oam": client.dump("dump_oam").hex(),
                    "cgram": client.dump("dump_cgram").hex(),
                }
                out_dir = args.out / f"s{sp:02x}"
                out_dir.mkdir(parents=True, exist_ok=True)
                base = out_dir / f"f{frame:06d}"
                base.with_suffix(".json").write_text(json.dumps(state))
                base.with_suffix(".vram.bin").write_bytes(
                    client.dump("dump_vram"))
        for sp, used in captured.items():
            if not used:
                continue
            key = f"{sp:02x}"
            old = manifest["species"].get(key, {})
            frames_all = sorted(set(old.get("frames", [])) | set(used))
            manifest["species"][key] = {
                "species": sp,
                "frames": frames_all,
                "source": f"capture_live_species {save.name}",
            }
            print(f"species {sp:#04x}: {len(used)} captured frames")
        manifest_path.write_text(json.dumps(manifest, indent=1))
        print(f"capture_live_species: wrote {args.out}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        resume.unlink(missing_ok=True)
        if replay is not None:
            replay.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
