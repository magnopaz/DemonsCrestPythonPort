# Bouncing skull-ball (`$79`) and its `$7A` shards

Species `$79` (`35` room records in 6 areas: **9** (5: 489,124 · 920,78 ·
958,130 · 1366,91 · 1454,161), **14/50/51** (2 each, shared position 1227,249
and 1359,259), **19** (7), **30** (17)). Flags `$80/$81/$82/$83/$85`: bit 0
selects the launch direction and velocity table, bit 1 (`$82/$83`) skips the
16-frame player probe, bit 2 (`$85`) widens the probe from 52 to 256 px.

All addresses bank `$83`, tables bank `$81` (the `$7D`/`$65` data bank).

## Entry points

| entry | address | contents |
|---|---|---|
| init | `$83:DF75` | `$37=$1B`, `$38=3`, `$39=initial pixel y`, `$0A=$30`, `$0B=1`, `$26=$0010`, `$22=0`, `$3B=$10`, `$3E=$10`, `$28=$E9E8` (5x12 box), `$2E=$E9F2` (all-zero damage row), anim `$0A` reset, `$809E7F` face+mirror, `$3F=$09&3` |
| update | `$83:E09B` | preamble (below) + `jmp ($E091,X)` |
| state table | `$E091` | `E0C5 E114 E258 E281 E2C3` = states 0, 2, 4, 6, 8 |
| secondary | `$83:DFF9` | anim tick, `$82873D`, `$82880F` hit scan, hit reaction (below) |
| aux | `$83:DFD3` | `$8287E9` sound only |
| shard init | `$83:E318` | `$7A` (three children spawned by the hit reaction) |

`$79` has **no contact damage** (row `$81:E9F2` is ten zeros) and its HP (`$36`)
is never written by init (default 1); the fireball never subtracts anything,
but `$82880F` still returns carry=1 and A = attacker `$2E` (fireball 1), so the
hit reaction runs.

## Update preamble `$83:E09B`

- If `$3E != 0`: decrement; at 0: `$809E7F` (face the player + `$0A` bit 6
  mirror), `$3F = $09 & 3`, `$3E = 0x10`, and unless `$03 == 2` call
  `$E15D` (the probe).
- If `$49 != 0` (hit-stun freeze) return to the caller (the state handler is
  skipped; the secondary still runs `$E1E2`, see below).
- Dispatch on `$05` (0, 2, 4, 6, 8).

## Probe `$E15D` and launch `$E18A`

- Save current `$34` (pixel y), write `$34 = $39 - 0x0C` (the saved anchor
  minus 12 px), pick record `$EA05` (256x80) when `$03 & 4` else `$EA01`
  (52x80), call `$809CA4`. On carry clear (inside) `jsr $E18A`; restore `$34`.
- `$E18A`: `$20 = $0080` (vx), `$22 = $0102` (vy), `$26 = 6` (ay),
  `$39 = $34` (the shifted anchor: each successful probe lifts the anchor
  12 px), `$3E = 0`; horizontal `$09` bits: bit 0x40 of `$0A` -> right (1) or
  left (2); `$03 & 1` -> `$43=1`, vertical bit 4 and anim 6; else `$43=0`,
  vertical bit 8 and anim `$0A`; state 4.
- Also called from the hit reaction at `$E06D` when state < 4 (there `$34`
  is the current y, so the anchor becomes the current pixel y).

## States

- **0 `E0C5`** — rising. If `$3C` (rest flag) set: dec `$3B`; at 0 `$3B=8`,
  `$3C=0`, `$43=0`, `$26=8`, `$22=0`, state 2, anim 6. Else: if high byte of
  `$22` != 0 then `inc $43`, `$26=8`; `y -= vy` (`$808C99`); `$43==0` ->
  `vy += ay` (`$808B9C`) else `vy -= ay` (`$808BA7`); `vy==0` -> `$3C=1`.
- **2 `E114`** — falling: mirror with `y += vy` (`$808C95`); rest `$3B=0x10`,
  `$3C=0`, `$43=0`, `$26=8`, `$22=0`, state 0, anim `$0A`.
- **4 `E258`** — decelerating arc: move y by `$09` bits 4/8, x by bits 1/2
  (`$808C8B/$808C77`), `vy -= ay`; at `vy == 0` toggle `$09 ^= 0x0C`,
  `anim ^= 0x0C`, state 6.
- **6 `E281`** — accelerating return: move bits, `vy += ay`; compare `$39`
  (anchor pixel word) with current `$34` word: `$43==0` returns while
  `$39 >= $34`; `$43!=0` returns while `$39 < $34`; otherwise toggle
  `$43 ^= 1`, state 4, `vy = table[$43*2]` from `$81:E9EC` (`$03&1==0`) or
  `$81:E9EE` (`$03&1==1`): `E9EC = [0x0180, 0x0144]`, `E9EE = [0x0144,
  0x0180]`.
- **8 `E2C3`** — post-hit fall: move bits; `$43!=0` -> `vy += ay`, else
  `vy -= ay`; dec `$3B`; at 0 `$3B=0x18`, `$43 ^= 1`, and when the new `$43`
  is 1 flip `$09 ^= 0x0C` and `anim ^= 0x04`.

