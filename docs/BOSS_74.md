# Species `$74` — boss de 18 estados (análise aberta, 2026-12-20)

Registos: **2** — área **9** (1984,384) e área **64** (mesma posição), ambos
flags `$80`. É o único bloqueio restante do `tools/check_stage.py` para o
estágio II. É um boss estático com dois filhos persistentes (`$76`, `$77`) e
projéteis/efeitos dinâmicos (`$75`, `$78`, `$39`).

Todo o código em bank `$83`; dados em bank `$81`. Endereços ainda não portados
— esta nota regista só o que foi lido do disasm.

## Entradas

| entrada | endereço | nota |
|---|---|---|
| init | `$83:E715` | ver abaixo |
| update | `$83:E94B` | `lda $42` -> `jsl $80F83D` só se `$42==0`; `jmp ($E95A,X)` |
| secundário | `$83:E8DF` | hit scan + invuln + repõe posição dos filhos |
| aux | `$83:E77A` | sub-tabela `$E781` (8 entradas: `E78F E7C3 E7CC E7E7 E80D E88E E8C9 E8E2`) |

Tabela de estados `$E95A` (18 words, `X=$05`):
`E980 E9EC EB88 EB88 EC5B ED5D EDB2 EE7B EB88 EB88 EC69 ED53 EDD1 EE0C
EE32 EB4B EB29 EA7F EAF1` para `$05` = 0,2,...,36. (O census antigo parava
em 16 estados; `$05=$20/$22/$24` existem.)

## Init `$83:E715`

`SEP #$10`; `$0A=$20`; `TDC; STA $1DD4`; `inc $42`; `$08 = WRAM $0D5A`;
`$2A=$EA7C`; `$28=$EA8C`; `inc $07` ×2; `$36=$20` (**HP 32**); `$26=$40`
(ay); `$24=$0010` (ax); `$2E=$EA9C` (row de dano
`[1,1,0,1,3,1,1,0,3,1]`); spawn `$76` -> X guardado em WRAM `$1DD0`; spawn
`$77` -> `$1DD2`; anim 0 reset; `$809E63` (encara o jogador); copia `$09`
(word, inclui `$0A`) para os dois filhos.

## Secundário `$83:E8DF`

- `$00 & $40` -> salta o hit scan.
- `jsl $828A33` (scan de projéteis do jogador, variante que devolve flags em
  A); se carry e `A & $0084 == 0` e `$48 == 0`: `$48=1`, `$4D=0x28`,
  `$36 ^= $80`. Enquanto `$48 != 0`: `jsr $EF60` com `Y=$0400`, dec `$4D`;
  a 0: `$48=0`, `$36 &= $7F`.
- `jsl $80A0F4`, `jsl $80A2AB` (helpers de desenho/animação do motor),
  copia `$31/$34` (palavras de x/y) **menos 1** para `$31/$34` dos filhos
  `$1DD0`/`$1DD2`, e `jsr $EFAC` com `Y=$0400`.
- `$36` alterna o bit 7 durante 40 frames (provável piscar/imunidade de
  acerto; confirmar com take).

## Update/estados — esqueleto lido

- **0 `E980`**: guarda de ecrã `$008D < $80`, `$09EA >= 4`, flag `$1DCE`
  (armado uma vez: `$103D=4`, `$09F8=4`, `$09F9=0`, inc `$1DCE`), sonda
  `$EAAB`; no acerto `$09F9=2`. Incrementa o contador global `$00C0`; a partir
  de `>= $06FE` arranca a luta: `$49 = $00C4`, `$00 |= $40`, estado **2**,
  `$39=2`, `$3C=$0A`, `$3F=$F0`, `$102C=$FF`, `$40=0`, som `$73`.
- **2 `E9EC`**: dec `$3F`; a 0 repõe `$14`, `$102C=$FF`, estado **34**
  (`$EA7F`), `$2A=$EA88`, `$22=$087C`, `$20=$0175`, spawn `$75` (flags
  `$0175`), copia `$09` para o filho. Enquanto decorre `$3F`: dec `$39`;
  a 0 repõe 2, ajusta `$00C4` por `$49` e `$38`, troca `$38 ^= 1`; dec `$3C`;
  a 0 `$3C=5`, spawn `$75` em (pixel x `$07B0`, y `$0160`), `$09` do pai,
  `$38 = $3D`, `inc $3D` (volta a 0 ao bit 8); no fim `$33 -= $20` (y -32 px).
