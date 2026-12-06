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

  # inject a species 64 px right of the player and shoot it (no take needed)
  python3 tools/oracle/probe_hit_geometry.py \
      --save ../DemonsCrestSNESRecomp/build/saves/save0.sav \
      --inject 0x63 --hold right+y --frames 120

The plan segments are `<frames>:<controller>`; the controller names are the
debug server's (`right+b`, `left+a`, `none`, ...).  `--stop-on-hit` (default)
freezes as soon as any watched block fires, then dumps the live slots so the
target's +$2E/+$36 can be read at the hit rather than later.  `--watch-offsets`
defaults to slot 0's `+$28/+$2A/+$2E/+$36` and state; that is the slot the
injector uses, and the values are captured at the hit block itself.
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

    def words(self, bank: int, addr: int) -> tuple[int, int] | None:
        """The first two 16-bit words at a bank-$81 pointer, raw."""
        if bank != 0x81 or not 0x8000 <= addr < 0x10000:
            return None
        off = rom_offset(bank, addr)
        return (int.from_bytes(self.data[off:off + 2], "little"),
                int.from_bytes(self.data[off + 2:off + 4], "little"))

    def record(self, bank: int, addr: int) -> tuple[int, int] | None:
        """The pointer as a [half_w, half_h] box, or None when it does not
        look like one (the hit probe still prints the raw words)."""
        pair = self.words(bank, addr)
        if pair is None:
            return None
        if 1 <= pair[0] <= 64 and 1 <= pair[1] <= 64:
            return pair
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


def _fx(value: float) -> bytes:
    n = int(round(value * 256.0)) & 0xFFFFFF
    return bytes([n & 0xFF, (n >> 8) & 0xFF, (n >> 16) & 0xFF])


def inject_record(c, species: int, x: float, y: float, flags: int) -> None:
    """Write a minimal record into slot 0; bit 0 makes the guest run its init.

    Same mechanism as ``capture_species.py``: useful for species whose ROM
    init is easy to reach but whose normal spawn is far from a save.
    """
    rec = bytearray(0x50)
    rec[0x00] = (flags & 0xFF) | 0x01
    rec[0x02] = species & 0xFF
    rec[0x0A] = 0x30
    rec[0x26] = 0x40
    rec[0x30:0x33] = _fx(x)
    rec[0x33:0x36] = _fx(y)
    rec[0x37] = 0x1F
    c.cmd(f"write_ram 1080 {rec.hex()}")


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
    ap.add_argument("--inject", default="",
                    help="species id to inject into slot 0 (hex or decimal)")
    ap.add_argument("--inject-flags", default="0x80",
                    help="flags byte for the injected record (default 0x80)")
    ap.add_argument("--inject-dx", type=float, default=64.0,
                    help="inject this many pixels right of the player")
    ap.add_argument("--inject-dy", type=float, default=0.0,
                    help="inject this many pixels above the player (negative "
                         "is below)")
    ap.add_argument("--settle", type=int, default=20,
                    help="frames to let the injected init run")
    ap.add_argument("--watch-offsets", default="10a8,10a9,10aa,10ab,10ae,"
                    "10af,10b6,1085",
                    help="comma-separated WRAM offsets captured at every "
                         "watched block (default: slot 0 +$28/+$2A/+$2E/+$36"
                         " and state)")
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
        if args.inject:
            species = int(str(args.inject), 0)
            flags = int(str(args.inject_flags), 0)
            raw = c.read(0x1030, 6)
            px = (raw[0] | raw[1] << 8 | raw[2] << 16) / 256.0
            py = (raw[3] | raw[4] << 8 | raw[5] << 16) / 256.0
            inject_record(c, species, px + args.inject_dx,
                          py + args.inject_dy, flags)
            T.run_to_patient(c, c.frame() + args.settle, timeout=args.timeout)
            print(f"injected ${species:02x} at "
                  f"({px + args.inject_dx:.1f}, {py + args.inject_dy:.1f})",
                  flush=True)
            print("  slot 0:", json.dumps(slot_fields(c.read(0x1080, 0x50))),
                  flush=True)
        offsets = ",".join(o.strip() for o in args.watch_offsets.split(",")
                           if o.strip())
        for pc in WATCHES:
            c.cmd(f"block_watch_arm {pc:x} {offsets} 120")
        print(f"start {start} (arms: "
              f"{', '.join(f'{pc:06x}' for pc in WATCHES)}; "
              f"offsets: {offsets})", flush=True)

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
                  f"D=${d:04x} DB=${db:02x} PB={e['PB']} vals={e.get('vals')}")
            for label, ptr in (("X", x), ("Y", y)):
                pair = reader.words(db, ptr)
                box = reader.record(db, ptr)
                if pair is not None:
                    tag = "valid" if box else "NOT a box"
                    print(f"   {label} ${ptr:04x}: raw={pair[0]},{pair[1]} "
                          f"({tag})")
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