## Hit reaction (`$83:DFF9` secondary)

The hit scan `$82880F` returns C=1 and A = attacker `$2E`. Steps:

1. `flags & 4` -> ignore.
2. `$38 == 0` -> aux sound only, return.
3. `$809E63` face the player (no `$0A` mirror); if `($09 & 3) != $3F`:
   `$09 ^= 3`, anim 0, `jsr $E2FA` (three shards), sound, return. (The
   player crossed sides since the last 16-frame probe.)
4. Ordinary hit (`A & $0C02 == 0`): sound `$2E`; at `$E05F`: if `$49 == 0`:
   `$49=1`, if state < 4 `jsr $E18A`, save `$3D=$09`, `$45=$0D`; then
   `anim = ($38+1)<<1` (= 8), `$20=0x0250`, `$24=0x0021`, `$09 = $3F ^ 3`,
   and run `$E1E2` immediately.
5. Strong hit (`A & $0C02 != 0`): unless `A & 2`, `inc $48`; `$49=1`,
   `$38=0`, `$3E=0`, `$36=1`, sound `$14`, `jsr $E2FA` (shards with `$38 =
   2,1,0`), `jsr $E224`: `$26=0x2A`, `$22=0x3FF`, `$20=0x100`, state 8,
   anim 0, `$09 = ($09&3)|4`, `$3D=$09`, `$3B=0x18`, `$43=0`, `$45=4`;
   then the same `$E078/$E1CD` tail: `anim=($38+1)<<1` = 2, `$20=0x250`,
   `$24=0x0021`, `$09 = $3F ^ 3`.

`$E1E2` (per frame while `$49 != 0`, called from the secondary after the
`$E083` tail): if `$20 >= 0` move x by `$808C77` and `$20 -= $24`; once
`$20 < 0` wait for the animation cursor `$0F == 4` with `$0E == 1`, then
restore `$09 = $3D`, `$49 = 0`, `anim = $45`, `$20 = 0x0080` (and when
`$48 != 0` call aux sound).

## `$7A` shards (`$83:E2FA` + init `$E318` + update `$E373`)

Three children with `$38 = 2, 1, 0`, `$09` copied from the parent, `$0A`
body flags copied by `$82877B`, pixel position = parent's pixel position
(fraction cleared). Init reads `$81` tables indexed by `$38 * 2`:

| `$38` | `vx` `EA0F` | `vy` `EA15` | y offset `EA1B` | x offset `EA21` | anim `EA09` |
|---|---|---|---|---|---|
| 0 | `0x00C0` | `0x0400` | +12 | 0 | `0x0C` |
| 1 | `0x010F` | `0x02D4` | -8 | 8 | `0x0E` |
| 2 | `0x0180` | `0x0200` | -12 | 4 | `0x10` |

`y_fx = parent_y_pixel - yoff`, `x_fx = parent_x_pixel ± xoff` (+ when `$0A`
bit 6 is set, i.e. facing right), `$26=0x40`; when `$38 == 0` `$0B=2`.

Update `$E373`: `$808D03` (`vy -= 0x40`, clamp at `-0x600`, `y -= vy`),
`$808C77` (x per `$09` low bits), anim tick. `$7A` is not hit by the
fireball hit scan (its secondary only calls `$82873D`) and has no contact
damage row; aux `$E36E` is `jmp $828777` (despawn).

## Implementação (2026-12-20)

`dcpy/object.py`: bloco `Species $79` — `_spawn_spike` (init), `_spike_update`
+ `_spike_state0/2/4/6/8`, `_spike_probe`, `_spike_launch`, `_spike_face`,
`_spike_move_x/_y`, `_spike_on_hit` (secondary hit reaction), `_spike_knock_step`
(`$E1E2`), `_spike_spawn_shards` and `_spike_shard_update` (`$7A`); fields
novos no `Object` (`spike_ay`, `spike_ax`, `spike_anchor`, `spike_saved_dir`,
`spike_saved_anim`, `spike_hits`, `spike_pause`). `objects_init` aceita
`player` opcional (`game.py` passa `game.player`) para o `$809E7F` do init;
dispatch por espécie em `objects_init`/`objects_update`; contacto ignorado
para `$79/$7A`; `$79` acertável em qualquer estado e o tiro chama
`_spike_on_hit(flags=1)` (o `$2E` do fireball é 1).

`SPECIES_KIND_MAP[0x79] = "enemy"`; retipados 35 registos (áreas 9, 14, 19,
30, 50, 51). `tools/check_skull79.py` (unidade + runtime área 9) na regressão.

Aproximações documentadas: `$E1E2` usa espera fixa de 4 frames
(`SPIKE_RESTORE_WAIT`) em vez do cursor `$0F/$0E` da script de animação (sem
arte/scripts de `$79`); os `$7A` são removidos por tempo (600 frames) ou
bounds, já que o aux `$828777` não tem equivalente de viewport no port; sons,
clarões e partículas não são simulados; o ramo forte (`A & $0C02`) existe em
código mas o fireball do jogador leva sempre `$2E=1`, por isso só é exercido
em unidade.