- **4/6/16/18 `EB88`**: sincroniza com o filho `$1DD0` (incrementa `$39`
  dele, põe `$05=$12`), alterna `$38` (0/1) com contadores `$3A/$3B/$3C`,
  sondas `$EAAF`/`$EABB`, escolhe `$05` por `$EABF[$38*2]`, `$28` por
  `$EA70[$38*2]`, anim `$EACB[$38*2]`, `inc $38` do filho `$1DD2`.
- **8 `EC5B`**: `$20=$0400`, estado **14** (`$ED5D`).
- **10 `ED5D`**: cursor de animação `$0F`: `04/$0E==1` -> som `$76`;
  `<4` -> `$21=1` + `$808BED`; `>=4` -> `jsr $EF3E`, sonda `$EAAF`/`$EABB`,
  som/transição via `$EECB`/`$EF53`.
- **12 `EDB2`**: alterna `$3E` 0/1 por RNG (`$BC904B & $F0 >= $A0`), estado
  **24** (`$EDD1`).
- **14 `EE7B`**: `$2A=$EA80`, `$808CBF`, quando `$0F==6` -> estado **26**
  (`$EE0C`); `$EE0C` ao aterrar: `jsr $EFD7`, estado **28**, som `$23`,
  `$3F=2`, `$38=0`, `$49=$00C4`.
- **20 `EC69`**: usa cursor `$0E/$0F` (`$16`/`$14`): com `$0E==$7F` face ao
  jogador, `$4C=1`, `inc $3A` do filho `$1DD0`, som `$75`, `$28=$EA90`,
  `jsr $EF1D`; depois `dec $4C`; a 0 `$4C=3`, spawn `$B839` (species `$39`,
  flags `$B8`) e posiciona; `$808BED`; se carry -> `$ED44`; senão
  `$808B90`, `jsr $EF3E`, sonda `$EABB`.
- **22 `ED53`**: dec `$3F`; a 0 `jsr $EECB` (estado 4).
- **24 `EDD1`**: `$2A=$EA80`, `$808CBF`; `$0F==6` -> estado **26** com
  `$34 -= 8` (pixel y), `$22=$06ED`, `$20=$EAFD[$3E]`, `$28=$EA8C`.
- **26 `EE0C`**, **28 `EE32`**: `$EE32` usa cursor `$1C`/`$0E==1`: `$49` ->
  `$00C4`, `$2A=$EA7C`, `$34 -= $0C`, `jsr $EECB`; senão dec `$3F` -> 0:
  ajusta `$00C4` por `$38` e estado **32**.
- **30 `EB4B`**: cursor `$0F==$0E`: `$37=$12`, `jsl $80BD5B`; limpa
  `$102C/$09F8/$1DCE`; `$00 ^= $40`; `$38=1`; `$38` do filho `$1DD0=1`,
  `inc $39` do filho, `$05=$12` do filho, `$3A=2`, `jsl $83EBC3`.
- **32 `EB29`**: (por reler) continuação do ciclo de posicionamento.
- **34 `EA7F`**: boss em voo/queda: `$3F` countdown; a 0 `$42=0`, `$38 ^=1`,
  `$39=$40`, inc `$38` filho `$1DD2`, inc `$39` filho `$1DD0`, `$05=$1E`
  no filho `$1DD0`, anim 2; `$23 < 0` -> `$808CBF`, ao tocar: som `$23`,
  `jsr $EFD7`, estado **36**, `$3F=$1E`, `$39=4`; `jsr $808D03`; `$39`
  dec e por bit 3 ajusta `$00C4 +/-4`, `$38 ^=1`.
- **36 `EAF1`**: dec `$3F`; a 0 estado **32** + `$2A=$EA7C` + `$00C4=$49`;
  `$39` dec; a 0 estado **4**.

## Helpers

- `$EECB`: `lda #4; sta $05; rts` (estado 4).
- `$EED2`: `jsr $EF3E`; `jsr $F002`; escolhe ponteiro `$EA D7 + ($3E & $F)*2`
  em `$43`; RNG `$BC904B`; selecciona tabela `$43` (3 blocos), compara com
  `$47`/`$38`/`$39`; `$EF53`.
