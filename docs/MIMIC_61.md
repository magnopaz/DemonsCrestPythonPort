# Mimic (`$61`) — state machines and animation (2026-12-15)

The mimic is a player-shaped enemy (10 room records across areas 6 and 31).
The ROM code is in bank `$83`:

- init `$83:9BD3`: `$2E = $DB7E`, `$0B = 2`, `$37 = $1E`, `$08 = $0D38`,
  `$0A = $30`, `$36 = 2` (HP), `$07 = 1`, `$38 = 0`, `$3B = $03` (room
  variant), animation 0 reset (`$80F81D`).
- update `$83:9BFF`: dispatch on `$05` (table `$9C0D`), then `$9D17`
  computes the current frame contact box pointer `$28`, then `$82873D`.
- secondary `$83:9D3F`: contact attack probe `$80A0F4` (current frame
  4-byte box from `$28`), hit/invulnerability bookkeeping `$828A33`, then
  `$80F83D` ticks the animation script every frame.
- aux `$83:9D6F` (state `$3A`: 0/2/4/6) is not used by the attack slice.

## State 0 — disguised / trigger

`$28 = $DB62`; `$809E7F` mirrors to the player. If alert `$3C` is set it
skips the probe/cooldown and chooses the next attack from `$3B`:

| `$3B` | action |
|---|---|
| 2 | state 2 |
| 4 | `$3B = 2`, state 4 |
| other (6) | `$3B = 2`, RNG `$BC904B & 7` -> `$DB8D` -> state 2/4 |

Otherwise `$38` counts down (`0` when probing); the probe calls `$809CA4`
with record `$81:DB5E` (64×64) after temporarily setting object `y -= 15`
(`$9C4D..$9C61`). On a hit `$05 = $03` (record variant 2/4/6).

## State 2 — attack stream 6/8 (`$9C6C`)

Substate `$06` table `$9C71` -> `$9C79/$9C8A/$9CAD/$9CC1`:

- sub 0: `$06=2`, reset animation 6 (`$80F81D`), sound `$34`.
- sub 2: wait for animation cursor `$0F == 0x0C` (15 ticks of the area-6
  animation-6 script: durations 4+1+4+1+4+1 before the `00 06` jump into
  offset `$0C`). Then:
  - if `$3C` alert: clear it and `$39 = 8`;
  - else: `$39 = 1`, `$00 |= $20`, `$2C = 0x3C`;
  - `$06 = 4`.
- sub 4: dec `$39`; at zero `$06=6`, reset animation 8, `$39 = 0x13`.
- sub 6: dec `$39`; at zero reset animation 0, `$05=0`, `$06=0`,
  `$38 = 0x3C`.

## State 4 — attack stream 2/4 (`$9CD5`)

Substate `$06` table `$9CDA` -> `$9CE0/$9CEF/$9D00`:

- sub 0: `$06=2`, reset animation 2, `$39 = 0x26`.
- sub 2: dec `$39`; at zero `$06=4`, reset animation 4, `$39 = 0x17`.
- sub 4: dec `$39`; at zero clear `$3C` and jump to the shared finish
  (`$9CC5`: animation 0, `$05=0`, `$06=0`, `$38=0x3C`).

Total state-4 air/timers after sub 0: `0x26 + 0x17 = 61` updates.

## State 6 — random selector (`$9D0A`)

One RNG draw: `$BC904B & 7` indexes `$81:DB8D = (2,4,4,2,4,2,4,2)` and
writes `$05`; the next frame enters state 2/4 sub 0.

## Animation (`$80F81D`/`$80F83D`)

The area-6 scripts (from `captures/rooms/save6b/wram.bin`, selected by
`$0D38 = 0x0E`) are `[duration][frame]` pairs; duration `0x80 | n` is `n`
frames with no sprite, and duration `0` with second byte `n` jumps to byte
offset `n*2`:

| anim id | entries (durations) | loop/jump |
|---|---|---|
| 0 | 4,1,4,1,4,1,4,1 | offset 0 |
| 2 | 6,4,2,2,2,6,8,10 | offset 0 |
| 4 | 6,6,6,6 | offset 0 |
| 6 | 4,1,4,1,4,1 then 4,1,4,1,4,1 | jump to offset `$0C` |
| 8 | 6,1,6,1,6 | offset 0 |

`$9D17` selects the current frame contact-box pointer from `$81:DBA7` and
`$81:DB62` using `$0D` (animation id) and `$0F >> 1`. The port keeps the
animation timing in `o.anim_id/o.anim_subtimer/o.anim_cursor`, resets
`o.anim_phase` for rendering, and draws the player clips by animation id
(0 idle, 2 jump, 4 fall, 6 attack, 8 flying).

## Port mapping (`dcpy/object.py`)

| ROM | port |
|---|---|
| `$05` | `o.state` |
| `$06` | `o.substate` |
| `$38` cooldown | `o.hops` |
| `$39` timer | `o.burst` |
| `$3B` variant | `o.phase` |
| `$3C` alert | `o.spit_cd` |
| `$00` bit 5 / `$2C` | `o.attack_flag` / `o.attack_timer` |
| `$0D/$0E/$0F` | `o.anim_id` / `o.anim_subtimer` / `o.anim_cursor` |

Covered by `tools/check_mimic.py` (unit timings/flags/alert/state6/cooldown
and area-6 runtime). Still open: the exact per-frame contact box probe
`$80A0F4`/`$A10F` (the port currently uses the generic 14×18 enemy contact
tail).
