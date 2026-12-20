# Zombie / ghoul (`$7D`) — state machine notes (2026-12-18)

Species `$7D` is the hunched brown undead creature of the catacombs ("zombie").
It is placed **16 times in 3 areas**: areas **6** (4 records: 164,476 · 180,356 ·
186,195 · 454,659) and **7** (4 records: 397,420 · 628,420 · 701,325 · 855,419)
with record flags `$80`, plus **area 41** (8 records) with flags `$FF`. No art
sheet yet (`species_anim` has no entry); this doc is the analysis that starts
the F1 port (`$7D` is the first of the 4 stage-II species still `unknown`).

All addresses are bank `$83`. Disassembly produced with
`DemonsCrestSNESRecomp/tools/disasm_range.py 83:E380 E6A0 --m 0` (init decodes
with M=16; handlers re-establish M=8 with `sep #$20`/`sep #$30`).

## Entry points (census)

| | address | note |
|---|---|---|
| init | `$83:E380` | splits on record subtype `$03 == $7F` |
| update | `$83:E43A` | `jsl $80F83D`, then `ldx $05; jmp ($E42E,X)` |
| state table | `$83:E42E` | `E4B4 E584 E5DA E56C E53B E629` = states 0, 2, 4, 6, 8, 10 |
| aux | `$83:E3FA` | `$82880F`/`$809C49`/`$82873D`; decrements `$0E51` when `$00 == 0` |
| other RTL | `$83:E41C` | `dec $0E51; $38 = $28; jsl $8287E9` (callers unknown) |

`$03` is the record flags byte (same convention as the other species; e.g.
`docs/PIT_BOSS.md §...`). The `$03 == $7F` branch is therefore the **area-41
`$FF` records if the loader stores `flags & $7F`** — unverified; areas 6/7
(`$80`) take the normal variant either way (0 or `$80` is not `$7F`).

## Init `$83:E380`

Variant A (normal, areas 6/7):

- `inc $0E51` (global live-zombie counter; aux decrements it when `$00 == 0`).
- `$36 = 2` (HP), `inc $07`.
- `$09 = 2` if `$03 == 0` else `1` (dir/facing word), `$0A = $0020`, `$26 = $0040`,
  `$20 = $001A`.
- `$008D == $52` (area 41): `$07 = 4`, `$36 = 6` — area 41 zombies have 6 HP.
- `$08 = $0D4A` (animation script pointer), `$37 = $1F` (contact/damage row).
- contact/hitbox pointers `$2A = $EA2F`, `$28 = $EA27`, `$2E = $EA51`.
- `inc $0B`; `$05 = 0`; `jsl $80F81D` with A=0 (animation 0 reset);
  `jsl $809B53`.

Variant B (`$03 == $7F`):

- `$0B = 2`, `$08 = $0D49`, `$0A = $20`, animation 0 reset,
  `jsl $809E7F`, RTL.

## Update `$83:E43A`

```
ldx $03; cpx #$7F; beq E44B        ; variant B only
jsl $80F83D                        ; animation tick
ldx $05; jmp ($E42E,X)             ; states 0..10
```

Variant B (`$E44B`, area 41): `lda $0E51; cmp #4; bcs rtl` (never more than 4
live), then probe box `$EA33` through `$809CA4` (`$38` latch), anim tick, sound
`$75` at `$0E==1/$0F==8`, and at `$0E==1/$0F==$18` allocates another `$7D`
with `$82877B` (species `$7D`, `x = own x + $EA64[$09&2]`, `y += 1`) — the
spawner of area 41. Same sprite family as variant A but this branch does not
run the state table.

## State handlers

### 0 `$83:E4B4` — walking shamble

- `ldx $0F; cpx $40; bne E4F3`: `$40` is the last animation cursor value seen,
  so every frame with a new animation frame goes through `E4F3`, which
  mirrors `$09 ^= 3` around the two `$808C77` calls, loads word `$EA47[$40]`
  into `$20` when `$00E5 != 0`, calls `$808CBF`/`$808BED`, and on carry joins
  `E531`: `$39 = 8; inc $3F; jsr $E682`.
