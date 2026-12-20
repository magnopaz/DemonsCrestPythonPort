# Skeletal arms/hands (`$65`) — catacombs boneyard (start of port, 2026-12-18)

Species `$65` is the pair of long ivory skeletal arms that rise from the ground
in the **boneyard (area 9)** (docs/TAKES.md §6.2 take; frames g10600/g10660/
g10700 of `rec_stage2_trace/..._to_..._boneyard`, fires at `--shift -1`).
22 records in 3 areas: **area 9** (8: 402,302 · 475,301 · 568,190 · 755,271 ·
823,270 · 1175,254 · 1192,143 · 1255,142), **29** (7) and **30** (7 - stage
III). Flags are `$B0` or `$F0` (bit 6 selects the trigger side, see below).
No art sheet yet. This is the analysis; code is not written yet.

All addresses bank `$83`, tables bank `$81` (same data bank convention as
`$7D`). Raw disassembly was decoded with `disasm_range.py --m 0 --x 0` for the
init (`A6B6`) because it starts with 16-bit A/X/Y; the handlers run 8-bit.

## Entry points / init `$83:A6B6`

| field | value |
|---|---|
| `$2E` | `$DCF0` |
| `$2A` / `$28` | `$38==0`: `$DCFF` / `$DD07`; `$38!=0`: `$DD03` / `$DD0B` |
| `$07` | `$008D < $3A` (area < 29, i.e. area 9): `$07=1`; else `$07=3` (Y=1/2 when `$39!=0`) |
| `$08` | byte `$0D37` (animation table selector) |
| `$37` | `$1F` (`$12` when `$39!=0`); anim 0 reset when `$39==0` |
| `$0B` | 2 (1 if `$39!=0`) |
| `$0A` | `$03` (record flags: `$B0`/`$F0`) |
| `$42` | `$14` (8 if `$39!=0`) |
| `$36` | **5 HP** (1 HP if `$39!=0`) then `jsr $AA6F`; on its "free" result `jmp $828777` |

`$39` is the spawn variant byte pre-set by the allocator: room records take
the `$39==0` path (HP 5); `$AA57`-spawned children get `$39!=0` (HP 1).

Update `$83:A727`: `ldx $05; jsr ($A732,X); jmp $80F83D` — table `$A732`:
`A73C, A7E7, A82F, A891, A907` = states 0, 2, 4, 6, 8; tick **after** handler.

## State 0 `$83:A73C` — hidden, probe and choose

Sub table `$A744`: `A74A, A759, A762` (X = `$06` = 0,2,4).

- sub 0 `A74A`: `$06=2`, anim 0 reset, `$3A=8`.
- sub 2 `A759`: dec `$3A`; at 0 `$06=4`.
- sub 4 `A762`:
  - side gate: `$0000 = $03 & $40`; `X=$40` if own x >= player x else `0`;
    return when `X == $0000`. So flags **`$B0`** ($40 clear) fires when the
    player is to the **left**; **`$F0`** fires when the player is to the
    **right**.
  - nested `$809CA4` probes `$81:DD0F` (6×80), `DD13` (56×80), `DD17`
    (96×80), `DD1B` (120×80): miss on the first → return; each deeper hit
    sets `$3A` to 0 / 0x10 / 0x20 (nested `ASL`).
  - if `player.y - own.y >= 0x2A`: `A=$81`; else RNG `$BC904B & 0x0F`,
    `X = $3A + rng`, `A = $DD1F[X]`.
  - `A < $80` → **state = A** (4 or 6); `A >= $80` → **state 2**, `$3B =
    A & $7F` (1/2/3). (`$DD1F..$DD4E` is a 48-byte table of `$81/$82/$83`
    (state 2 with $3B 1/2/3), `$04` (state 4) and `$06` (state 6).)
- after every state-0 frame: `jmp $AA6F` — tile probe at `x±0x30` (`$0A`
  bit 6: clear → +0x30, set → -0x30), `y+8`, via `$8094CF`; if
  `attr & $E0 != $E0` → **state 6, sub 0**.

