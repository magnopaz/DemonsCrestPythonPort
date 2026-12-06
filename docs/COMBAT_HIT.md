# O acerto tiro↔inimigo na ROM (2026-11-21)

*A caçada que ficou aberta em `docs/FIREBALL.md` §5 e `docs/NEXT_STEPS.md` §3:
onde é que o ROM decide que um tiro acertou um inimigo, e com que caixa.
Este documento separa o que foi lido da ROM, o que foi medido ao vivo e o que
continua em aberto. Não há valores adivinhados aqui.*

---

## 1. O caminho do acerto (lido da ROM)

O teste **não** está no handler do fireball ($82:E4A3 só move, faz a trilha e
morre nas bordas do ecrã). O teste é chamado **pelo alvo**: os updates que
podem ser atingidos que foram lidos chamam `JSL $82:880F`.

Dois chamadores lidos (bank $83):

```asm
83:8380  jsl $82880F     ; depois de $809C49 (contacto) e $82873D
83:85D9  jsl $82880F     ; seguido de BCC (sem acerto) / LDA $36 (HP) / CMP #1
```

O retorno é **carry**: `C=1` = houve acerto. O caller lê o HP do alvo em `$36`
(byte) e, quando chega a 0, segue para a morte. `$1DE0` é incrementado nos
killers (contador de baixas), o que confirma o papel do ramo.

### $82:880F — a passagem de colisão

1. Filtra o pool por `flags & $0040` (bit 6 = "objecto de ataque"). O init do
   fireball (`$82:E3D6`) faz exactamente `lda #$40; tsb $00` — é o mesmo bit.
2. Para cada atacante X e o alvo corrente (D = registo do alvo):

```asm
8865  lda $0031,X        ; x do atacante
      ...
8871  lda $0028,X      ; registo do atacante (campo +$28)
8874  tax
8875  ldy $28          ; registo do alvo (campo +$28)
8877  lda $31
887A  sec
887B  sbc $0000        ; |alvo.x - atacante.x|
...
8883  sec
8884  sbc $0000,X      ; - metade X do atacante
8887  sec
8888  sbc $0000,Y      ; - metade X do alvo
888B  bpl $883E        ; >= 0 → não acertou
```

O mesmo para Y com `$0002`. **A caixa é a soma das duas metades** —
`|dx| < a.half_w + t.half_w` e `|dy| < a.half_h + t.half_h` — e não uma caixa
fixa em torno de um dos dois.

3. No acerto:
   - `$88DA`: o dano sai de uma tabela **no próprio alvo**, indexada por
     `atacante.$36 + alvo.$2E`; `alvo.$36` (HP) é subtraído por ela;
   - `$892D`: nasce a espécie **`$41`** (o clarão do impacto) via `$82877B`;
   - `$8940`: HP a 0 → flags do alvo passam a `$0990` (morte) e
     `atacante.$37` é incrementado (contador de acertos).

### O que isto corrige no port

O port tem `objects_check_projectiles` com caixas fixas (`±12` em torno de
`o.y`). A ROM usa **duas metades somadas** e o dano vem de uma tabela por
alvo, não de um valor fixo do projéctil. O bug do "tiro rasteiro não acerta
inimigo no chão" é exactamente o que uma caixa fixa em torno da origem
produz quando a origem não é o centro do corpo.

## 2. Medido ao vivo (replay `rec_level_2`, area 9)

`tools/oracle/probe_hit_records.py` (novo) despeja os 41 registos do pool
(`$1080..$1D4F`, stride `$50`), os campos `+$28/+$2A/+$2E/+$36/+$37` e os
bytes apontados. Amostras em g8601/g9201/g10001/g11001 e g9301.

- `$36` é o contador de dano (HP-like, byte): controladores `$68` a 3,
  urnas `$57` a 1, peças `$68` a 0 (as peças não são alvo). O Belth do
  `boss_hp.txt` (32) não contradiz: o controlador re-nasce com 3 e a take
  mostra 7 re-spawns.
- `$37` é o contador de acertos: peças parqueadas mostram `$10`.
- Os registos `$68` têm `$2E=$DEE2`; os controladores (`state 2`, `hp=3`)
  têm `$28=$DF29`/`$2A=$DEF1`.
- A espécie **`$41`** aparece no pool em g8601 e g9201 — é o clarão do
  impacto previsto pelo ramo `$892D`.

