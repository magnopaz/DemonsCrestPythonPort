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

**O banco dos registos continua por fechar.** Os ponteiros lidos do registo
(`$D614`, `$DEE2`, `$DF29`, …) **não** batem com `$7E` (lá está o buffer de
tilemap, palavras `15 xx`) nem com `$7F` (zeros nas mesmas moradas). Também
não são endereços de código úteis em `$00`/`$83`. Possibilidades: o banco de
dados (`DB`) durante o `JSL` é outro, ou o campo `+$28` não é o ponteiro que
o teste usa em todos os estados. O passo decisivo é um **breakpoint em
`$82:8877`** com leitura de `DB`/`X`/`Y` num frame de acerto — o debug server
tem `break_add` e o `probe_hit_records.py` já sabe pôr o jogo nesse frame.

## 3. O que continua aberto

1. Ler `DB`, `X` e `Y` no breakpoint (frame de acerto medido) para saber
   onde vivem as metades.
2. Medir o `y` de origem: a caixa é em torno da origem do objecto, que no
   port é `o.y`; os anchors de sprite (`species_anim.json`) dizem onde é que
   o corpo está desenhado em relação a essa origem.
3. Repetir a verificação no port com um checker: um tiro ao nível do chão
   num esqueleto da área 2 tem de acertar; a caixa tem de vir da tabela,
   não de um offset escolhido à mão.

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