- `$EF1D`: `$3F=3`, `$40=$2A`; loop 3x spawn species `$78` com `$38 =
  $40++`; `$40` começa em `$2A`.
- `$EF3E`: guarda `$31` em `$45`; soma `$EAF9[$09&2]` (offset x).
- `$EF3E`: guarda a palavra x (`$31`) em `$45`; `$09 & 2` -> X=0/2; soma
  `$81:EAF9[X]` (word: `0x0000` / `0x0004`?) a `$31` se... (rep #$21 = 16-bit
  com carry) — `$EF53` restaura `$31 = $45`.
- `$EF60`: efeito de barra/HP: `$4D >> 3` carry -> escreve 0x000F em
  `$0000/$0002/$0004` e chama `$80A18D` com Y do chamador; senão limpa
  `$36 & 0x7F`, calcula X = max(0, 8 - $36), põe `$36 |= 0x80`, mesmos
  argumentos; é o piscar/escurecer do sprite durante o hit.
- `$EFAC`: chamado com Y=$0400; regra de HP (`$36 < 8` -> ...), usa `$00 & 8`
  e `$4D` para decidir.
- `$EF1D`: `$3F=3`, `$40=0x2A`; ciclo 3x: `spawn $78` via `$82877B` com
  `$38 = $40` e `$40++`.
- `$EFD7` e `$F002`: não lidos ainda (chamados no aterrar e no `$EED2`).
- `$EED2` detalhado: `jsr $EF3E`; `jsr $F002`; `X = ($3E & 0x0F)*2`;
  `$43 = word[$81:EA D7 + X]` (ponteiro para tabela de 3 bytes);
  `rng=$BC904B`; `Y = 0` (`<0x20`), 1 (`0x20..0x5F`), 2 (`0x60..0x9F`),
  3 (`>=0xA0`); lê byte `($43),Y`; se igual a `$47`: `$38 = valor`,
  `inc $39`; se `$39 >= 3` repete; senão `$39=0`, `$38=valor`, `$47=valor`;
  `jsr $EF53`.

### Tabelas do `$74` (bank `$81`, dumpadas)

- `$EA70`: words de `$28` (box) por `$38*2`: `02f0`? (bytes do dump inicial
  acima; confirmar alinhamento) — o census mostra `$28=$EA8C` para o estado
  base e os estados 4/6/16/18 carregam `$EA70[$38*2]`.
- `$EA8C` box base, `$EA9C` row de dano, `$EA7C` `$2A`, `$EA80` `$2A`
  alternativo (estados 14/24), `$EA90` `$28` do estado 20, `$EAFD` words
  `$20` por `$3E`, `$EAD7` ponteiros de tabela RNG, `$EAF9` offset x.

### Filho `$75` (projéctil de gelo/estilhaço; 23 ids `$38`) — **portado (2026-12-20)**

Init `$83:F01D`: `$03==1` -> `$F088` (spawna outro `$75` copiando `$38/$09`);
senão `X = $03 >> 1`, `$08 = byte $0D30[X]`; se `$38 < 0x12`: `$0A=$20` e
`$09 ^= 3` quando `$38 & 1`; `$809B53`; depois `X = $38*2`:
`$26=$0040`; `$22 = word $EB63[X]`; `$20 = word $EB35[X]`; `$38=0`;
se `$03 != 2`: `rng=$BC904B & 3`, anim `id*2`; senão `$22 += word
$EB93[$3A*2]` e anim `$39`; `jsl $80F81D`.
Update `$83:F0EE`: se `$03 & 1` -> `$F0AC` (spawner: contador `$3A/$3B/$38`
até `$38==0x11`, chama `$F089` que cria `$75` com `$38` corrente); senão
anim tick `$80F83D`, `$0C=0`, `$38` cicla 0..4 (no 4 põe `$0C=$80`),
`inc $38`, `jsl $808D03` (gravidade/queda), `$808C83` ou `$808C87` conforme
`$09 & 1`. Secundário `$F0A5`: `jsl $82873D`. Aux `$F09E`: `jsl $828777`.

## Filhos / projéteis (spawns dinâmicos)