**O banco dos registos está FECHADO (2026-12-05).** O `DB` durante o teste é
**`$81`**: os ponteiros `+$28` são endereços de **ROM no banco `$81`** (LoROM
`$81:8000`-`$81:FFFF`), não de WRAM. O probe anterior lia `$7E/$7F` e por isso
via tilemap/zeros. A prova veio do `block_watch_arm` do debug server no bloco
`$82:88A3` (caixa passou) com um tiro real na área 2: `DB=$81`, atacante
`X=$D614`, alvo `Y=$D5A6`.

O registo em `$81:+$28` começa com dois words little-endian:

```
word 0 = meia-largura   (px)
word 1 = meia-altura    (px)
```

O teste é a soma das metades (o código confirma: `SBC $0000,X` / `SBC $0002,X`
para o atacante e `SBC $0000,Y` / `SBC $0002,Y` para o alvo, seguido de `BPL`).
Medidos: fireball `$81:D614` = **4x4**; ghoul `$67` `$81:DE87` = **8x15**;
coluna `$2C` `$81:D5A6` = **8x24**; ogre real ainda por medir (o `+$28=$DC42`
que o init escreve não valida como caixa — o registo deve mudar com o estado).

O dano sai de uma **row de bytes no banco `$81`**, apontada pelo `+$2E` do
alvo e indexada pelo `+$36` do atacante (fireball = 0): `alvo.hp -= row[atk.$36]`.
`+$36` do alvo é o HP (0x00-0x7F); **0xFF/negativo = alvo invulnerável** — é o
caso das três colunas `$2C` da área 2, que por isso desaparecem sem clarão.
O clarão `$41` só nasce quando o dano é diferente de zero ($892D), e o
`$82:880F` devolve carry=1 no acerto.

Ver `tools/dc_extract/extract_hitboxes.py` (lê os inits das espécies e valida
caixa + row), `assets/generated/hitboxes.json` (93 espécies com caixa
válida e 134 entradas com row/HP; o ogro `$63` fica sem caixa mas com a row
`$DC08` e HP 2) e
`tools/oracle/probe_hit_geometry.py` (replay/save + block watches).

## 3. O que continua aberto

1. ~~Ler `DB`, `X` e `Y` no breakpoint~~ — feito: ver §2, banco `$81`.
2. **Origem do `y`**: a caixa é simétrica em torno do `y` do slot. No port o
   `o.y` é a origem do spawn; para as espécies cujo handler move a origem
   (ogre em salto, peças do Belth) a caixa só pode ser ligada depois de a
   origem do port ser comparada com a do oracle.
3. **Ogre `$63`**: o init escreve `+$28=$DC42`, e um ogre injectado na área 2
   (`--inject 0x63`) e atingido por um tiro mostra o bloco `$88A3` com
   `Y=$DC41` (raw `0,1786`, **não é caixa**) enquanto o slot `+$28` no mesmo
   frame lê `$DC42` e **nunca** passa por `$DC41` (amostrado a cada frame). O
   dano lê a row `$81:DC08` (índice 0 = 1) e o HP cai 2→1. O desvio é portanto
   do valor de `Y` no block watch ou do caminho interpretado do `LDY $28`, não
   um registo por estado; até ser explicado, o port mantém 12x12 para o ogre.
   O ogre *é* atingível a tiro e morre em dois tiros (HP 2, row Fire=1).
   **Sweep empírico (2026-12-06, `--inject-dy`):** com o ogro injectado a
   −12/−8/−4/0/+8 px do jogador o tiro acerta; a −16 e +16/+24/+32 falha.
   A amostragem frame a frame mostra o alvo a 412 (dy=8) quando o tiro passa
   no caso −16 e a **falhar**, e a 436 (dy=16) no caso +8 e a **acertar** — a
   assimetria é real nesta montagem e não é explicada por um registo
   simétrico; o `+$28` do init continua a não validar e o fallback 12x12 fica
   como aproximação até o alvo/atacante ser lido no próprio bloco com os
   offsets certos.
4. **Bosses**: as caixas do port (Somulo 40x46, restantes 20x24, olhos 8x8)
   continuam as antigas; `hitboxes.json` já traz `$A5` 8x18, `$6B` 12x16,
   `$6C` 6x6, `$BC` 6x6/16x40, mas só depois de verificar a origem de cada um.
