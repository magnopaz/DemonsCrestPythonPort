#!/usr/bin/env python3
"""Derive an L3 savestate from an input-only take at a chosen guest frame.

The music capture tool needs a save state at the moment a track is playing.
Several tracks (ruined city, town, dark forest, ...) have no save in the tree,
but the project's input-only takes replay from boot and can be stopped at any
frame.  This tool replays a take, runs to the requested guest frame, and calls
the trace build's `save_state`, producing a `.sav` that
`tools/audio/capture_music.py --save` can resume.

Usage:
  python3 tools/audio/save_from_take.py \
      --take ../DemonsCrestSNESRecomp/build-trace/captures/rec_stage2_trace/stage_II_ruined-city-dark-avenue \
      --frame 4200 --out /tmp/lvl_II_avenue.sav

  1. Replay the take to the requested guest frame in the trace build;
  2. `savestate <slot>` writes the frontend snapshot (the trace build writes
     it under `build-trace/saves/save<slot>.sav`), the format
     `--resume-state` and `capture_music.py --save` consume;
  3. copy the newest slot file to `--out`.

The L3 `save_state` command writes a different (minimal) format and does not
resume through `--resume-state`; this tool deliberately uses the slot command.

The take must start at boot (the log's first gframe is 1); a mid-session take
cannot be replayed without the boot prefix.  Use a unique --port per run.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools" / "oracle"))

import trace_stage as T  # noqa: E402


def write_replay(take: Path, out: Path) -> tuple[Path, int]:
    log = take / "input_log.jsonl"
    if not log.is_file():
        nested = sorted(p / "input_log.jsonl" for p in take.glob("rec_*")
                        if (p / "input_log.jsonl").is_file())
        if not nested:
            raise SystemExit(f"no input_log.jsonl under {take}")
        log = nested[-1]
    samples = []
    for line in log.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        samples.append({"frame": int(rec.get("gframe", rec["frame"])),
                        "inputs": int(rec["inputs"]), "active": 1})
    if samples and samples[0]["frame"] > 1:
        print("save_from_take: warning: the log does not start at boot",
              file=sys.stderr)
    out.write_text("\n".join(json.dumps(s, separators=(",", ":"))
                             for s in samples) + "\n")
    return out, samples[-1]["frame"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--frame", required=True, type=int,
                    help="guest frame to stop at")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--port", type=int, default=4420)
    ap.add_argument("--rom", default="")
    ap.add_argument("--exe", type=Path, default=None)
    ap.add_argument("--timeout", type=float, default=1800.0)
    args = ap.parse_args()

    take = args.take if args.take.is_dir() else args.take.parent
    replay = Path("/tmp/save_from_take.replay.jsonl")
    replay, last = write_replay(take, replay)
    if args.frame > last:
        raise SystemExit(f"take ends at gframe {last}, cannot stop at "
                         f"{args.frame}")
    rom = T.find_rom(args.rom)
    exe = args.exe or T.find_exe(T.RECOMP)
    proc = T.launch(exe, rom, args.port, [])
    try:
        c = T.connect(args.port)
        reply = c.cmd(f"replay_input {replay.as_posix()}")
        if not reply.get("samples"):
            raise SystemExit("replay_input loaded 0 samples")
        T.run_to_patient(c, args.frame, timeout=args.timeout)
        area8d = c.read(0x008D, 1)[0]
        win = c.read(0x1000, 0x0D50)
        x = (win[0x30] | win[0x31] << 8 | win[0x32] << 16) / 256.0
        y = (win[0x33] | win[0x34] << 8 | win[0x35] << 16) / 256.0
        args.out.parent.mkdir(parents=True, exist_ok=True)
        save_roots = [Path(T.RECOMP) / "build-trace" / "saves",
                      Path(T.RECOMP) / "build" / "saves",
                      Path(T.RECOMP) / "saves"]
        before = {}
        for root in save_roots:
            if root.is_dir():
                for p in root.glob("*.sav"):
                    before[p] = p.stat().st_mtime
        c.cmd("savestate 3")
        T.run_to_patient(c, c.frame() + 3, timeout=args.timeout)
        slot_file = None
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            candidates = []
            for root in save_roots:
                if not root.is_dir():
                    continue
                for p in root.glob("*.sav"):
                    mtime = p.stat().st_mtime
                    if before.get(p) != mtime or p not in before:
                        candidates.append(p)
            if candidates:
                slot_file = max(candidates, key=lambda p: p.stat().st_mtime)
                break
            time.sleep(0.1)
        if slot_file is None:
            raise SystemExit("savestate wrote no new file under "
                             + ", ".join(str(r) for r in save_roots))
        shutil.copyfile(slot_file, args.out)
        print(f"frame {c.frame()} area8d {area8d} (area {area8d // 2}) "
              f"player ({x:.1f}, {y:.1f}) -> {args.out} "
              f"(from {slot_file.name})")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