| espécie | init | update | secundário | aux |
|---|---|---|---|---|
| `$75` | `83:F01D` | `83:F0EE` | `83:F0A5` | `83:F09E` |
| `$76` | `83:F125` | `83:F2D8` | `83:F151` | `83:F173` |
| `$77` | `83:F3CD` | `83:F486` | `83:F3F1` | `83:F406` |
| `$39` | `85:AE83` | `85:AEC0` | `85:AEB9` | `85:AEBA` |

`$76`/`$77` são os dois objectos filhos persistentes em `$1DD0/$1DD2`; `$75`
e `$78` são spawns temporários do pai; `$39` nasce no estado 20. Todos
precisam de leitura própria antes de uma porta fiel.

## Plano de port (por fazer)

1. Desassemblar as rotinas auxiliares `$EF53/$EF60/$EFAC/$EFD7/$F002` e os
   handlers `$EB29`, `$F0EE`, `$F2D8`, `$F486`, `$AEC0`.
2. Decidir o modelo de cursor de animação `$0E/$0F` do `$74` (vários estados
   ramificam por valores exactos `0E/0F/14/16/1C`). O port não corre scripts
   de animação em bank `$7F`; para `$74` é preciso ou extrair esses scripts ou
   tabelar os tempos por estado.
3. Extrair as tabelas `$EA70..$EB29` (estados, ponteiros de box, anim ids,
   offsets, tabela RNG `$EAD7`) para `assets/generated`/constantes.
4. Implementar `_spawn_boss74`/`_boss74_update`/secundário/aux e os filhos
   `$75/$76/$77/$78/$39`; checker `tools/check_boss74.py` com unidade +
   área 9 (o registo está fora do alcance normal do jogador; usar fake
   player/level e `DC_START_X/Y`).
5. Retype `0x74 -> "enemy"` (2 registos), `SPECIES_KIND_MAP[0x74]`,
   `tools/check_stage.py` passa a verde, e só então fechar F1 (arte, locks).


## Medição ao vivo na take do boneyard (2026-12-20)

Replay da take `rec_stage2_trace/..._boneyard` no build-trace, poll dos 41
slots + `$1DD0/$1DD2` (passo 25; `/tmp/poll74.csv`, amostras g10500..g14075
antes do timeout do poll). O `$74` está no **slot 8**, os filhos `$76`/`$77`
nos **slots 9/10**; `$76` fica em (x-1, y-1) do pai e `$77` em (x-2, y-2) em
todas as amostras.

| gframe | `$74` estado | y | vy | filhos | nota |
|---|---|---|---|---|---|
| 13525..13675 | 0 | 384.00 | 0 | `$76` 0, `$77` 0 | parado; `$42=1`, `$3C=3`, `$10` decresce (0x24->0xCB) |
| 13700..13925 | 2 | 382.25 -> 354.12 | 0 | `$76` 0, `$77` 0 | sobe ~0.28 px/frame; `$38` alterna 0/1, `$39` 2/1, `$3C=1`, `$3F` decresce (`$E2`->`$01`), `$49=0xA0` |
| 13950..14000 | 34 | 315.45 -> 218.06 -> 262.20 | `$073C`, `$017C`, `$FB3C` | `$76` 12, `$77` 0 | salto/queda: `$38` 3/2, `$39` 59/36/11, `$3C=1`, `$3D=6` |
| 14025..14075 | 36 -> 30 | 323.02 -> 314.52 | `$FEC0`, `$FF00` | `$76` 12 -> 28, `$77` 0 | `$3F=0x10` no 36; no 30 `$38=3`, `$39=2`, `$3C=1`, `$3D=6` |

Durante a janela aparecem muitos `$75` (até 0x24F/0xFA00 de velocidade, y a
descer de ~485) e dezenas de `$39` no pool (x 691/1465..1504, y 240..382) —
os spawns do estado 0/2 e do estado 20 enchem os slots livres. O registo `$74`
só aparece no pool a partir de g13525 (o resto do início da sala está fora
desta janela de poll; o census de slots precisa de ser repetido com `--from`).

O poll completo (g14075..g23000, que inclui as mortes do jogador em (1905,332)
e (1952,332)) ainda não foi feito: o replay até g10500 levou ~175 s; guardar
um save no g14000 com `tools/audio/save_from_take.py` tornaria o resto rápido.