- When the cursor is `$40` and equals `8` with frame `$0E == 1`:
  `inc $38; ldx $38; cpx #4`
  - `$38 == 4`: `jsr $E676` (random switch — see below) and return.
  - else `jsl $BC904B`; `cmp $EA37,X; bcs rtl`; `stz $38`; `$3B = $09`;
    `jsl $809E63` ("which side is the player on" compare); if the answer equals
    `$3B` → `jsr $E650` (proximity/attack roll), else flip `$09 = $3B` and
    `bra E531` (`$39 = 8; inc $3F; jsr $E682`).
- Any other cursor: return.

### 2 `$83:E584` — wake / turn wind-up

- Waits for animation `$0E == 1`, `$0F == 4`.
- If `$39 == $0A`: `jsr $E5A3` (attack gate) and return.
- Else: `$05 = $39` (the next state chosen by `$E682`/`$E531`: 6 or 8) and
  animation reset (`$80F81D`).

### 4 `$83:E5DA` — attack (13-frame timer)

- If `$3E == 0`: `dec $3D`; when it hits 0 → `inc $3E` and fall through, else
  skip to the animation check at `E619`.
- With `$3E != 0`: `lda #$7E; jsl $82877B` (allocator, species `$7E`); on
  success store `$3C` into `X+$3C` (child field), `Y = $09 & 2`, add
  `$EA43,Y` to `X+$31`, `X+$34 -= 8`, `stz $3E`, `lda #$29; jsl $80BD57`.
- Animation check: if `$0E == 1` and `$0F != 0` → `jsr $E645` (→ state 10).

### 6 `$83:E56C` — recovery countdown

- `dec $3D`; at zero: if `$3F != 0` → `$05 = 8` + animation reset, else
  `jsr $E5A3` (attack gate) and return.

### 8 `$83:E53B` — turn around

- Waits for animation `$0E == 1`, `$0F == 6`. Then `stz $3F`,
  `$0A ^= $0040`, `$09 ^= 3`, `$05 = 0`, animation reset, `$28 = $EA27`,
  `jsl $808BED`.

### 10 `$83:E629` — short idle

- Waits for animation `$0E == 1`, `$0F == 0`; then `$05 = 0`, animation reset,
  `$28 = $EA27`, `jsl $808BED`.

## Helpers

| helper | callers here | known from other ports |
|---|---|---|
| `$80F81D` / `$80F83D` | everywhere | animation reset / tick (existing port helpers) |
| `$809CA4` | state 0, 4, B | solid-box probe against the player; `Y` = 4-byte record pointer |
| `$809D8E` | `$E5A3`, `$E650` | 32-way direction code to the player (`_dark_dir_velocity`) |
| `$809E63` | state 0 | returns side/flag to compare with `$09` (`$3B`) |
| `$809E7F` | init B | mirror to player (MIMIC/BELTH use it) |
| `$809B53` | init A | unknown — decode next |
| `$82880F` / `$809C49` | aux | contact damage / hit bookkeeping (`docs/COMBAT_HIT.md`) |
| `$82873D` | update aux | generic object tick (`docs/COMBAT_HIT.md`) |
| `$82877B` | states 4, B | allocator (species in A; see `GHOUL_AI.md`) |
| `$8287E9` | `$E41C` | unknown — decode next |
| `$808C77` / `$808CBF` | state 0 | palette/sprite shadow helpers (used by `$1D`/`$73` too) |
| `$808BED` | states 8, 10, 0 | collision/side flip helper (used by Belth/Arma) |
| `$80BD51` | variant B | sound/effect dispatch (`A` = id, `$75` here) |
| `$80BD57` | state 4 | effect dispatch (`A = #$29`) |

Data tables: the 16-bit pointers `$EA27`, `$EA2F`, `$EA33`, `$EA37`, `$EA3B`,
`$EA3F`, `$EA43`, `$EA47`, `$EA51`, `$EA60`, `$EA64` index **bank `$81`**
(same convention as `$81:DB62` in the mimic), not bank `$83` — `$83:EA00..` is
code. Raw bytes `$81:EA27..$EA6B` (dumped 2026-12-18):