## State 2 `$83:A7E7` — spawn loop (sub table `$A7EC`: A7F2, A809, A81C)

- sub 0 `A7F2`: `$06=2`, anim 2 reset, `$3A=$39`, **`$3D=0`, `$3C=$0A`**,
  `jmp $AA57` (spawn child `$65`).
- sub 2 `A809`: dec `$3A`; at 0 → `$06=4`, anim 0 reset, `$3A=$3C`.
- sub 4 `A81C`: dec `$3A`; at 0 dec `$3B`:
  - `$3B==0` → state 0, sub 0.
  - else `jsr $AA6F`: support ok → `jmp $A7F2` (spawn another child, restart
    sub 0); no support → state 6, sub 0 (`sta $05` is a 16-bit `$0006` store
    that clears `$06` too).

## State 4 `$83:A82F` — timed attack (sub table `$A834`: A83A, A84F, A888)

- sub 0 `A83A`: `$06=2`, anim 4 reset, `$3A=$4E`, `$3C=$0E`, `jmp $AA57`.
- sub 2 `A84F`: when `$3A == $13` measure `|player.x - own.x|` against
  `$81:DDB7+` words **24, 48, 74, 96, 128**; store the first Y (2/4/6/8/10)
  in `$3D`. dec `$3A`; at 0 → `$06=4`, anim 0 reset, `$3A=$10`.
- sub 4 `A888`: dec `$3A`; at 0 → state 0, sub 0.

## State 6 `$83:A891` — fall / leap (sub table `$A896`: A89E, A8B7, A8DB, A8F2)

- sub 0 `A89E`: `$06=2`, anim 6 reset, `$809E7F` (face the player: `$09`
  dir bit and `$0A` bit 6), `$3A=$1E`, sound `$36`.
- sub 2 `A8B7`: dec `$3A`; at 0 → `$06=4`, `$808CBF`, `$20=$75`,
  `$21=1`, `$26=$40`; then if `($0073 & 1)==0` tick anim.
- sub 4 `A8DB`: `$808BED`, `$808CBF`; if `$04 & 3 != 0` → `$06=6`, `$3A=5`.
- sub 6 `A8F2`: dec `$3A`; at 0 → `$06=4`, `$09 ^= 3`, `$0A ^= $40`.

## State 8 `$83:A907` — child: track the player (sub table `$A90C`: A914, A934, A9D7, AA3A)

- sub 0 `A914`: `$06=2`, anim `$0C` reset, `$0C=$80`, `$3F=$80`, `$43=1`;
  `if 0 < $38: inc $44`.
- sub 2 `A934`: if `$44!=0` → `A9B9` (read WRAM `$000F,X` with X=`$38`;
  when it changes, `ldy $003D,X + 2`, jump `A94B`); else read `$000F,X`;
  when it changes compare `$003D,X`: `<4` → return; `>= $003C,X` → `A998`
  (small offset `$DD57/$DD59,Y` in X/Y by `$09` bit 6), else read
  `$DD73,Y`/`$DD83,Y` (x/y offset), `$DDAB,Y`→`$20`, `$DD9F,Y`→`$22`,
  `$DD93,Y`→`$26`, set `$09 = 2` (or 1 if `$0A & $40`), `$06=4`, anim 8
  reset, `$43=0`.
- sub 4 `A9D7`: save `$22/$23` to `$1E/$1F`; `$808BED`, `$808CBF`;
  `$04 & $0B` → `$06=6`, `$04` bit2 clear (`trb $00`), anim `$0A` reset,
  sound `$3B`, `$3A=$10`; else `$04 & 4` → ground-glide branch (`$40`,
  `$21`, RNG, `$22 = |$1E| >> 1`).
- sub 6 `AA3A`: dec `$3A`; at 0 `jsl $828777` (free/self-delete); tick anim.

## Helpers / tables

- `$AA57`: `lda $03; xba; lda #$65; jsl $82877B` (allocate a `$65` child with
  the same flags); on success `lda #$08; sta $0005,X; tdc; sta $0038,X`
  (child state 8, `$38=0`).