### Poll completo a partir do save g14000 (2026-12-20)

`tools/audio/save_from_take.py --frame 14000` gerou `build/saves/boneyard_14000.sav`
(315 KB, frame 14005, área 9, jogador (1861,332)); o replay do sufixo
g14000..g22202 com esse save encheu `/tmp/poll74b.csv` (7557 linhas, 236
amostras do `$74`). Contagem de espécies no pool: `$75` 3786 linhas-amostra,
`$39` 2474, `$78` 562, `$77` 253, `$76` 245, `$74` 236.

Sequência de estados do `$74` (slot 8; `st/#$38/#$39/#$3C/#$3D/#$3F/#$42/#$49`):
```
14002 34  #38=3 #39=11 #3C=1 #3D=6 #3F=0 #42=0 #49=160
14027 36  #38=2 #39=4  #3C=1 #3D=6 #3F=0F
14052 30  #38=3 #39=2  #3C=1 #3D=6 #3F=0
14127 04  #38=1 #39=2  #3C=1 #3D=2D
14227 10  #38=4 #39=0                  (x7, #49 muda 237->241)
14277 04  ...
14527 06  #38=2 #3C=1 #3D=32
14627 14  #38=0
14652 10  #38=4 #39=1
14727 04 ... 14752 06 ... 14852 06 ... 14877 14 ... 14902 06 ...
14952 04 ... 15002 26 #38=5 ... 15052 28 #38=1 #42=1 ...
15077 06 ... 15127 06 ... 15152 14 ... 15177 04 ... 15202 04 ...
15227 04 ... 15302 10 ... 15377 04 ... 15427 06 ... 15477 14 ...
15502 06 ... 15552 04 ... 15602 20 #38=3 #49=241 ...
15727 22 #3F=2E ... 15777 22 #3F=01 ...
15827 06 ... 15877 04 ... 15927 06 ...
16002..19877  repetição 04/06/10/14/20/22/26/28 (ver CSV)
```
O `$74` sai do pool depois de g19877 (junto com os filhos `$76` até 20102 e
`$77` até 20302) — provável fim de luta/morte do boss na take; os `$75`/`$78`/
`$39` continuam até ao fim da janela. `$77` fica em (pai-2, pai-2) e o `$76`
em (pai-1, pai-1) em todas as amostras.


Implementação `$75` em `dcpy/object.py`: `B75_VX/VY/YOFF` (tabelas `$81:EB35/
EB63/EB93`), `_boss74_rng` (`pool.boss74_rng`, LCG `$BC904B` separado),
`_spawn_b75` (equivalente a `$82877B` + init `$F01D`), `_b75_init`,
`_b75_spawner_update` (`$F0AC`: 13 filhos `$38`=5..0x11, 2 por rajada a cada
4 frames, depois `$828777`), `_b75_update` (`$F0EE`: ciclo `$0C`/`$38`,
gravidade `$808D03` com clamp `-0x600`, x por `$09&1`). Dispatch em
`objects_update` (`species 0x75`). `tools/check_bullet75.py` cobre init,
viragem/`$0A`, variante `$03==2` (offset `$3A`/anim `$39`), clamp, ciclo
`$0C`, spawner (24 updates, 13 filhos) e remoção; na regressão.


### Implementação `$78` (2026-12-20)

`dcpy/object.py`: `B78_SPECIES`, `B78_XOFF = (16,-16,0)` (`$81:EC4D`),
`_spawn_b78` (init `$F4B7`: `$0B=2`, `$3F=2`, `$38=0`, anim do pai via
`parent_obj.anim_id`, `$0E=1/$0F=$12`) e `_b78_update` (update `$F4FE` +
secundário `$F4E7`: cada 2 frames x = pixel do pai + `B78_XOFF[$38]`, ciclo
0..2; liberta quando `$3A` do pai é 0 ou `pool.boss74_1dd6 != 0`).
`Object.parent_obj` novo (equivalente aos ponteiros `$1DD0/$1DD2/$1DD4`);
`pool.boss74_1dd6` novo (flag global `$1DD6`). `tools/check_bullet78.py` PASS
e na regressão.