```
81:EA20  ff 00 00 08 00 04 00 07 00 07 00 07 00 0d 00 0c
81:EA30  00 0c 00 50 00 78 00 00 30 40 80 1a 00 12 00 1f
81:EA40  00 18 00 0c 00 f4 ff 00 00 00 03 00 02 00 01 00
81:EA50  02 01 01 00 01 03 01 01 02 04 01 05 05 01 02 07
```

First cuts: `$EA27` = 8 bytes of 16-bit pairs `07 00 07 00 07 00 0d 00`
(contact boxes); `$EA2F` = `0c 00 0c 00 50 00 78 00`; `$EA33` = box
`(0x0050, 0x0078)` = 80×120; `$EA37` = 3 RNG thresholds `30 40 80`
(48/64/128) for `$38 = 1..3`; `$EA3B` = lower band `(0x001A, 0x0012)` and
`$EA3F` = upper band `(0x001F, 0x0018)` for `X = $09 & 2`; `$EA43` = child-x
adds `+0x0C / -0x0C` (`f4 ff`); `$EA47`..`$EA50` = 10 bytes loaded into `$20`
by animation cursor; `$EA51`.. = 16 bytes (`01 00 01 03 01 01 02 04 01 05 05
01 02 07 20 01`); `$EA60` = box `(0x0120, 0x0080)` = 288×128; `$EA64` =
child-x adds `-6 / +6` (`fa ff 06 00`). The data continues past `$EA6B`
(`81:EA68` = `06 00 02 00 02 00 02 00 ...`), so take a clean dump of the
whole run before naming everything. Only `$EA47`/`$EA51` are read with X up
to `$40`/`$18`: confirm the table bounds when decoding.

## Observed oracle trace — take `level2_again` (shift -1)

`tools/oracle/trace_stage.py replay .../level2_again/rec_20261206_225136
--step 20 --from 3600 --limit 17356 --objects --shift -1` (CSV kept in
`/tmp/lvl2_obj.csv` during the session):

- records wake as the camera reaches them; in area 6 the first `$7D` appears at
  g7200 at its record position `(186,195)` in state 0 and walks **left** slowly
  (≈0.09 px/frame: 186→162 over 260 frames), i.e. state 0 is the shamble.
- when the player comes within range, the sequence seen is
  `0 → 2 → 6 → 8 → 0`: e.g. record `(180,356)` enters 2 at g7580, 6 at g7620,
  8 at g7680, and is walking again at g7720 — **now to the right** (167→191 by
  g7940; third trace byte flips 00→01 at g7880). So the `2/6/8` pass is the
  "notice the player, turn around" cycle; state 8 mirrors `$09`.
- record `(164,476)` does 0→2→6→8 and then the slot is recycled; the same
  record position is spawned again at g7960 (new slot) and repeats — the
  counter/throttle `$0E51` and the `$E41C`/aux entries are the suspects.
- area 7 (from g8700) has its four `$7D` records walking in the same state-0
  mode; the trace covers them only up to g9060 (no state change observed in
  the sampled window before the player flew on).
- the attack branch (`state 4` / spawn of `$7E`, `$3D = 13`) is **not** in
  these samples: the step-20 trace saw `0→2→6→8` only. The `E5A3` gate
  (distance band `$EA3B/$EA3F` + probe `$EA60`, direction from `$809D8E`)
  still needs a take where the zombie actually reaches the player.

Visual identification (replay_capture, same take; frames 7560/7640/7760):
small hunched brown/tan ghoul, rust highlights, crouched forward shamble on
ledge tops; the frame at g7760 shows two of them (one upper-left ledge, one
lower-left) while Firebrand hovers between. These frames are the sprite
reference for the art bake.

## Port plan

1. Decode the remaining helpers (`$809B53`, `$8287E9`, `$809E63`, `$808C77`/
   `$808CBF`, `$80BD51`/`$80BD57`) or map them to existing port functions.
