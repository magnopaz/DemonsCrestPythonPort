#!/usr/bin/env python3
"""Measure the ROM hit pass ($82:880F) on a save with scripted input.

The hit test is target-side and runs with DB = the record bank.  This probe
resumes a save, drives the controller, and arms the trace build's block
watches on the four interesting blocks:

    $82:88A3  box test passed (both axes)
    $82:88DA  damage path: target +$28 in Y, attacker slot in X
    $82:8901  damage row read: Y = target +$2E + attacker +$36
    $82:8912  after the HP subtraction

Every capture carries A/X/Y/D/DB/PB and the recomp call stack, so a record
pointer can be resolved against the ROM bank it lives in.  The tool decodes the
first two words of $28 records (half width/height) from the local ROM.

Usage:
  # walk right, jump the 32 px block, then shoot for a while
  python3 tools/oracle/probe_hit_geometry.py \
      --save ../DemonsCrestSNESRecomp/build/saves/save0.sav \
      --plan "100:right,60:right+b,200:right,100:right+y"

  # hold a single button mask and watch
  python3 tools/oracle/probe_hit_geometry.py --save ... --hold right+y --frames 600

The plan segments are `<frames>:<controller>`; the controller names are the
debug server's (`right+b`, `left+a`, `none`, ...).  `--stop-on-hit` (default)
freezes as soon as any watched block fires, then dumps the live slots so the
target's +$2E/+$36 can be read at the hit rather than later.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import trace_stage as T  # noqa: E402

HIT_PC = 0x8288A3
DAMAGE_PC = 0x8288DA
ROW_PC = 0x828901
AFTER_PC = 0x828912
WATCHES = (HIT_PC, DAMAGE_PC, ROW_PC, AFTER_PC)


def parse_plan(text: str) -> list[tuple[int, str]]:
    plan = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        frames, _, buttons = part.partition(":")
        if not buttons:
            raise SystemExit(f"bad plan segment {part!r} (want frames:buttons)")
        plan.append((int(frames), buttons.strip()))
    return plan


def rom_offset(bank: int, addr: int) -> int:
    return (bank & 0x7F) * 0x8000 + (addr & 0x7FFF)


class RecordReader:
    def __init__(self, rom: Path):
        self.data = rom.read_bytes()

    def record(self, bank: int, addr: int) -> tuple[int, int] | None:
        """Bank-$81 box records are two 16-bit words; other banks read as code."""
        if bank != 0x81 or not 0x8000 <= addr < 0x10000:
            return None
        off = rom_offset(bank, addr)
        w0 = int.from_bytes(self.data[off:off + 2], "little")
        w1 = int.from_bytes(self.data[off + 2:off + 4], "little")
        if 1 <= w0 <= 64 and 1 <= w1 <= 64:
            return w0, w1
        return None

    def row(self, bank: int, addr: int) -> bytes | None:
        if bank != 0x81 or not 0x8000 <= addr < 0x10000:
            return None
        off = rom_offset(bank, addr)
        return self.data[off:off + 16]


def slot_fields(raw: bytes) -> dict:
    def fx(o: int) -> float:
        return (raw[o] | raw[o + 1] << 8 | raw[o + 2] << 16) / 256.0

    def word(o: int) -> int:
        return raw[o] | raw[o + 1] << 8

    return {
        "flags": word(0),
        "species": raw[2],
        "state": raw[5],
        "substate": raw[6],
        "x": round(fx(0x30), 1),
        "y": round(fx(0x33), 1),
        "hitbox": word(0x28),
        "probe": word(0x2A),
        "row": word(0x2E),
        "hp": raw[0x36],
        "hits": raw[0x37],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--save", required=True, type=Path)
    ap.add_argument("--plan", default="",
                    help="frames:buttons segments, comma-separated")
    ap.add_argument("--hold", default="",
                    help="constant controller name (plan is ignored)")
    ap.add_argument("--frames", type=int, default=300,
                    help="frames to run with --hold")
    ap.add_argument("--warmup", type=int, default=20)
    ap.add_argument("--stop-on-hit", action=argparse.BooleanOptionalAction,
                    default=True)
    ap.add_argument("--rom", default="")
    ap.add_argument("--exe", type=Path, default=None)
    ap.add_argument("--port", type=int, default=4480)
    ap.add_argument("--timeout", type=float, default=900.0)
    args = ap.parse_args()

    if not args.save.is_file():
        raise SystemExit(f"no save at {args.save}")
    if not args.plan and not args.hold:
        args.hold = "right+y"
    rom = T.find_rom(args.rom)
    exe = args.exe or T.find_exe(T.RECOMP)
    reader = RecordReader(rom)
    tmp = Path("/tmp/probe_hit_geometry.sav")
    shutil.copyfile(args.save, tmp)

    proc = T.launch(exe, rom, args.port, ["--resume-state", str(tmp)])
    try:
        c = T.connect(args.port)
        start = c.frame()
        T.run_to_patient(c, start + args.warmup, timeout=args.timeout)
        for pc in WATCHES:
            c.cmd(f"block_watch_arm {pc:x} 0 120")
        print(f"start {start} (arms: "
              f"{', '.join(f'{pc:06x}' for pc in WATCHES)})", flush=True)

        segments = ([(args.frames, args.hold)] if args.hold
                    else parse_plan(args.plan))
        hit_at = None
        for frames, buttons in segments:
            print(f"  {frames:4d} frames p1={buttons}", flush=True)
            if buttons and buttons != "none":
                c.cmd(f"set_controller p1={buttons}")
            else:
                c.cmd("set_controller p1=none")
            end = c.frame() + frames
            while c.frame() < end:
                target = min(c.frame() + 1, end)
                c.cmd(f"run_to_frame {target}")
                deadline = time.monotonic() + args.timeout
                while c.frame() < target:
                    if time.monotonic() > deadline:
                        raise RuntimeError(f"timeout at frame {target}")
                    time.sleep(0.02)
                if args.stop_on_hit:
                    reply = c.cmd("block_watch_get")
                    if any(s["hit_count"] for s in reply.get("slots", [])):
                        hit_at = c.frame()
                        break
            if hit_at is not None:
                break
        c.cmd("set_controller p1=none")
        print(f"stopped at {c.frame()}" + (" (hit)" if hit_at else ""), flush=True)

        c.cmd("freeze_now")
        reply = c.cmd("block_watch_get")
        events = []
        for slot in reply.get("slots", []):
            for e in slot["events"]:
                events.append((slot["pc24"], e))
        if not events:
            print("no watched block fired")
            return 1
        # Slots as they are at the freeze; an event also carries the same
        # fields, but the record pointers are what identify the pair.
        seen = set()
        for pc, e in sorted(events, key=lambda pe: (int(pe[1]["frame"]), pe[0])):
            x = int(e["X"], 16)
            y = int(e["Y"], 16)
            db = int(e["DB"], 16)
            d = int(e["D"], 16)
            print(f"{pc} f={e['frame']} A={e['A']} X=${x:04x} Y=${y:04x} "
                  f"D=${d:04x} DB=${db:02x} PB={e['PB']}")
            for label, ptr in (("X", x), ("Y", y)):
                box = reader.record(db, ptr)
                if box is not None:
                    print(f"   {label} record ${ptr:04x}: half={box[0]}x{box[1]}")
            if pc not in ("0x8288da", "0x828901") or (db, d) in seen:
                continue
            seen.add((db, d))
            try:
                raw = c.read(d, 0x50)
            except Exception:
                continue
            fields = slot_fields(raw)
            print("   target slot:", json.dumps(fields))
            row = reader.row(db, fields["row"])
            if row is not None:
                print(f"   damage row ${fields['row']:04x}:",
                      " ".join(f"{b:02x}" for b in row[:16]))
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