### Implementação `$39` (2026-12-20)

`dcpy/object.py`: `B39_SPECIES`, `B39_LIFETIME=32`, `_spawn_b39` (init
`$85:AE83`: `$0B=$03&3`, `$0A=$03&$30`, anim `((($03&$0C)>>2)+2)<<1`,
`$22=$80` se bit 7, `$2E=$FFFF`; opção `parent_offset` do estado 20:
`x = pixel do pai ∓16` conforme `$09&2`, `y += 37`) e `_b39_update` (`$AEC0`:
`y -= vy` se bit 7, `$0C ^= FF` se bit 6, liberta após 32 updates — medido na
take: slot 14 subiu 349,5→335 a 0,5 px/frame e ficou stale em 32). Secundário
`$AEB9` é `rtl`; aux `$AEBA` = `$828777`. `tools/check_bullet39.py` PASS.


### Correção das tabelas do `$75` + implementação `$77` (2026-12-20)

As tabelas `$81:EB35`/`$EB63` têm **23** words cada (0x00..0x16), não 18:
faltavam os índices 0x12..0x16 = `b5 9c 200 5a 68` (vx) e
`5a8 4e6 400 2d4 4e6` (vy), usados exactamente pelos 5 filhos `$75` do `$77`.
`B75_VX/B75_VY` completadas; `tools/check_bullet75.py` PASS.

`$77` em `dcpy/object.py`: `B77_EC43/EC3E/EC39`, `B77_INIT_ANIM=0x0C`
(WRAM `$0D5C` em área 9), `_spawn_b77` (init `$F3CD`: `$0A=$20`, `$26=$40`,
anim `$0D5C`, `$2A=$EC1D`, `parent_obj`), `_b77_update` (update `$F486`:
`$38` recarrega anim do pai e limpa; tick só quando `$42` do pai é 0;
secundário `$F3F1` põe bit 0x08 com `$1DD6`; aux `$F406`: quando
`pool.boss74_1ddb != 0` cria 5 `$75` flags 2 com `$38=0x12..0x16`, `$3A=4..0`,
`$39=$EC39[r]`, `$09=$EC3E[r] ^ (3 se $0A&$40)`, `$0A` do pai, x deslocado por
`$EC43[r]` (negado se bit `$40`), `$1DD8=0x0A`, e liberta o `$77`).
`pool.boss74_1dd8/1ddb` novos. `tools/check_bullet77.py` PASS.


### `$76` (filho persistente principal) — **port parcial (2026-12-20)**

`dcpy/object.py`: `B76_SPECIES`, `_spawn_b76` (init `$F125`: `$0A=$20`,
`$26=$40`, anim `$0D5B`≈0x0C em área 9, `$28=$EBB5`, `$2A=$EBB1`,
`parent_obj`, `hp=0` por não ser acertável), `_b76_update` (update `$F2D8`:
espelho `$F3A6` nos estados 16/18 copia `$05/$0D` do pai e limpa `$39`;
transições `$F331` 20→22 anim8/`$EBBD`, `$F31B` 26→28 anim6/`$EBBD`,
`$F383` 24→12 anim 0x0E/`$EBBD`; secundário `$F151` com `$1DD6` limpa
`substate/anim`). `o.anim_table` ($28) novo; `$77` agora com `hp=max_hp=0`
(poll $36=0). **Pendente no `$76`**: aux `$F173` (contagem `$1DD8`, rajada de
5 `$75` com tabelas `$EB9F/$EC19/$EC0D/$EC15`, `$808CBF`/`$808BED`,
`$1DD7`) e selecção de `$28` pelo cursor `$0F` (sem scripts `$7F`).
`tools/check_bullet76.py` PASS.

**Aux `$F173` portado (2026-12-20)**: `B76_EB9F`, `B76_EC19`, `_b76_phys`
(aproximação do `$808CBF`: gravidade `vy -= ay`, clamp `-0x600`, chão via
`level_floor_at`, sem movimento x nem `$808BED`), `_b76_aux`:
- sub 0: com `$1DD8 != 0` dec; a 0: `$1DD6=0`, sub 2, anim `$0E`, guarda y
  pixel do pai em `$3E` e x±16 em `$3A` conforme `$0A&$40`, move o próprio x
  ±48, `$22=$06ED`, `$20=$0049`, `$40=2`, `$38=$16`, cria 2 `$75` flags 2
  (`$38` 0x16/0x15, `$3A` 2/1, `$39` 2/0, `$09` por `$EC19`, `$0A` do pai,
  x=`$3A`), depois `$40=4`, `$38=5`, `$39=2`, `$09=$1DDA`, `inc $1DD7`;