2. Dump the data tables `$EA27..$EA6B` and give each a name.
3. Implement variant A in `dcpy/object.py` (`_spawn_zombie`, states 0/2/4/6/8/10
   with `$09` facing, `$0E51` throttle, `$3D/$3E/$3F/$38/$39` timers);
   add `0x7D` to `SPECIES_KIND_MAP` as `enemy` once it has a handler and
   remove it from the placeholder list (that drops the last stage-II records).
4. Bake the sheet from `level2_again` frames (need OAM/VRAM dumps with
   `replay_capture.py` around g7560–g8300; per-pose anchors relative to the
   record position, then `species_anim.json` entry) and add the hitbox/damage
   row (`$36` HP=2; area 41 HP=6).
5. Checker `tools/check_zombie.py`: unit tests for init fields, state cycle
   0→2→6→8→0 with `$09` flip, timer values (`$3D=0x3B`/`$39=6`, `$39=8`,
   `$3D=13` attack), plus the area-6 replay window from the trace above.

## Implementação (2026-12-18)

`dcpy/object.py`: bloco `Species $7D` — `_spawn_zombie` (init `$83:E380`) e
`_zombie_update` (update `$83:E43A`, os seis handlers), mais `_zombie_anim_*`,
`_zombie_alert`, `_zombie_roll`, `_zombie_attack_gate`, `_zombie_walk_step`.
`objects_init` despacha `$7D` por espécie; `_update` chama `_zombie_update`
com a cauda de contacto; a condição de acerto inclui `$7D` no estado 0 (andar
é normal, não "emerge"); `SPECIES_KIND_MAP[0x7D] = "enemy"` e os 16 registos
foram retipados (handlers 30/80; `unknown` 421 → 405).

O que os polls de WRAM (7160–7800, `level2_again --shift -1`) fecharam:

- scripts de animação medidos (cursor → duração): anim 0 = (0,15)(2,14)(4,17)
  (6,11)(8,12); anim 2 = (0,14)(2,10)(4,13); anim 8 = (0,16)(2,15)(4,14)
  (6,12). `$0E` decrementa 1/frame; o cursor avança quando zera, e os
  handlers testam `$0E==1` no último frame de cada entrada (por isso o
  "pisca" de 1 frame antes da troca).
- velocidade no estado 0: `$EA47[cursor]` = **0/3/2/1/2 px** (o `$20=$1A` do
  init é só inicial); y alterna +0,5 px a cada mudança de cursor. Ciclo =
  **69 frames**, 8 px por ciclo.
- estado 6: `$3D = 0x3B` (59 frames). Estado 8: 56 frames (16+15+14+11).
- RNG: LCG `$BC904B`; o port usa `pool.zombie_rng` separado (seed 0x92D2)
  para não deslocar o stream medido de morcegos/fantasmas da área 7.
- ataque (estado 4): o código de direção `$809D8E` tem de cair na banda
  `[0x1A,0x1F)` (virado à direita) ou `[0x12,0x18)` (esquerda) e o jogador
  na caixa `$EA60` (0x120 × 0x80 + half do jogador); `$3D=0x0D`, depois
  anim 4 sai de cursor 0 → estado 10 → estado 0.
- `check_zombie.py` (regressão): unidade (spawn/HP/área 41, ciclo exato de
  69 frames com 3/2/1/2 px e bob, parede→`$E531`, 2→6→8→0 com flip,
  gate→4→10→0, reject→10, RNG) + runtime (área 6: 4 slots, >30 px, 2→6,
  estado 4).

Aberto:
- variante B (`$03==$7F`, área 41, flags `$FF`): o registo ainda corre a
  variante A com HP 6; falta o spawner `$E44B` (limite `$0E51<4`, caixa
  `$EA33`, cria `$7D` em cursor 0x18).
- `$7E` (filho do estado 4, x±0x0C, y-8): não modelado; o contacto do corpo
  cobre o golpe.
- arte: cozer a sheet da área 6/7 e a entrada em `species_anim.json`.
- sons `$75`/`$29` não mapeados; `$28` (`$EA27/$EA2B`) não usado pelo port.
