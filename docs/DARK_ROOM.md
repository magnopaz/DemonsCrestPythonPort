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

* `dcpy/object.py`: `LIGHT_SPECIES = 0x05`, `_spawn_light`, `_light_update`
  (240-frame slice), `_count_lights`, `objects_relight` (fireball at a brazier
  respawns its flame and consumes the shot) and `objects_light_from_fire` (a
  fire shot in the dark room creates a short-lived light at the player).
* `dcpy/game.py`: `game.darkness` ramps at 1/300 per frame toward 0 with a
  live `$05` flame and toward 1 with none; area 7 (or `DC_DARK_ROOM=1`) only.
* `dcpy/render.py`: a world overlay up to 48% black (the ROM's `$1EF` fixed
  colour is 15/31 per channel), drawn before the HUD; the flame, ghost and bat
  are small placeholder silhouettes until their OAM sheets are baked.
* `dcpy/object.py`: `$1D`/`$73` respawn from the room records on the measured
  light/dark side, chase the player and deal contact damage; the full ROM
  state machines are still pending.
* `tools/check_dark_room.py` and `tools/check_dark_enemies.py` (both in
  `run_regression.py`): flame lifetime/relight/ramp, and the ghost/bat
  visibility switch + contact.

The screenshots in `docs/dark_room_bright.png` / `dark_room_dark.png` are the
port's area-7 frames at g200 and g600 (two flames lit, then darkness).

## 5. Still to measure

* The exact ROM trigger that lights a brazier with fire (the port uses a
  fireball box against the `$05` record).
* The `$05` child offsets `$CAE7` (the ROM spawns up to four embers) and the
  authentic sprite sheet.
* The `$1D`/`$73` ROM state machines (`$82:BD25`, `$83:DD06`) and their real
  animations; the port currently keeps the measured side, chase and contact.
