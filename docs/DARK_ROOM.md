# Area 7 — the darkened catacombs and the $05 flame

*Measured 2026-12-06 from the complete stage-II take
`rec_stage2_trace/..._darkened-catacombs_to_..._pit-of-ovununu` and the new
`level2/rec_20261206_205800` water take. The new recording does **not** reach
area 7: its second attempt enters area 5 at g23501 and ends there at g24992.
The dark-room numbers therefore come from the earlier full route; the new take
is the water-crest evidence.*

## 1. Water route (new `level2` take)

`tools/oracle/scan_take.py` and a task probe (`$1000..$10FF` sampled every 10
frames) measure:

| frames | what |
|---|---|
| 5981 | area 5 (reservoir) entered |
| 6670 | one enemy hit: `$1062` 20 → 19, player state 14 (hurt) |
| 7040–8480 | `$1045` underwater flag is 1; HP stays 19/20 (no water damage) |
| 7320 | HP back to 20 (pickup), still underwater |
| 10081 | area 5 → area 9 (boneyard), first path complete |
| 19621 | back to the map; 20001 area 4 again |
| 20621/21021 | map open/close, still area 4 |
| 23501 | area 5 again on the second attempt; take ends at 24992 in area 5 |

The submerged stretch is 1440 frames (~24 s) with the water physics and the
Water form; HP only changes from the enemy hit and the heal. `docs/water_crest.png`
is the oracle frame at g7800: Firebrand in the blue Water form, mid-reservoir.
The port already has the recovered constants (`$1022 = 0x02CE`,
`$1026 = 0x002A`, terminal `0x0300`, walk `0x0100`) and free vertical swimming
only for `CREST_WATER` / `CREST_ULTIMATE`; the take is the first end-to-end
confirmation of that slice.

**HP address correction:** player HP is `$1062`, not `$0062`. `$0062` read 0
through every take and made `scan_take.py` report a dead player. The tool now
reads the player task and the CSV's `hp` column is real.

`tools/check_water_crest.py` (in the regression) guards this slice directly:
300 idle frames in Water form leave HP untouched, up input lifts at `0x180`
fixed, and the same input cannot swim in the base form.

## 2. The dark room

Area 7 entry is g11080. The ROM darkens it with subtractive colour math, not a
black BG2 layer:

```
g11100  inidisp $09  cgadsub $83  fixed $0000
g11720  inidisp $0F  cgadsub $83  fixed $0021   (ramp starts)
g11940  inidisp $0F  cgadsub $83  fixed $01EF   (max)
g12860  ...                       fixed $016B   (lights back on, ramp down)
g12920  ...                       fixed $0000
```

The fixed colour steps by `0x21` every 20 frames: 495/300 ≈ 1.65 per frame,
i.e. 300 frames from bright to full dark. `$1D53` is the live count of species
`$05` flames:

| g | `$1D53` | fixed |
|---|---|---|
| 11100–11560 | 2–5 | 0 |
| 11720 | 0 | ramp up |
| 11940 | 0 | `$1EF` |
| 11960–12080 | 1 | ramp down / flash |
| 12220–12380 | 2→1 | ramp up again |
| 12860–12920 | 1 | ramp down to 0 |

`$05` init `$82:91DD` raises `$1D53`, sets flags `$50`, HP 1, `$38 = 0xA4`;
its update `$82:9241` expires it and jumps to the generic free path, which
lowers the count. The two placed records in `room_area7.json` are at
`(120,136)` and `(184,136)` — the two braziers. The take's live flags become
`$52`; the room starts bright and darkens after the flames expire.

## 3. Bat and ghost

The `dark_place` take (`rec_20261206_232307`, with frames + save state) shows
the switch directly. The live pool at frames 0–800 (g22598–23398) has:

* two `$05` flames at (120,128)/(184,128), fixed colour 0; `$1D` ghost at
  (254,349) in the pool;
* when those flames expire, fixed ramps to `$1EF`; the two `$73` bats at the
  ceiling `(328,24)`/`(357,24)` go to state 2 and drop; the `$1D` ghost's
  flags go 0 (hidden);
* a fire shot creates a new cluster of `$05` flames at the ceiling
  (`408,100`, `383,94`, `433,94`…), fixed drops back to 0, the ghost returns
  at `(254,349)`/`(569,234)` and starts state 2; the bats hide again.

The frames agree: dark frames show the red/purple bats; the bright brazier
frames show the white ghost. The white puffs around the player after a spell
are `$04` children.

So the measured rule is **dark -> bats, light -> ghost**, as in the user note.

## 4. What the port implements now