- sub 2: `_b76_phys`; carry → sub 4, anim `$10`, `inc $1DD7`; `$40` dec,
  a 0 cria rajada de `$75` flags 2 em (`$3A`, `$3E`), `$3A=5`, anim por RNG
  (`$EB9F[Y]`, Y 0..3 diferente do anterior `$3C`), `$38` 5..0x11, `$39`
  2↔2/4;
- sub 4: efeito `$8287E9` com A=`$F221` quando `$1DD6` (não modelado).
`pool.boss74_1dd7` novo; `tools/check_bullet76.py` PASS (inclui aux/carry).
Ainda não modelado no `$76`: selecção visual de `$28` pelo cursor `$0F` e o
efeito `$8287E9`.


## Port incremental — `$74` init + estados 0/2 (2026-12-20)

`dcpy/object.py`: `B74_*`, `_spawn_b74` (init `$E715`: HP32, `$26=$40`,
`$24=$10`, `$42=1`, `$2A=$EA7C`, `$28=$EA8C`, `$3C=3`, estado 0, `$809E63`
aproximado pela posição do jogador com `move_dir` 1/2 e `body_flags`
0x20/0x60, spawn `$76`/`$77` ligados ao pai e cópia do word `$09`),
`_b74_sync_children` (~`$E92A`: `$76` = pixel do pai −1, `$77` = −2),
`_b74_state0` (contagem/espera 90 frames + proximidade ≤240×160; aproximação
do `$00C0`/`$1DCE`/sonda `$EAAB`; a 0 dispara `$00|=40`, `$05=2`, `$39=2`,
`$3C=0A`, `$3F=F0`), `_b74_state2` (`$3F` dec; a 0 → estado `$22`, `$3F=$14`,
`$2A=$EA88`, `$22=$087C`, spawn `$75` flags 1; `$39` dec→2 e toggle `$38`;
`$3C` dec, a 0 recarrega 5 e spawna `$75` flags 0 em (1968,352) com
`$38=$3D`, `$3D` inc com wrap em bit 3; `y_fx -= $20`), e um esqueleto do
estado `$22` (queda com `$22`/`$26`, ainda sem ramificações).
Dispatch em `objects_update` e `objects_init` por espécie (sem retype ainda).
`tools/check_boss74.py` PASS **parcial**: init/filhos/estado 0/2/transição;
estados `$04..$24` (incluindo `$22` completo), hit scan/HP, aux `$E77A` e
`$EF*` continuam pendentes.


### `$74` estados 34/36 portados (2026-12-20)

`_b74_state34` (`$EA7F`): `$3F` dec; a 0 — `$42=0`, `inc $38`, `$39=$40`,
filho `$1DD2` `inc $38`, filho `$1DD0` `$39++/$05=$1E/anim 2`; `$23<0`
(queda) → `_b74_fall_carry` (aproximação do `$808CBF`: testa o chão no y
seguinte; carry → estado `$24`, `$3F=$1E`, `$39=4`); sempre `_b74_gravity`
(`$808D03`: `vy -= ay` clamp `-0x600`, `y -= vy`); `$39>0` dec e toggle de
`$38` (o ajuste `$00C4` não é modelado). `_b74_state36` (`$EAF1`): `$3F`
dec; a 0 → estado `$20`, `$2A=$EA7C`; `$39` dec, a 0 recarrega 4 e toggle
`$38`. `tools/check_boss74.py` PASS; estado `$20/$04..$24`, hit scan e
aux continuam pendentes.


### `$74` estados 32/30 e cauda `$EB88` (2026-12-20)