5. **Dano e HP**: os inimigos nativos usam a row de bytes do ROM
   (`+$2E` + atacante `$36`) com as dez colunas do `dcpy/bosses.py`; a linha
   autoral (`forms_damage`) continua a ganhar. `0` na coluna = imune (o tiro
   é consumido mas não há dano nem clarão). O HP nativo (`+$36`) também
   alimenta `_spawn_enemy`/`_spawn_ogre` quando a espécie não tem definição
   autoral (ex.: `$10` = 4; `$67`/`$63` = 2); um byte negativo (0xFF) fica de
   fora até haver um flag de invulnerabilidade próprio. **Falta**: os bosses
   continuam a usar a tabela do `boss_hp.txt` (que já coincide com as rows
   medidas para `$A5`/`$BC`) e a urna mantém o caminho de quebra próprio (a
   row dela é toda 1, por isso não muda nada).

## 4. Ferramenta

`tools/oracle/probe_hit_records.py <take> --frame N[,M,...] [--raw-at 7F:D600]`

- corre o replay desde o boot com o build-trace;
- despeja os 41 slots e os ponteiros `+$28/+$2A/+$2E`;
- lê cada ponteiro em `$7E` **e** `$7F`;
- `--frame` aceita vários frames numa só corrida (o replay é o que custa).

Lição de ambiente: o `run_to` do `trace_stage` tem um deadline de 120 s e
rebenta num replay longo; o probe faz o seu próprio polling
(`--timeout`, 900 s por omissão).

**41 slots vs 26.** O `trace_stage` lia `range(26)` slots, mas o loop de
objectos do ROM vai de `$1080` a `$1D4F` (stride `$50`) = **41 slots**, e o
allocator (`$82:8D0C`) começa em `$1300` (slot 8). Tudo o que fosse alocado
tarde — clarões, estilhaços, tiros — podia cair nos slots 26-40 e nunca
aparecia nos blobs antigos. O `trace_stage` passou a ler os 41; os blobs
anteriores (Belth, Ogre, mapa) devem ser relidos com esta versão antes de
se concluir que uma espécie "não existe" no pool.

O `trace_stage` também ganhou `--from G` (só amostra a partir de G, sem
perder o replay desde o boot), escrita incremental do CSV (uma corrida que
morre não perde as amostras já lidas) e um `run_to_patient` sem o limite de
120 s para o primeiro frame.

## 5. A take `area2_inimigo_chao` (2026-12-05) — não serve

Gravada desde o boot, 10 614 amostras, `gframe` 1..22 276. Amostrada em
g12 580..22 000 (passo 20/50): **nunca entra numa sala jogável**.

- g12 580..15 150: `area8d=164` → área 82 (galeria), jogador em (128,128),
  20+ objectos `$66` parados.
- g16 001: área 0; g18 000..22 000: `area8d=2` → área 1, jogador em
  (184,172)/(198,172), os mesmos `$66` sempre nas mesmas posições, `$40`/
  `$41` estáticos (mount de preview).
- Em g20 941..21 011 o pool é **idêntico frame a frame** (só o `$05` do
  jogador muda 10→0): é um ecrã congelado, não um nível a correr.

Conclusão: os presses de B/Y caem outra vez em menus/preview. A take não
tem inimigos a mover-se nem tiros; não fecha a geometria.

## 6. O caminho que funciona: `save0.sav` + inputs sintéticos

`save0.sav` está **na área 2** (`area8d=4`, jogador em (63,429)). O debug
server não tem injecção de input directa, mas `replay_input` aceita um
JSONL com `gframe` a partir do frame actual do save. Com isso o ROM corre a
sala a sério:

- `0x80` (right) anda; `0x01` (B) salta; `0x11` (B+up) sobe; `0x02` (Y)
  dispara — a tabela de controlos (`PROJECT_STATE.md` §Controls) confirma.
- O primeiro obstáculo é um degrau de 16 px em x≈272 (collision cell 17,
  y25) — precisa de salto.
- Com right+Y o jogador chega a x=532; nascem objectos `$40` a
  `player.y - 8..9` (medido em solo e no ar), não a -18 como o port.
- **Mas** os `$2C` da área 2 aparecem como colunas de 3 (y=391/407/423);
  quando o jogador chega a ~20 px entram em `02.02/04/06` e o slot some,
  **sem clarão `$41`**. Ou são um alvo de contacto, ou o `$41` não é o
  único marcador de acerto. O projéctil do jogador ainda não foi
  identificado por espécie — o `$40` que nasce move rápido e pára, não
  a 3 px/frame como o port.