* **`$05` flame, measured exactly:** init `$82:91DD` sets `$38 = 0xA4`
  (164 frames; the port used 240 until the live capture measured it) and
  `$1D53++`; expiry decrements the count.  The player fireball handler
  (`$82:E4A3`) reads the terrain attribute at the projectile (`$809481` ->
  `$94D3` -> `$0016`): attribute `$1C` (brazier cells) spawns a plain
  variant-0 flame, while `$1D` (ceiling emitter cells) spawns a variant-1
  parent with `$3A = 0x20` that drops four embers every 8 frames (updates
  8/16/24/32) at the `$CAE7` offsets `(-25,-6)`, `(+25,-6)`, `(-9,+7)`,
  `(+9,+7)` (`objects_fire_shot_lights`/`objects_light_from_fire`).  The
  shot is not consumed.
* **`$1D` ghost** (`_ghost_update`, ROM `$82:BD25`, six states 0/2/4/6/8/10):
  starts hidden in state 0; wakes when light > 0 and the player is inside
  120×112; state 2 plays anim 0 (`$7F:03C4`, 78 frames) and at the loop
  point rescans the nearest `$05` flame (`|dx|+|dy|`); acquires it with
  `$809D8E`/`$809EE3` row `$7E` (max 0.75 px/f); turns through state 10
  (`$7F:0418`, 64 updates, mirror flips on update 40); state 4 chases and
  within `|dx|+|dy| < 12` enters state 6, which plays anim 4 (`$7F:03EC`,
  60 updates), extinguishes the flame on update 30, rescans the next one on
  update 60 and otherwise vanishes through state 8 (`$7F:0406`, 62 updates)
  when none remains.
* **`$73` bat** (`_bat_update`, ROM `$83:DD06`, states 0/2/4/6/8): perches
  visible in state 0; wakes only in the dark (`$1D51 == 0`), inside the
  `$81:E9D4` 96×80 box (plus the player half extents) and from a direction
  code with bit `$10` clear; state 2 flies on `$809EE3` row 0, re-aims by one
  32-way step every 4 frames, starts the 8-frame turn animation when facing
  flips, rolls the RNG every 15 re-aims for a 30-frame dash (`$45`), and
  latches into state 8 on hitbox contact (`$81:E9C1` 7×9); state 8 follows
  the player at the measured offsets (`±5/-7`, wall cling `±9/-4`), bites
  immediately and every 60 frames for 140 frames; light sends it to state 4
  (retreat up, 60-frame re-engage); collisions/stun use state 6 (60 frames)
  and return to the perch.
* **`dcpy/game.py`:** `game.darkness` ramps at 1/300 per frame toward 0 with
  a live `$05` flame and toward 1 with none; area 7 (or `DC_DARK_ROOM=1`)
  only.  `dcpy/render.py` draws the world overlay (48% black, the ROM `$1EF`)
  and draws the baked `$05`/`$1D`/`$73` sheets per state; placeholders remain
  only as a fallback when the sheets are absent.
* **Art and capture:** `tools/oracle/capture_live_species.py` resumes a
  save state, optionally replays a take log from the resume frame, and dumps
  camera-anchored OAM/CGRAM/VRAM frames (WRAM camera `$00C0/$00C4` makes the
  anchor independent of the player pose).  `tools/dc_extract/bake_dark_room.py`
  normalises orientation (`$0A` mirror), deduplicates per state/cursor and
  writes `enemy_05_*`, `enemy_1d_*`, `enemy_73_*` + `species_anim.json`
  entries (`captures/dark_room` is a local oracle-derived dump; see §5).
* **Checkers:** `tools/check_dark_room.py` (lifetime 164, `$1C`/`$1D`
  fireball-tile triggers and ember cluster, 300-frame ramp, runtime lights)
  and `tools/check_dark_enemies.py`
  (unit ghost wake/scan/chase/absorb/vanish + bat perch/wake/fly/retreat/
  re-engage/stun/latch; runtime trace states) are in `run_regression.py`.

The screenshots in `docs/dark_room_bright.png` / `dark_room_dark.png` are the
port's area-7 frames at g200 and g600 (two flames lit, then darkness).

## 5. Still open

* `$1D`/`$73` animation-sheet state mapping is complete for captured states;
  bat states 4/6/8 reuse the flight/perched poses and ghost state 6 reuses the
  appears poses (no capture of those frames yet).  Ghost turn poses beyond the
  first on-screen frame are clipped offscreen in the live take, so state 10
  currently falls back to the shared full-body pose.  The timing values now
  come from the room's WRAM animation scripts: anim 0 = 78 frames, anim 4 = 60 (kill 30,
  rescan 60), anim 8 = 62, anim 10 = 64 (flip 40).
* `captures/dark_room` is a local oracle-derived dump (like `species_top`):
  regenerate it with `capture_live_species.py` and `bake_dark_room.py` when
  running `tools/build_assets.sh` from scratch.
* The bat's movement collision uses a solid-tile point probe in place of the
  ROM's `$808C31`/`$808BED` helpers (bat box `$81:E9BD` = 6×7).
