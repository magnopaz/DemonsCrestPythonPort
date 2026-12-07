#!/usr/bin/env python3
"""Normalize a raw recorder input log into the replay_input JSONL format.

The recorder writes one line per presented frame:

  old: {"frame":<sequence>,"gframe":<guest frame>,"inputs":<mask>}
  new: {"frame":<guest>,"gframe":<guest>,"inputs":<mask>,"active":<mask>}

`replay_input` keys samples on the guest frame.  The old log's ``frame`` is a
presentation sequence and must not be used; this tool always writes the guest
frame as ``frame`` and adds ``active``.  It exists so any take can be replayed
against an oracle binary built before the recorder/parser fix.

Usage:
  python3 tools/oracle/normalize_input_log.py <take dir or input_log.jsonl>
      [-o replay.jsonl] [--active 3] [--shift N]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def find_log(path: Path) -> Path:
    if path.is_file():
        return path
    direct = path / "input_log.jsonl"
    if direct.is_file():
        return direct
    nested = sorted(p / "input_log.jsonl" for p in path.glob("rec_*")
                    if (p / "input_log.jsonl").is_file())
    if nested:
        return nested[-1]
    raise SystemExit(f"no input_log.jsonl under {path}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("take", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=None)
    ap.add_argument("--active", type=int, default=3)
    ap.add_argument("--shift", type=int, default=0,
                    help="add N to every guest frame (use -1 for logs "
                         "recorded before the 2026-12-06 alignment fix)")
    args = ap.parse_args()
    log = find_log(args.take)
    out = args.out or (log.parent / "replay.jsonl")
    samples = []
    bad = 0
    for line in log.read_text().splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            bad += 1
            continue
        gframe = rec.get("gframe", rec.get("frame"))
        if gframe is None:
            bad += 1
            continue
        inputs = int(rec.get("inputs", 0)) & 0xFFFF
        active = int(rec.get("active", args.active)) & 0x03
        frame = int(gframe) + args.shift
        if frame < 0:
            continue
        samples.append({"frame": frame, "inputs": inputs,
                        "active": active or 1})
    if not samples:
        raise SystemExit(f"no samples in {log}")
    samples.sort(key=lambda s: s["frame"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(json.dumps(s, separators=(",", ":"))
                             for s in samples) + "\n")
    seq = samples[0]["frame"]
    gaps = sum(1 for a, b in zip(samples, samples[1:])
               if b["frame"] != a["frame"] + 1)
    nonzero = sum(1 for s in samples if s["inputs"])
    print(f"normalize: {len(samples)} samples, gframe {samples[0]['frame']}"
          f"..{samples[-1]['frame']}, {gaps} gaps, {nonzero} nonzero,"
          f" {bad} bad line(s) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