- `$AA6F`: tile probe (see state 0); non-`$E0` attr → `lda #$0006; sta $05`
  (16-bit → state 6, sub 0), returns Z=1 only in the solid path.
- `$AA47`: if `$41,X` (X=`$38`) nonzero → `jsl $8289F9`.
- `$AA9D`: aux (not in state dispatcher): if `$43 != 0` → `jsr $AA47`;
  then `jsl $82873D`, `$809C49`, `jmp $82880F`.
- `$AACE`: dispatch by `$03` into `$AAF1` (`$08=$0D30[Y]`, `$0A=$30`,
  `$0B=$DE12[X]`) / `$AB27` / `$AB0B` (`$08=$0D65`, ...). Not yet tied to a
  caller — likely the allocator init variants; decode next.

Data (`$81`, dumped 2026-12-18):

```
DD00 00 0f 00 04 00 04 00 07 00 13 00 03 00 05 00 06
DD10 00 50 00 38 00 50 00 60 00 50 00 78 00 50 00 83
DD20 82 82 82 81 81 04 04 04 04 04 04 06 06 06 06 83
DD30 83 82 82 82 82 82 81 04 04 04 04 04 04 04 04 83
DD40 83 82 82 82 82 82 81 04 04 04 04 04 04 04 04 83
DD50 83 83 83 82 82 82 82 82 82 81 81 04 04 04 04 0b
DD60 00 00 00 02 00 04 00 fc ff 04 00 fa ff f8 ff fd
DD70 ff e8 ff f8 ff fc ff f8 ff f6 ff f6 ff f6 ff f6
DD80 ff f6 ff 00 00 f8 ff f8 ff f8 ff f8 ff f8 ff f8
DD90 ff f8 ff 10 01 c0 03 60 03 00 04 e0 03 50 03 38
DDA0 00 30 00 24 00 2d 00 27 00 1e 00 50 01 50 00 90
DDB0 00 00 01 25 01 25 01 18 00 30 00 4a 00 60 00 80
DDC0 00 48 01 24 01 18 01 a8 00 00 00 08 10 08 08 08
DDD0 00 00 70 00 84 00 90 00 a0 00 70 01 84 01 90 01
DDE0 a0 01 70 02 84 02 90 02 a0 02 40 00 50 00 60 00
DDF0 70 00 80 00 90 00 a0 00 b0 00 01 02 03 04 05 06
DE00 07 08 00 00 02 00 04 00 06 00 08 00 0a 00 0c 00
DE10 0e 00 01 01 02 02 00 00 02 01 02 02 02 01 00 01
DE20 35 38 34 34 36 37 37 46 39 39 39 35 37 37 0a 0a
```

Boxes: `$DD03` 4×4; `$DD07` 7×19; `$DD0B` 3×5; `$DD0F` 6×80; `$DD13`
56×80; `$DD17` 96×80; `$DD1B` 120×80. Decision table `$DD1F..$DD4E`.
`$DDB7` dx thresholds 24/48/74/96/128 (Y=2/4/6/8/10).
`$DD73/$DD83` signed offsets and `$DD93/$DD9F/$DDAB` speeds remain to name.

## Observed trace — take `..._to_..._boneyard` (--shift -1)

`trace_stage.py replay ... --step 20 --from 9600 --limit 13200 --objects`
(CSV `/tmp/bone_obj.csv` in-session; area 9 throughout 181 rows):

- 8 room records spawn on camera approach. States seen: 0 (sub 2/4), 2 (sub
  0/2/4), 4 (sub 2/4), 6 (sub 2/4), 8 (sub 2/4/6). `$3B` (`phase` in the
  trace) is 0 or 1 — `$3B` in the trace column is the 3rd byte which is
  `$3B`; state 2 uses `$3B`=1..3; state 8 moves far in arc (e.g. slot 11
  g10500 (557,190) st8 → g10640 (720,288) → g10680 lands at (823,270) st0).
  Slot reuse across records (new record positions appear in the same slot)
  happens; don't read a slot as one continuous object.
- Spawned `$65` slots (state 8, children) appear right after a state-2 or
  state-4 sub-0 spawn (e.g. g10180 slots 13/14 near (413,302)/(475,301)).