Próximo passo: repetir o `drive_save.py` numa sala com um alvo que faça
clarão (ghoul $67 na área 1, ogre $63 na área 10) e identificar o slot do
tiro pelo movimento de 3 px/frame. O `save0` só tem $2C, que não serve.

## 7. Port: a convenção ligada (2026-12-05)

A caçada fechou com o `save0` + inputs sintéticos (sem take nova): o jogador
anda, salta o bloco de 32 px a x≈272 e dispara contra as colunas `$2C` da
área 2. O `block_watch_arm` no bloco `$8288A3` (caixa) e `$8288DA` (dano)
capturou **um acerto real**:

```
f=15300  A=0xffe7  X=0xd614  Y=0xd5a6  D=0x13f0  DB=0x81
```

- `X=$D614` é o registo do fireball (`$81:D614` = 4x4);
- `Y=$D5A6` é o registo da coluna `$2C` (`$81:D5A6` = 8x24);
- `D=$13F0` é o slot do alvo (slot 11) e `DB=$81` resolve a dúvida do banco;
- os `vals` do bloco `$8288DA` mostraram `+$2E=0` e `+$36=0xFF` no alvo: HP
  negativo = invulnerável. O caminho de dano (`$8901`) não corre — por isso a
  coluna desaparece sem o clarão `$41`, como a `docs/FIREBALL.md` já suspeitava.

O que mudou no port:

- `dcpy/projectile.py`: spawn a **x±18 / y-8** (medido em dois disparos:
  +17.9/-8.3 e +18.7/-8.4), não 10/18. O fireball continua a 3 px/frame.
- `dcpy/hitboxes.py`: caixa = soma das metades; fireball 4x4, ghoul `$67` 8x15
  (record `$81:DE87`); cai para 12x12 nas espécies ainda não medidas.
- `dcpy/object.py::objects_check_projectiles`: usa a caixa da tabela para
  inimigos em vez do quadrado fixo ±12. Um tiro a dy=18 agora acerta o ghoul
  (4+15=19); antes precisava de dy≤12.
- `tools/dc_extract/extract_hitboxes.py`: lê a tabela de inits `$82:8300`,
  segue os stubs `JSL`, extrai `+$28/+$2A/+$2E/+$36`, valida os registos e
  grava também os **dez bytes da row de dano** e o HP; escreve
  `assets/generated/hitboxes.json` (93 espécies com caixa, 134 entradas,
  65 rows; `build_assets.sh` chama-o no passo 1b).
- `dcpy/hitboxes.py`: além da caixa, `damage_row()`/`damage(species, column)`
  e `hp(species)`; as colunas são as dez de `dcpy/bosses.py`.
- `dcpy/object.py::objects_check_projectiles`: usa a row do ROM para
  inimigos nativos, mapeando a forma do jogador com `BossDamage.for_form`
  (base=Fire, Earth=Earth, Air=Aerial, Water=Tidal, Time=Legendary,
  Ultimate=Ultimate). Uma coluna 0 é imune: o tiro é consumido, mas não há
  dano nem clarão. A linha autoral continua a ganhar.
- `_spawn_enemy`/`_spawn_ogre`: o HP nativo (`+$36`) vindo do `hitboxes.json`
  substitui o fallback 2/3 nas espécies sem definição autoral (`$10` = 4,
  `$67`/`$63` = 2); HP ≥0x80 (invulnerável no ROM) fica no fallback até
  existir um flag próprio.
- `tools/check_hit_geometry.py` (na regressão): teste unitário da caixa
  (dy=18 acerta, dy=19 não, dx=12 não), das rows (ghoul base/Time/Ultimate
  = 1/2/1; `$1D` Fire=0 imune) e do kill de dois tiros do ghoul e do ogro,
  mais uma corrida real na área 2 que confirma o spawn a -8 e o dano na
  sentinela flutuante.

O `save0` desta sessão é a área 2 com o jogador em (63.7, 428.1), meio do salto
(estado 2), não um menu: a leitura antiga "state 2 (menus)" não se aplica ao
`save0`. O `$2C` tem HP 0xFF, por isso é o alvo errado para medir dano; serve
para a geometria. Para a row de dano, o próximo alvo é o ghoul `$67` (HP 2,
row `$81:DE6C`) ou o ogre `$63` (HP 2, row `$81:DC08`).