`_b74_state32` (`$EB29`): estado `$1E`, `$77.$38++`, `$76.$05=$1A` e
`$76.$39++`, anim 6, `$808CBF` (sem movimento neste slice). `_b74_state30`
(`$EB4B`): espera `$0F==$0E` aproximada por 60 frames; depois `$37=$12`,
`$00 ^= $40`, `$38=1`, `$76.$38=1/$39++/$05=$12`, `$3A=2`, e chama
`_b74_ebc3` (`$83:EBC3..$EC15`) — `$3B++`, `$3C=$2D`, `$4B=$16`, `$20=$70`,
sonda `$EAAF` (aproximada sem carry) → `$20=$4B`, `$38++`, `$3C=$32`,
`$4B=$19`, `$09 ^= 3`, selecção por `$38` via `$EABF/$EA70/$EACB`
(`B74_EB88_STATE/EA70/EACB`), `$77.$38++`. `tools/check_boss74.py` PASS
(estado 32→30→6, tabelas). Estados `$04..$28` (incluindo o corpo `$EB88`) e
hit scan/aux pendentes.


### `$74` corpo `$EB88` (estados 4/6/16/18) (2026-12-20)

`_b74_state_eb88`: se `$3B != 0` chama `_b74_ec16` (cauda partilhada;
aproximada: `$20=0`, espera 24 frames no lugar de `$0F==6` e limpa `$3B`
em `hide_timer`); senão `$809E63` (facing -> `$09` + bit `40` de `$0A`),
`$76.$39++/$05=$12`, `$38=0`; se `$09 != $76.$09` salta a selecção EBF4
(estado por `$38`); senão `$38=1`; `$3A` dec (se 0 chama `_b74_eed2`:
probes `$F002` aproximados por distância em 3 níveis 0/1/2, RNG nibble alto
em 4 buckets contra tabelas `$EAED/$EAF1/$EAF5` [4 bytes cada], evita repetir
`$47` até 3 tentativas, resultado em `$38` 1..5; se 1 → `inc $3A` e segue
para EBC3, senão EBF4); `$3A==0` → `$3A=4`; EBC3 (`_b74_ebc3`).
`tools/check_boss74.py` PASS (match/mismatch, tail wait, EED2 caminhos);
estados `$08/$0A/$0C/$0E/$14/$16/$1A/$1C/$1E/$20/$22/$24/$26/$28` e hit
scan/aux pendentes.


### `$74` restantes estados (8/10/12/14/20/22/24/26/28) — port aproximado (2026-12-20)

- `_b74_state8` (`$EC5B`): `vx=$0400`, estado 20.
- `_b74_state10` (`$ED5D`): esperas de cursor (`$0F<4/$0F<6/$0F==$0C`)
  aproximadas por 20 frames → estado 4.
- `_b74_state12` (`$EDB2`): `$3E` 0/1 por RNG (`&F0 >= A0`) → estado 24.
- `_b74_state14` (`$EE7B`): script de cursor/`$EB01`; aproximação espera 18
  frames, copia `$09` aos filhos, toggle de `$0A` e estado 4.
- `_b74_state20` (`$EC69`): aproximação da espera `$0F==$16/$0E==$7F` (18
  frames) → 3 `$78` (`$38=$2A..2C`) + `$28=$EA90` + `$76.$3A++`; `$4C` 3→1
  spawna `$39` flags `$B8` com `parent_offset`; aos 36 frames → estado 22 com
  `$76.$05=$14`, `$3F=$39`, anim 8, `$28=$EA8C`.
- `_b74_state22` (`$ED53`): `$3F` dec → estado 4.
- `_b74_state24` (`$EDD1`): `$2A=$EA80`; a 18 frames → estado 26, `y-=8px`,
  `$3E<<=1`, `$22=$06ED`, `$20=$0180`, `$28=$EA8C`.
- `_b74_state26` (`$EE0C`): queda; carry → `_b74_spawn_efd7` (5 `$75` flags 0
  em `y+32px`, `$38` 4..0), estado 28, `$3F=2`, `$38=0`.
- `_b74_state28` (`$EE32`): aproximação 20 frames → `$2A=$EA7C`, `y-=12px`,
  estado 4.
`tools/check_boss74.py` PASS cobre agora todos os 19 slots de estado.
Pendentes: hit scan/HP/secundário (`$E8DF`), aux `$E77A`, cursores reais
(`$0F/$0E`), `EF3E/EF53` reais, `829CA4` real, retype/check_stage.