- Visuals: `replay_capture --frames 9800..12840` → `/tmp/bone_ref`:
  two long ivory arms with splayed finger bones and orange-red sinew at the
  base rise from the ground (~10660, 10700); at g11200 also the "hunched
  skeleton" read is one of these arms seen at an angle. The player sees the
  arms grab/sweep at short range.

## Port plan

1. Decode `$AA57`'s `$82877B` semantics for the child (`$39` marker, `$38`),
   `$828777` (free slot) and `$8289F9`/`$82873D`/`$809C49`/`$82880F` (aux).
2. Decode state 8's tables (`$DD73..$DDB4`) and the WRAM zero-page targets
   `$000E/$000F,X` with X=`$38`; `$38` is a world/object index into a small
   table of tracked targets.
3. Implement `_spawn_bonehands` + `_bonehands_update` (5 states, sub tables)
   with the `$AA6F` support probe (`level_attr_at` & $E0), `$809E7F` facing,
   `$809CA4` probes (`$DD0F..$DD1B`), decision table `$DD1F`, RNG `$BC904B`
   (own `pool.bonehands_rng`), child allocation + state 8.
4. Bake the sheet from boneyard frames (arms + maybe child), add hitbox/damage
   (`$37=$1F`, HP 5; area 29/30 variant).
5. Checker `tools/check_bonehands.py`: unit init/HP/side gate/nested probes/
   decision table/2→6 spawn loop/4 attack timer/6 ground leap/8 child; runtime
   area 9 records and states.

## Implementado (2026-12-18)

`dcpy/object.py`: `_spawn_bonehands` + `_bonehands_update` (estados 0/2/4/6),
`_bonehands_support` ($AA6F: `level_attr_at(x ± 0x30, y+8) & $E0 == $E0`,
lado por `$0A` bit 6), `_bonehands_face_player` ($809E7F), `_bonehands_rng`
(`pool.bonehands_rng`, LCG $BC904B), `_bonehands_state0_probe` (portão de lado,
caixas aninhadas 6/56/96/120×80 → zonas 0/0x10/0x20, tabela `$DD1F`
decodificada nos 48 bytes, gate vertical `dy >= 0x2A → 0x81`) e
`_bonehands_state6_move` ($808BED/$808CBF simplificado: parede/aterragem →
sub 6 → vira `$09^=3`, `$0A^=$40`).

- `objects_init` despacha `$65` por espécie; `_update` chama
  `_bonehands_update`; `SPECIES_KIND_MAP[0x65] = "enemy"` (22 registos
  retipados; handlers 31/80; `unknown` 405 → 383).
- Contacto: mão escondida (estado 0) não magoa o jogador nem é acertável
  (o estado 0 fica fora da condição de acerto; a cauda de contacto ignora
  estado 0); nos estados 2/4/6 entra a cauda genérica 14×18.
- `tools/check_bonehands.py` (regressão): unidade (spawn/HP/lado/zonas/
  tabela com LCG/estados 2/4/6 com tempos exatos/hop+aterragem+virada) +
  runtime (área 9, 8 registos, HP 5, 402 faz 0→4→0→2, mãos `$F0`/longe ficam
  em 0, mão escondida junto ao jogador não tira HP).
- Pool: a área 9 tem 8 `$65` + 21 `$68` + controlador do Belth; o port tinha
  `OBJECT_POOL_SIZE=26` (o ROM tem 41 símbolos, `$1080..$1D4F`). Subido para 41.
- **Correcção face à análise**: as zonas das caixas são 6..56 → 0x00,
  56..96 → 0x10, 96..120 → 0x20 (fora de 120 ou dentro de 6 = return);
  a análise original tinha-as trocadas.

Aberto: estado 8 (osso-filho `$AA57`, spawnado nos sub 0 dos estados 2/4):
homing no jogador com tabelas `DD57/DD73/DD83/DD93/DD9F/DDAB` e alvo em
WRAM `$000E/$000F,X`; não spawnado por agora (como `$7E` do `$7D`). Arte da
sheet e sons `$36/$3B` por mapear.
