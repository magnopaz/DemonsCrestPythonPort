#!/usr/bin/env python3
"""Read the live object-pool records during a replayed take.

The ROM's hit pass ($82:880F) compares the two objects' +$28 records.  This
probe replays a take to a chosen frame, dumps every object slot (species,
x/y, $28/$2A/$2E, $36/$37, flags) and the bytes at those pointers in both
WRAM banks ($7E and $7F), so the record layout can be decoded from live data
instead of guessed from a desynced listing.

Usage:
  python3 tools/oracle/probe_hit_records.py <take> --frame 8600
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import trace_stage as T  # noqa: E402


def replay_json(take: Path, out: Path) -> Path:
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
    replay = out.with_suffix(".replay.jsonl")
    replay.write_text("\n".join(json.dumps(s, separators=(",", ":"))
                                for s in samples) + "\n")
    return replay


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("take", type=Path)
    ap.add_argument("--frame", required=True,
                    help="guest frame(s) to sample; comma-separated is allowed")
    ap.add_argument("--port", type=int, default=4479)
    ap.add_argument("--rom", default="")
    ap.add_argument("--exe", type=Path, default=None)
    ap.add_argument("--raw-at", default="",
                    help="extra bank:addr dump, e.g. 7E:D600")
    ap.add_argument("--timeout", type=float, default=900.0,
                    help="seconds to wait for the target frame (default 900)")
    args = ap.parse_args()

    take = args.take if args.take.is_dir() else args.take.parent
    rom = T.find_rom(args.rom)
    exe = args.exe or T.find_exe(T.RECOMP)
    replay = replay_json(take, Path("/tmp/probe_hit_records.json"))

    proc = T.launch(exe, rom, args.port, [])
    try:
        c = T.connect(args.port)
        r = c.cmd(f"replay_input {replay.as_posix()}")
        print("replay samples:", r.get("samples"), flush=True)
        frames = [int(v, 0) for v in args.frame.split(",")]
        for target in frames:
            c.cmd(f"run_to_frame {target}")
            deadline = time.monotonic() + args.timeout
            while c.frame() < target:
                if time.monotonic() > deadline:
                    raise RuntimeError(f"timeout waiting for frame {target}")
                time.sleep(0.05)
            time.sleep(0.05)
            print(f"\n=== frame {c.frame()} ===", flush=True)
            win = c.read(0x1000, 0xD50)
            print("player: state=%02x sub=%02x x=%.1f y=%.1f" % (
                win[5], win[6],
                (win[0x30] | win[0x31] << 8 | win[0x32] << 16) / 256.0,
                (win[0x33] | win[0x34] << 8 | win[0x35] << 16) / 256.0))
            pool = win[0x80:]
            ptrs = set()
            for i in range(41):
                rec = pool[i * 0x50:(i + 1) * 0x50]
                if len(rec) < 0x50 or not any(rec):
                    continue
                x = (rec[0x30] | rec[0x31] << 8 | rec[0x32] << 16) / 256.0
                y = (rec[0x33] | rec[0x34] << 8 | rec[0x35] << 16) / 256.0
                p28 = rec[0x28] | rec[0x29] << 8
                p2a = rec[0x2A] | rec[0x2B] << 8
                p2e = rec[0x2E] | rec[0x2F] << 8
                print(f"slot {i:2d} sp={rec[2]:02x} fl={rec[0]:02x}{rec[1]:02x} "
                      f"x={x:7.1f} y={y:7.1f} st={rec[5]:02x} sub={rec[6]:02x} "
                      f"ph={rec[0x3B]:02x} hp={rec[0x36]:02x} hit={rec[0x37]:02x} "
                      f"$28={p28:04x} $2a={p2a:04x} $2e={p2e:04x}")
                for p in (p28, p2a, p2e):
                    if 0xC000 <= p < 0xF000:
                        ptrs.add(p)
            for p in sorted(ptrs):
                for bank in (0, 0x10000):
                    if p + bank >= 0x20000:
                        continue
                    data = c.read(p + bank, 0x20)
                    tag = "$7E" if bank == 0 else "$7F"
                    print(f"  rec {tag}:{p:04x}: " +
                          " ".join(f"{b:02x}" for b in data), flush=True)
            if args.raw_at:
                bank, addr = args.raw_at.split(":")
                off = int(addr, 16) + (0x10000 if bank.upper() == "7F" else 0)
                data = c.read(off, 0x100)
                print(f"  raw {bank}:{addr}: " +
                      " ".join(f"{b:02x}" for b in data), flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
