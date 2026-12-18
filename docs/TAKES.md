# Capturas de jogo (takes) — como as ler e o que já provaram

*Escrito a 2026-11-03, a partir da take
`captures/rec_stage2_trace/stage_II_ruined-city-dark-avenue`.*

## Gravar uma take

`tools/record_take.sh` arranca o jogo já a gravar, sem exportar variáveis à mão:

```bash
tools/record_take.sh --name stage1_trace
```

- por omissão grava só o input (`input_log.jsonl`); `--frames` também escreve
  um BMP por frame;
- `Alt+R` (ou fechar a janela) termina a take;
- no fim imprime a pasta, o número de samples, normaliza para `replay.jsonl` e
  mostra o comando `trace_stage replay`.

O destino é
`$RECOMP_DIR/build-trace/captures/NAME/rec_<data>_<hora>`; sem `--name` fica
`captures/rec_<...>`. `tools/record_take.sh --help` lista as opções.

## 1. O que é uma take

O gravador do recomp escreve, com `SNESREC_AUTORECORD=1` (ou Alt+R), uma pasta:

```
<take>/
    input_log.jsonl     {"frame":N,"gframe":N,"inputs":mask,"active":3} por frame
    frames/             BMPs por frame — vazio quando SNESREC_INPUT_ONLY=1
```

`frame` e `gframe` são o frame do guest (corrigido a 2026-12-06); `active=3`
mantém os dois pads activos no replay. Takes antigas têm `frame` como sequência
de apresentação e não têm `active`: o parser prefere `gframe` e o
`normalize_input_log.py` converte-as. **`frames/` vazio não é take inválida**: o
log chega para regenerar qualquer frame por replay.

Máscara do pad (tabela do próprio debug server, `k_controller_names` em
`snesrecomp/runner/src/debug_server.c`):

```
b 0x0001   y 0x0002   select 0x0004   start 0x0008
up 0x0010  down 0x0020  left 0x0040   right 0x0080
a 0x0100   x 0x0200   l 0x0400      r 0x0800
```

## 2. Reproduzir

```bash
# trilha de área/jogador/objectos
python3 tools/oracle/trace_stage.py replay <take> -o /tmp/t.csv --step 20 --objects

# frames de referência (PNG + VRAM + WRAM + PPU)
python3 tools/oracle/replay_capture.py --recording <take> --out /tmp/ref \
    --frames 900,4200,4700 --recomp ../DemonsCrestSNESRecomp \
    --rom "../roms/Demon's Crest (USA).sfc" --png
```

O `trace_stage.py replay` passou a escrever o replay em JSON **compacto** e a
falhar alto quando `replay_input` carrega 0 amostras (ver §4).

## 3. A take da avenida (medida)

10.509 frames (~175 s), desde o boot. Amostrada de 20 em 20 frames:

| frames | onde | notas |
|---|---|---|
| 1–501 | boot | |
| 521–921 | menu/título | `$008D` = 160 durante o menu |
| 941–3561 | password | 43,7 s; frame 3000 mostra o código a meio |
| 3621–4061 | mapa mundo | `$008D` = 188 |
| 4081–4601 | **avenida** | entrada em (64,428); cutscene state 28 |
| 4621–5821 | **biblioteca** | entra em (423,428), interior em (72,188) |
| 5841–8221 | avenida | volta em (424,428) |
| 8241–8881 | **wise man** | entra em (663,428) |
| 8901–10501 | avenida | x até 947; acaba em (946,428) |

Interiores visitados: biblioteca (velho encapuzado a ler) e wise man. O black
lotus não foi visitado.

## 4. Armadilhas (custaram tempo)

1. **`read_ram` leva endereço em hex e comprimento em DECIMAL.** `read_ram 1000 40`
   são 40 bytes (0x28), não 0x40. Pedir 0x40 «em hex» devolve um buffer curto e o
   fatiamento seguinte estoura com `IndexError`.
2. **Antes do primeiro frame não há WRAM:** ler `$1000` no frame 0 devolve
   `{"error":"out of range","max":"0x0"}`. Correr `run_to_frame 1` primeiro.
3. **O debug server lê o replay com `sscanf` e não aceita espaços** depois dos
   dois pontos. `json.dumps` sem `separators` produz linhas que o `sscanf`
   ignora em silêncio — `replay_input` responde `samples: 0` e o jogo fica sem
   input. É o que o `trace_stage.py` fazia antes desta sessão.
4. **Porta do debug server:** se um emulador anterior não morrer, o novo escreve
   `Debug server failed to bind port`. O cliente liga-se ao **antigo**. Matar
   com `kill -9` (SIGTERM é ignorado) e usar uma porta por corrida.
5. `get_frame_extended`/`dump_frame_vram` só servem frames no ring buffer —
   capturar ao vivo durante o replay, não no fim.

## 4b. O take do estágio IV (2026-11-07, Arma 2)

`~/Projetos/opencode/build-trace/captures/rec_stage4_trace/rec_20261107_050932`
(34 087 frames). Digitalizada com `tools/oracle/scan_take.py --step 20`:

| frames | área (`$008D` → id) | nota |
|---|---|---|
| 3381–8261 | 36 → 18 | torre; cutscene de entrada (state 28) |
| 8281–10761 | 38 → 19 | |
| 10781–15561 | 40 → 20 | |
| 15581–17301 | 42 → 21 | |
| 17321–17701 | 46 → 23 | 1.ª entrada; state 0 (reposiciona x 482→80) e sai para 22 |
| 17721–18481 | 44 → 22 | |
| 18501–21181 | 46 → 23 | sobe o poço (y 1902→255) |
| 21201–22781 | 42 → 21 | |
| 22801–25361 | 46 → 23 | corredor no topo (y≈172) até x≈663 |
| 25381+ | 188 → 94 | mapa |

O `hp` do scan (`$0062`) veio **0 em toda a take** — a leitura não serve este
save; não usar essa coluna como prova de morte aqui.  A take não mostra um
estado de caixa de texto na área 23 (foi gravada a partir de password, com a
flag de intro provavelmente já posta); o diálogo do 1.º encontro está em
`docs/BOSS_INTROS.md`.

## 5. O que a take provou

### `$008D` é offset de bytes: área = `$008D / 2`

A take mostra `$008D` 8 → 92 → 8 → 94. Dividido por dois: **4 → 46 → 4 → 47**.
Confirmado nos dois sentidos:

- o port, com `DC_AREA=4 DC_START_X=64 DC_START_Y=428`, desenha *RUINED CITY
  DARK AVENUE* igual ao oracle no frame 4200;
- `DC_AREA=8` nas mesmas coordenadas desenha uma caverna com um ogre — sala
  errada;
- `assets/generated/room_names.json` já tem 4 = avenida, 46 = library,
  47 = wise_man, 48 = black_lotus (o port usa este ficheiro, portanto está bem);
- `docs/FullMaps/room_names.md` e `docs/INTERIOR_DOORS.md` ainda têm os valores
  **duplicados** (8/92/94/96). São docs estagnados, não código.

### A avenida não precisa de mapeamento level-space → chunk-space

`room_area4.json` é 1024×512 e a take anda em x 0–947, y 150–430 — o mesmo
espaço. A premissa antiga (`INTERIOR_DOORS.md`: «a avenida é um compósito; as
coordenadas do save chegam a x≈990 e o chunk extraído tem 256 px») vinha do id
errado (área 8 tem 256×768).

### As portas dos interiores: posição e o que falta

A sala 4 tem quatro spawns, todos usados pelo jogo:

| spawn | posição | porta |
|---|---|---|
| 0 | (64, 428) | entrada vinda do mapa |
| 1 | (424, 428) | → biblioteca (46) |
| 2 | (664, 428) | → wise man (47) |
| 3 | (824, 124) | → black lotus (48), no balcão superior |

A take confirma a ida: em (423,428) e (663,428) o jogador carrega **up**
(`inputs=0x10`) e a área muda. A volta já está no extractor: `room_area46`
transita para 4 com `spawn_id: 1`, `room_area47` com `spawn_id: 2` — e o
jogador reaparece exactamente em (424,428)/(664,428).

Falta só a **porta de ida**. Entrou pelo caminho pragmático em 2026-11-04:
`tools/dc_extract/apply_door_table.py` escreve as três transições medidas
(`source: "take_door"`, caixa 16×16, `pad_mask: 8`, spawn 0) e
`game_check_transitions` passou a exigir o botão. O caminho fiel (tipar os três
`$24` como controladores de porta) fica para o Passo 2 — o extractor ainda os
chama `pickup_crest`.

O dump de objectos da take (`trace_stage.py replay --objects`, passo 200)
confirma `room_area4.json` objecto a objecto (hex): `$57@360,232`, quatro
`$57` em 536/552/568/584, `$96@568,437` e os três `$24` em (424,420),
(664,420) e (824,116). Nenhum dos 11 registos extraídos falta nem sobra. É a prova de que a
área 4 está certa e de que `$24` é mesmo o controlador de porta.

## 6. As duas takes de rota completa (2026-11-04)

Ambas começam no boot (`gframe = frame + 1`) e são só input. Medidas com
`tools/oracle/scan_take.py` (duas leituras por amostra, passo 20).

### 6.1 `..._dark-avenue_to_..._pit-of-ovununu` — 25 076 frames (418 s)

| área | loader | frames | tempo | extensão |
|---|---|---|---|---|
| boot | 0 | 1–501 | 8,3 s | — |
| menu | 160 | 521–861 | 5,7 s | — |
| password | 164 | 881–3161 | 38,0 s | — |
| mapa | 188 | 3201–3681 | 8,0 s | — |
| dark avenue | **4** | 3701–4541 | 14,0 s | x 0–973, y 0–429 |
| reservoir | **5** | 4561–6521 | 32,7 s | x 35–1952 |
| catacombs | **6** | 6541–11001 | 74,3 s | x 45–1894, y 92–861 |
| darkened catacombs | **7** | 11021–14101 | 51,3 s | x 48–971, y 49–845 |
| pit of ovununu | **8** | 14121–25061 | 182,3 s | x 16–971, y 77–768 |

Portas: 4→5 em x≈1000 (o extractor tem `x=1008`), 5→6 em x≈1894 (fim da
sala 5), 6→7 em (424,845), 7→8 em (971,140). O encadeamento
`room_area{4→5→6→7→8}` do extractor bate certo com a take, sem portas em falta.

O log de input mostra o que dispara cada porta, e confirma o `pad_mask` da
`room_areaN.json`: 4→5 é só andar para a direita (`pad_mask 255`);
5→6, 6→7 e 7→8 são precedidas de um toque de **up** de um frame (`inputs=16`,
bit 0x10 na tabela do recomp) e as três têm `pad_mask: 8`. Ou seja `8` é o bit
de up do ROM e o port tem de o respeitar — hoje ignora `pad_mask` e transita por
proximidade (`dcpy/game.py::game_check_transitions`).

O poço (área 8) é a arena do boss de olhos: no frame 14600 vê-se a massa verde
com um olho central e pequenos olhos à volta, e no 17000 os olhos voam como
projécteis. **Não é a espécie `$16`**: o dump de objectos durante a luta mostra
a arena montada a partir das três espécies que o `room_area8.json` já lista:

| slot | espécie | comportamento medido |
|---|---|---|
| 8 | `$69` (105) | fica em (128,640), fixo no fundo |
| 9 | `$6B` (107) | sobe atrás do jogador: y 700 → 550 → 471 → 397 → 339 → 252 → 212 … |
| 10–20+ | `$6C` (108) | muitos, ziguezagueiam à volta do jogador (os olhos que voam) |

O `$6B` é o corpo/olho principal que persegue em Y; os `$6C` são os olhos
lançados. A tabela `BOSSES` do `tools/check_bosses.py` põe o `$16` na **área
54** (que no `room_area54.json` só tem as peças `$9B` inertes) — é outra
entrada, a reconciliar; o poço não a usa.

**Reconciliado a 2026-11-19** com a take do tour pelo mapa do utilizador
(`rec_map_areas`): os ecrãs de arena 52–55 são as pré-visualizações do mapa
— e neles **o `$16` (área 54) e o `$6F` (área 52) nunca entram no pool**
(os registos de (216,183) ficam dormentes; o `$9B` afinal vive com estados
internos, invisível). A entrada do `BOSSES` descreve dados de sala, não uma
luta; o "Ovununu" do `boss_hp.txt` continua a ser o lodo do poço, não a
área 54.

### 6.2 `..._dark-avenue_to_..._reservoir_to_..._boneyard` — 23 056 frames (384 s)

| área | loader | frames | tempo |
|---|---|---|---|
| dark avenue | **4** | 3961–5261 | 21,7 s |
| **black lotus** | **48** | 5281–6361 | 18,0 s |
| dark avenue | 4 | 6381–6821 | 7,3 s |
| black lotus | 48 | 6841–7441 | 10,0 s |
| dark avenue | 4 | 7461–7861 | 6,7 s |
| reservoir | 5 | 7881–9561 | 28,0 s |
| boneyard | **9** | 9581–23041 | 224,3 s |

A entrada no Black Lotus é em **x≈829, y=124** — a terceira porta up, que até
aqui só estava inferida por simetria com as outras duas. Fica confirmada.

### 6.3 Morrer devolve o jogador ao spawn 0 da mesma sala

Nas duas takes o jogador morre e volta ao **spawn 0 da mesma sala**, sem mudar
de área:

| take | morte | respawn |
|---|---|---|
| boneyard | (1905, 332) | (48, 412) em g22261 |
| boneyard | (1952, 332) | (48, 412) em g17681 |
| pit of ovununu | (161, 290) | (32, 668) em g17261 |
| pit of ovununu | (163, 562) | (32, 668) em ~g24650 |

O estado do jogador vai a `16` (sub 2/6) durante ~1–2 s e a seguir aparece um
**menu de continue** sobre a cena congelada (frame 22171 da take do cemitério):

```
  RETRY
  SELECT A STAGE
  END
```

com um cursor na primeira opção e `00000000` no canto superior esquerdo. O log
de input mostra `start` em g22153 e g22229 (a escolha) e depois `left`/`right`;
escolhido RETRY, o ecrã vai a preto (frame 22271) e o jogador reaparece no
**spawn 0 da mesma sala**, com a barra de vida cheia (frame 22331).

As três opções, confirmadas pelo utilizador:

| opção | destino |
|---|---|
| RETRY | recarrega a mesma sala no spawn 0, vida cheia (medido) |
| SELECT A STAGE | vai para o mapa em Mode 7 |
| END | mostra o ecrã `PASS WORD` (4×4, `PUSH START BUTTON`); o password gerado leva sempre ao mapa |

Ou seja: morrer não é game over nenhum — é o hub do jogo. O port implementa-o
desde o Passo B: `GAME_CONTINUE` corre 90 frames de animação de morte e abre
`RETRY / SELECT A STAGE / END`; RETRY recarrega a mesma sala no spawn 0 com HP
cheio, SELECT A STAGE abre o mapa e END mostra o `PASS WORD` 4×4. O `GAME_OVER`
antigo ficou só como estado de debug (`DC_STATE=gameover`).

## 7. A take do bad ending (2026-11-10)

`../DemonsCrestSNESRecomp/build-trace/captures/rec_bad_ending/rec_20261110_080831`
— 40 054 frames, só `input_log.jsonl` (sem `frames/`).

| frames | onde | nota |
|---|---|---|
| 1–521 | boot / título | |
| 821–3161 | password | |
| 3181–3721 | mapa | |
| **3721–40 000** | **área 42** | `$008D = 84`; a take nunca sai da sala |
| 7761–8200 | morte + RETRY | estado 16 (sub 2/6), spawn 0 em (65,172) |
| 10 805–34 180 | **subscreen aberto** | frames idênticos pixel a pixel (~4 min de pausa) |
| 34 300–34 700 | jogo outra vez | abre/fecha o subscreen |
| 34 960–39 820 | subscreen outra vez | |

**A take não tem o ending**: acaba com o menu aberto. O que ela prova é a sala da
batalha. `$008D = 84` → **área 42**, e o `room_names.json` diz
`phalanxs-fortress-phalanxs-chamber`; `room_area42.json` tem dois registos do
**ROM**: `$86` em (256,136) e `$88` em (384,200). A ficha `area 84 = Phalanx` do
`check_bosses.py` e o boss que o `apply_boss_table.py` injectou na 84 são a
duplicação `42×2` que o `docs/FullMaps/room_names.md` ainda tem — a 84 desenha
"BOSS STAGE 04" e não tem registo nenhum no ROM. O identificador `$008D/2` volta
a bater: **42**, não 84.

No port, `DC_AREA=42` não spawna boss (o trace só tem o cabeçalho) e desenha um
placeholder magenta em (256,136): o extractor não tipa `$86` em
`SPECIES_KIND_MAP`, por isso os registos de 42 (e de 75, a outra sala com o mesmo
par `$86`/`$88`) ficam `"unknown"`.

**Ferramenta:** `tools/oracle/replay_frames.py` — replay + `screenshot` a cada N
frames dentro de uma janela (`--from`, `--to`, `--every`, `--png`). O dump do
próprio emulador (`SNESRECOMP_FRAME_BMP_DIR`) **não funciona neste título**: o
Demon's Crest instala o seu `draw_frame`, e `RtlDrawPpuFrame` faz `return` antes
de `RtlWidescreenPresent`, que é a única chamadora do dump. O `screenshot` do
debug server passa pelo caminho composto e funciona.

### 7.0 A take não tem o ending — verificado ao nível do PPU

Houve a hipótese de o ending estar numa camada por baixo do menu. Não está.
`replay_capture.py --frames 27040,34840` dá o estado do PPU e a VRAM; os dois
frames são iguais em tudo o que importa:

```
bgmode 1 ; screenEnabled = [0x15, 0x00]   -> TM = BG1|BG3|OBJ, TS = 0 (sem subscreen)
BG1 (mapa $4800): painéis/slots (códigos de tile, sem texto)
BG2 (mapa $4000): desligada (bit 1 fora de $15), uma linha de tiles velhos
BG3 (mapa $5800): as únicas letras do ecrã -> "AERIAL" / "GARGOYLE"
BG4: desligada
```

A SNES desenha tilemaps, não VRAM solta: um ending carregado fora dos mapas
activos não apareceria a ninguém. Por baixo do menu está a BG1 dos painéis.

E no **último** frame (40050) o pool ainda tem o corpo do Phalanx (`$86`, flags
0) em (480,136) e os 7 `$88`, tudo congelado desde 39500 (menu aberto outra vez).
A gravação acaba a meio da luta — o ending ficou fora dela.

### 7.1 O combate, lido dos quadros

241 quadros em 3700–10 900, passo 30 (`shots_fight`). Depois de clarear a imagem
(a sala é quase toda preta) vê-se:

| frames | o que está no ecrã |
|---|---|
| 3730–3820 | preto (carga da sala) |
| 3850–3910 | sala, jogador em (65,172) |
| 3940–4000 | subscreen aberto (START em 3902) e fechado em 4000 |
| **4390–4600** | **diálogo de intro**: caixa magenta, texto amarelo — `AH... YOU'VE ARRIVED / MUCH EARLIER THAN I / EXPECTED FIREBRAND.` (bloco 16–21 da tabela da ROM em `~0x1F3900`); o Phalanx é o vulto pálido grande em cima do monte de crânios à direita, o Firebrand está em baixo à esquerda |
| 4630–8050 | combate (sala escura; sem boss visível no quadro 4120, antes do diálogo) |
| 7761–8200 | morte (estado 16) e fade preto; RETRY põe o jogador em (65,172) |
| 8230–10 780 | sala outra vez, jogador parado |
| 10 840 | subscreen |

Ou seja: **a intro do Phalanx toca ao entrar na câmara** e o corpo aparece em
cima do monte de crânios à direita — o que bate com o registo do ROM `$86` em
(256,136) na sala de 512 px com a câmara em x=0. O port não tem esta intro
(`BOSS_INTRO_TEXT` só conhece a área 23) nem spawna o corpo.




## 8. O formato do input log e o bug do replay (2026-12-06)

O gravador antigo escrevia:

```json
{"frame":0,"gframe":1,"inputs":0}
```

- `frame` era a **sequência de apresentação** (0,1,2,…), não o frame do guest;
- faltava `active`;
- o `replay_input` exigia `frame/inputs/active` e usava `frame`, por isso um
  log cru carregava **0 samples** ou aplicava os inputs no frame errado. Daí
  vários replays parecerem o jogador parado em menus.

`tools/oracle/trace_stage.py`, `scan_take.py` e `replay_capture.py` já
convertiam (`frame` = `gframe`, `active` = 1/3), mas a ferramenta de gravação
produzia logs que o próprio replay não consumia. Corrigido no recomp:

- `host_main.c` grava `frame = gframe = snes_frame_counter` e `active = 3`;
- `debug_server.c` aceita o formato antigo (`frame,gframe,inputs`), o novo
  (`frame,gframe,inputs,active`) e o compacto (`frame,inputs,active`),
  **prefere `gframe`** e aplica o último sample com `frame <= guest frame`
  (hold), em vez de exigir match exacto — um replay que visita frames
  intermédios já não perde a pressão.

**Verificação (log cru, sem conversão):** `rec_stage1_trace` carrega 20 667
samples e o jogador move-se `x 55 → 89 → 254 → 753` com `ctrl 0x080/0x082`;
`rec_kill_enemies` carrega 14 999. O `normalize_input_log.py` fica como via
segura para um oracle antigo.

**Nota sobre o `rec_kill_enemies`:** em g10 000 a take está mesmo na galeria
(`$008D=166`, área 83) e o jogador em (128,128); isso é o estado real do menu,
não um erro do replay. A take do estágio 1 é a prova de movimento real.

## 9. A take `level2` (2026-12-06): água e a rota escura

`captures/level2/rec_20261206_205800`, 24 992 frames, gravada com o formato
antigo (`frame` = sequência, sem `active`; o parser usa `gframe`). Rotas
medidas com `scan_take.py --step 20`:

| frames | área | nota |
|---|---|---|
| 4321 | 4 | avenida |
| 5981 | **5** | reservatório (primeiro caminho) |
| 10081 | **9** | boneyard; caminho da água completo |
| 19621 → 20001 | mapa → 4 | volta ao mapa, recomeça o estágio |
| 20621/21021 | mapa → 4 | abre/fecha o mapa |
| 23501 | **5** | segunda tentativa |
| 24992 | 5 | fim da take, ainda no reservatório |

A take **não chega à área 7** na segunda tentativa (o scan não vê 6→7). A
medição da zona escura fica com a take completa do estágio II; ver
`docs/DARK_ROOM.md`.

Mergulho (sonda de `$1000..$10FF` a cada 10 frames): `$1045=1` de g7040 a
g8480; o HP `$1062` fica em 19/20 e só muda com um acerto de inimigo em g6670
(20→19, state 14) e um pickup em g7320. É a confirmação do caminho da água e
do Water form sem dano de água.

**Correcção do HP:** o HP de jogo é `$1062`; `$0062` lê 0 em gameplay normal.
O `scan_take.py` passou a usar `task[0x62]` (o CSV antigo tinha a coluna `hp`
sempre a 0). O `docs/DARK_ROOM.md` §1 tem a tabela.

## 10. A take `level2a` não é gameplay (2026-12-06)

`captures/level2a/rec_20261206_215645`, 20 181 frames, já no formato novo
(`frame=gframe`, `active=3`). O replay desde o boot mostra que ela **não é uma
partida jogável**:

| frame | `$0086` | `$008D` | ecrã |
|---|---|---|---|
| 900 | 255 | 0 | transição |
| 1000 | 0 | 0 | sala escura, sem HUD |
| 3000 | 0 | 0 | idem, fundo a mudar |
| 7000 | 0 | 0 | dragão esqueleto ao fundo |
| 19500 | 0 | 0 | outra cena de castelo |

`$0086` é o modo de jogo; no jogo a sério é 14 (`GameMode14_InLevel`). Aqui
fica 0 e `$008D` nunca sai de 0: é o **attract/intro**, com o actor do jogador
a ser conduzido pelo script. Não há HUD nem controlo; os A/B/Y depois do frame
1000 não cancelam o demo (só START cancela). Por isso esta take não serve para
medir a área 7 nem o boss.

**Causa (não é o gravador):** o menu da title screen em g800 é
`START  CONTINUE  OPTIONS` (`docs/level2a_title.png`). A take carrega START em
g808 sem nenhum RIGHT/LEFT antes: seleccionou **START = new game**, não
CONTINUE. A take antiga válida faz diferente — RIGHT em g818 (move para
CONTINUE) e só depois START em g837, e é aí que entra no password/mapa. O log
de `level2a` não tem nenhuma entrada de password (nem área 164), por isso o
replay é fiel e cai no intro do new game.

Para a próxima: no menu da title, escolher **CONTINUE** (RIGHT/DOWN antes do
START) e entrar no password, ou carregar o save; gravar com o HUD visível e o
Firebrand controlável. Confirmar com `scan_take.py` que aparece pelo menos a
área 4/5/6/7. Se a sessão vier de um **savestate**, é preciso guardar o `.sav`
também — o `input_log` sozinho não recria o estado carregado.

O `scan_take.py` ganhou um aviso quando só vê ids de boot/menu e passou a
guardar o CSV parcial quando o replay fecha o emulador no último frame.

### Teste `right` (2026-12-06)

`captures/right/rec_20261206_224754`, 1 337 frames no formato novo. RIGHT em
g791; área 160 em g520 e **área 164 (password)** em g1120. A captura em g1330
mostra o grelha 4×4 do password. O teste do menu passou, mas a take acaba no
password — ainda não tem level 2 nem boss. Para a próxima é só continuar a
partir daí.

## 11. Take `level2_again`: a rota certa (2026-12-06)

`captures/level2_again/rec_20261206_225136`, 17 356 frames, formato novo.
O menu está certo: RIGHT em g781, START em g810, password em g840, mapa em
g3200, área 4 em g3680. Com o replay **sem correcção** o jogador morre na área
6 em (436,652), mas isso é o bug de alinhamento de um frame (secção 12), não
gameplay. Com `--shift -1` a rota real é:

| frames | área | nota |
|---|---|---|
| 3680 | **4** | avenida |
| 5260 | **5** | reservatório |
| 7140 | **6** | catacumbas |
| **8700** | **7** | darkened catacombs |
| **11640** | **8** | boss (Pit of Ovununu) |
| 17120 | mapa | fim da luta/saída |

A saída da área 6 é (432,856) + UP, e a da área 7 é (976,136) + UP.
`docs/area6_route.png` marca o caminho. O raw replay de um frame antes mostra
morte; não há morte na take real.

## 12. O gravador atrasava cada input um frame (2026-12-06)

O `RecTick` corre depois de `RtlRunFrame`, quando `snes_frame_counter` já foi
incrementado. Por isso a linha de gframe N continha o input do frame N-1, e o
replay aplicava-o um frame tarde. O bug é invisível na maioria dos menus, mas
numa plataforma/RNG muda o resultado: com a take `level2_again` sem correcção
o jogador "morre" na área 6; com `--shift -1` chega à área 7 em g8700 e à luta
do boss em g11640 — exactamente o que o utilizador via.

Correcção no recomp (parent `58df062`+): `host_main.c` grava
`frame = gframe = snes_frame_counter - 1`, o frame que acabou de correr. Logs
antigos corrigem-se com:

```bash
python3 tools/oracle/normalize_input_log.py <take> -o replay.jsonl --shift -1
# ou
scan_take.py <take> --shift -1
trace_stage.py replay <take> --shift -1
replay_capture.py --recording <take> --shift -1 ...
```

A take `captures/rec_20261206_232307` (com frames e `saves/dark_place.sav`)
começa já na área 7; os BMPs `frame_000000` correspondem ao gframe 22597, um
frame antes do primeiro `input_log` (22598), a mesma prova do desvio.

## 13. `rec_20261206_232307`: área 7 com frames + save state (2026-12-06)

Esta take começa **dentro da área 7** (savestate `saves/dark_place.sav`), não
no boot: 7 870 frames, 7 870 BMPs em `frames/`, gframe 22 597..30 466. O
savestate restaura o frame counter 22 432; o primeiro BMP (`frame_000000`)
corresponde ao gframe **22 597** e o primeiro `input_log` é 22 598 — a mesma
prova do atraso de um frame da secção 12. Replay: `--resume-state
dark_place.sav` + log com `--shift -1`.

O que os frames mostram:

| frames | cena |
|---|---|
| 0–450 | sala escura dos braseiros; Firebrand acende, HUD verde; inputs de fogo |
| 488–520 | subscreen (START) |
| ~600–1100 | sala escura outra vez, **fantasma branco** e morcego; Firebrand no chão |
| 1141–1200 | subscreen outra vez |
| 1300–1800 | fantasmas/morcegos a pairar; chandelier ao fundo |
| ~1900–2400 | chandelier/sala do boss, morcego grande |
| ~3000–6750 | arena do **Ovununu**: corpo verde com olho, Firebrand em várias formas |
| ~7000–7500 | o corpo verde desaparece e aparece o **octopus/olho vermelho** |
| ~7750 | corpo verde volta; fim da luta |

Trace da pool (passo 10, shift -1):

| gframe | idx | fixed | evento |
|---|---|---|---|
| 22598–22768 | 1–171 | 0 | dois `$05` em (120,128)/(184,128); `$1D` no pool; `$73` parado |
| 22778–22998 | 181–401 | `$21`→`$1EF` | chamas expiram; escurece |
| 22818–22838 | 221–241 | `$84`/`$A5` | `$73` do tecto passa a state 2 e desce |
| 23298–23348 | 701–751 | `$1EF`→0 | novos `$05` em (408,100), (383,94)…; luz volta |
| 23348–23378 | 751–781 | 0 | `$1D` volta (254,349)/(569,234), state 2; `$73` desaparece |

O boss é o **Pit of Ovununu** (área 8), que o port já tem em `dcpy/object.py` /
`docs/PIT_BOSS.md`; esta take é a referência visual para a fase do olho
vermelho e para os morcegos/fantasmas da área 7. O port já tem a troca de
visibilidade e um chase/contacto primeiro (`_dark_enemy_update`,
`check_dark_enemies.py`); faltam as máquinas de estados completas e a arte.

Para replay com objetos/PPU, usar o save state e `--shift -1`. O
`input_log` sozinho não recria o estado inicial (começa em 22 597, não no
boot).

## 14. Stage 1 inteiro: nova take e auditoria da antiga (2026-12-07)

Nova: `captures/stage1/rec_20261207_230457`, 20 481 frames, formato já
corrigido (**gframe 0**, frame0). Rota completa (passo 20):

| gframe | área |
|---|---|
| 560 | 80 (title/menu) |
| 860 | 0 (coliseu/Somulo) |
| 4340 | 17 (segundo coliseu) |
| 6520 | 1 (murkland cemetery) |
| 12140 | 2 (slope) |
| 14320 | 3 (abyss/Arma) |
| 20320 | **94 (mapa)** |
| 20480 | fim |

Antiga: `rec_stage1_trace/rec_20261102_193944`, 20 667 frames, formato antigo
(`frame=0,gframe=1`), logo **um frame atrasada**. O replay raw que estava na
documentação termina na área 3 (não chega ao mapa). Com `--shift -1` a mesma
take chega ao mapa:

| gframe | área |
|---|---|
| 620 | 80 |
| 1140 | 0 |
| 4640 | 17 |
| 6760 | 1 |
| 12080 | 2 |
| 14460 | 3 |
| **20400** | **94 (mapa)** |
| 20660 | fim |

As primeiras transições deslocam exactamente −1 frame; a área 3 varia 21
frames por RNG/input, mas a take antiga **não estava incompleta**: o replay é
que estava um frame tarde. Conclusão: a captura antiga é válida; só precisa
de `--shift -1` para replay exacto. Isto aplica-se a todas as takes anteriores
ao commit de alinhamento (`46eef8f`). Route/object samples continuam úteis;
conclusões que dependiam de timing de input (como a “morte” da
`level2_again`) não.

## 15. Take `stage3` (2026-12-17): ramo 10→12→14, morte/RETRY e o boss `$28` da área 14

`build-trace/captures/stage3/rec_20261217_203934`, **20 362 frames**, só input
(`frames/` vazio), formato já corrigido (gframe 0). Medida com
`scan_take.py --step 10`, `trace_stage.py replay --from 14000 --objects`,
`replay_capture.py` (frames 15000/16500/18000/19500/20150) e leitura directa
do pool em `ref_*.wram.bin`.

### 15.1 Rota

| gframe | área | tempo | nota |
|---|---|---|---|
| 10–500 | 0 | 8,2 s | boot |
| 510–850 | 80 | 5,7 s | ecrã de título |
| 860–4460 | **82** | 60,0 s | **ecrã de password** (grelha 4×4, END/EXIT) |
| 4470–4490 | 0 | 0,3 s | transitório da carga (o ecrã ainda é o password) |
| 4500–5080 | 94 | 9,7 s | mapa do mundo |
| 5090–6750 | **10** | 27,7 s | entrada do estágio III; x 0–1250 |
| 6760–10080 | **12** | 55,3 s | **morte em 8130**; retry; x 4–1500 |
| 10090–20190 | **14** | 168,3 s | travessia + **luta com o `$28`** (14820–~20000); sai para o mapa em 20200 |
| 20200–20360 | 94 | 2,7 s | mapa; fim da take |

A área 82 é de facto o ecrã de password (não gameplay): as 4×4 letras e o
cursor em forma de adaga por cima de END/EXIT aparecem em `ref_2000/3000/4475`.

### 15.2 Morte e RETRY (área 12)

- 8130: hp 0, state 16, em (595,174).
- 8220: sub 2; 8290: hp reposto a 6 (max); 8440: state 0; 8560: jogador em
  **(64,205)** — o spawn 0 da sala 12 — já state 2.
- Da morte ao controlo: **≈430 frames** (8130→8560).

Isto dá à take uma morte/RETRY real (a `check_death_menu` já usa `DC_KILL_AT`).

### 15.3 A luta da área 14 é o `$28`, não o `$58`

O pool (`trace_stage --objects` + WRAM) mostra, do início ao fim da luta:

| espécie | onde/papel medido |
|---|---|
| **`$28`** | 1 objeto, slot 8; record ROM em (1920,176) na área 14 (e 1920,192 na 50, 1920,176 na 51, 1920,200 na 68). Aparece em **14820** em state 0 → 0x10 (spawna 14 `$2A`), depois 0x2/0x4/0x6/0x8, 0xA, 0xC (sub 2/4/6), 0x12, 0x14 (sub 0/2/4/6), 0x16, 0x18. Desaparece em ~20280. |
| **`$2A`** | ~30 objetos vivos durante a luta (as chamas/partículas; 14 são criados de uma vez no state 0x10). |
| **`$4B`** | 1–2 objetos (fireballs/aves de fogo), a partir de 15380; states 0/2/4/6, sub 2. |
| `$48`, `$8B` | aparecem só em ~20000, no mesmo ponto (1849,208): efeito/morte. |

**`$58` não aparece em nenhum sample da take.** O `$58` do `BOSSES`
(injetado pela `boss_table` na sala 86) precisa de ser reexaminado; a luta da
floresta em chamas é o `$28` (hoje `unknown` no port). O `$28` também tem
record ROM nas salas 50 e 51 (as outras versões da floresta) e na 68.

A luta dura **≈86 s** (14820 → ~20000), HP do jogador 6→5→4→2, e termina com
a ida para o mapa (20200) e **hp reposto a 6**; o `$28` só é limpo em 20280.
A saída 14→94 **não existe em `room_area14.json`** (`transitions: []`): é uma
saída de "estágio concluído" depois da morte do `$28`, não uma porta.

### 15.3b A entrada na 14, a ignição e o tecto em chamas

- 10090: entra na 14 em (1508,76); 10160: ecrã preto (carga); 10320: a
  floresta ainda está verde; 10600: o ecrã passa todo a tons de vermelho
  (ignição); 14000: as copas do topo já ardem. Há uma acção com guião ao entrar
  (10210: state 30 sub 2, o jogador passa a (48,413); 10260: state 2) e o topo
  do cenário passa a ser a faixa de árvores em chamas, que impede voar alto;
  mantém-se até ao confronto com o `$28` (14820).
- A 50 (`stage3again`) não tem essa faixa: é a mesma sala já queimada
  (§17.3).

### 15.4 O que esta take não cobre

Só um ramo. Não passa por **11, 13, 15, 26, 50, 51 nem 16** — a take antiga do
estágio III (`rec_stage3_trace`) cobre 10→12→14→50→16→50. O resto do estágio
foi coberto pela `stage3-scula` (§16) e pela `stage3again` (§17).

Os estágios não são lineares (vários bosses e ramos por direção): a cobertura
tem de ser contada por **ramo/aresta**, não por estágio.

## 16. Take `stage3-scula` (2026-12-17): ramo 10→11→13→15→12 e a Scula na sala 13

`build-trace/captures/stage3-scula/rec_20261217_214720`, **18 889 frames**
(314,8 s), só input, gframe 0. Medida com `scan_take.py --step 10`,
`trace_stage.py replay --from 14800 --objects` (passo 20) e `replay_capture.py`
em 15700/16800/17600/18200/18560. O save do password tem **hp máximo 20**
(HUD com 20 orbes).

### 16.1 Rota

| gframe | área | tempo | nota |
|---|---|---|---|
| 10–500 | 0 | 8,2 s | boot |
| 510–840 | 80 | 5,5 s | título |
| 850–3630 | 82 | 46,3 s | ecrã de password |
| 3640–3660 | 0 | 0,3 s | transitório |
| 3670–4130 | 94 | 7,7 s | mapa |
| 4140–6020 | **10** | 31,3 s | |
| 6030–9460 | **11** | 57,2 s | hp 20→16 (quatro acertos) |
| 9470–12570 | **13** | 51,7 s | 1.ª passagem, pela parte de cima; hp 16→12; sai para 15 em (980,300) |
| 12580–13030 | **15** | 7,5 s | hp 12→20 em 12830 (x≈270) |
| 13040–13710 | **12** | 11,2 s | |
| 13720–14110 | **15** | 6,5 s | |
| 14120–18630 | **13** | 75,2 s | 2.ª passagem: **luta com a Scula** (≈15300–18370); sai para o mapa em 18640 |
| 18640–18880 | 94 | 4,0 s | mapa; fim 18889 |

### 16.2 Arestas novas / em falta no room JSON

- **10→11 em (904,413)**: o jogador está no chão e carrega **UP**
  (inputs 6017/6029; a área muda em 6030). `room_area10.json` **não tem esta
  transição** — só lista 18 e 12, ambas em (1264,104).
- 11→13 (1690,24), 13→15 (980,300), 15→12 (73,157), 12→15 (1308,396),
  15→13 (433,157): batem com o grafo extraído.
- **13→mapa em 18640 (1226,156)**: 270 frames depois de a hp voltar a 20
  (18370), **sem input** — saída automática depois da Scula; não existe em
  `room_area13.json` (só tem (15, 984, 296)).

### 16.3 A luta da Scula é na sala 13 (não na 26)

Pool durante a luta (slots 8/9/10):

| espécie | observação |
|---|---|
| `$7B` | 1 objeto, slot 8, começa em (1504,152); move-se entre x 1144–1520, y≈154–155; estados observados 0x1E, 0x1A, 0xE, 0x14, 0x4, 0x8, 0x12, 0x16, 0x18, 0x0, 0xC, 0x6. Depois da morte (18370) fica em state 0 sub 2. |
| `$7C` | 1 objeto, slot 9, sempre na mesma posição que o `$7B`; **state 0 em todos os samples**. |
| `$7F` | 1–2 objetos (state 6/8/C); desaparece em ~16900. |
| `$91` | fixo em (1225,106), state 2, durante toda a visita (por identificar). |

- Janela da luta ≈ **15300 → 18370** (~51 s): hits em 15580 (20→18), 17360
  (18→16), 17520 (16→14), 17930 (14→12); em **18370** hp 12→20 (boss morto);
  em **18640** área 94 (mapa).
- Capturas: 15700 (o boss grande à direita, na gruta), 16800 (forma clara
  enrolada + orbe branco + bola vermelha espinhosa), 18200 (forma alaranjada
  à esquerda com braço/garra esticado para o chão), 18560 (sala vazia).
- **O record ROM do `$7B` está na sala 13 em (1472,152)** (e na sala 74, no
  mesmo sítio). O `$7C` **não tem record ROM em nenhuma sala**: só existe na
  sala 26 porque a `boss_table` o injetou lá (e o `$7B` na 26 em (1320,154)).
  **A arena 26 da Scula é engano**; a luta real é a da 13, e o `$7C` deve ser
  criado pelo `$7B` (o pool mostra os dois vivos ao mesmo tempo, juntos).

### 16.4 O que falta do estágio III

As takes de 2026-12-17 (`stage3`, `stage3-scula` e `stage3again` — §17) mais a
antiga (`rec_stage3_trace`) cobrem o estágio III inteiro: 10, 11, 12, 13, 14,
15, 16 e 50. As salas 26 e 51 não são do estágio III (ver §17.4).

## 17. Take `stage3again` (2026-12-17): 10→12→50→16→50 e o fecho do estágio III

`build-trace/captures/stage3again/rec_20261217_223428`, **13 489 frames**
(224,8 s), só input, gframe 0; save com hp máximo 20 (como a `stage3-scula`).
Medida com `scan_take.py --step 10`, `trace_stage.py replay --from 9800`
`--objects` (passo 20) e `replay_capture.py` em 11500/12300/12900/13100.

### 17.1 Rota

| gframe | área | tempo | nota |
|---|---|---|---|
| 10–510 | 0 | 8,3 s | boot |
| 520–840 | 80 | 5,3 s | título |
| 850–3460 | 82 | 43,5 s | ecrã de password |
| 3470–3500 | 0 | 0,5 s | transitório |
| 3510–3990 | 94 | 8,0 s | mapa |
| 4000–5580 | **10** | 26,3 s | |
| 5590–7020 | **12** | 23,8 s | 12→50 em (1510,77) |
| 7030–9370 | **50** | 39,0 s | |
| 9380–9810 | **16** | 7,2 s | 50→16 em (1621,332); pickup `$2E` em (208,170) |
| 9820–13300 | **50** | 58,0 s | 16→50 em (75,156); **luta com o `$28`** ~11100–13040 |
| 13310–13480 | 94 | 2,8 s | mapa em (1982,205); fim 13488 |

### 17.2 O `$28` também é o boss da sala 50

- O `$28` entra no pool em ~11100 (state 8 em (2111,194)); estados 2, 4, 0xC
  (sub 4/6), 0x12 (sub 2), 0x14 (sub 4); chega a (1999,280).
- Hits: hp 20→19 em **11520**; hp 19→20 em **13040** (boss morto); **13310**
  área 94 (mapa). De novo **270 frames** entre o refill e o mapa — o mesmo
  intervalo da Scula (18370→18640) e da take `stage3` (18370→18640).
- A sala 50 tem o mesmo layout da 14 (2048×512), com `$28` em (1920,192) e o
  `$49` em (560,240); a 51 é outra cópia (2048×512) com `$28` em (1920,176).
- Captura 12300: a chama grande à direita, na clareira da floresta.

### 17.3 O destino da porta de 12 (e de 16) depende do estado do jogo

A **mesma** porta de 12 (x≈1510, y≈77) leva a **14** na take `stage3` e a
**50** nesta: a `stage3` (save hp 6) fez 12→14; esta (hp 20) faz 12→50. O mesmo
em 16: o room JSON tem 16→14 em (72,152) e esta take faz **16→50** em
(75,156). A 14, a 50 e a 51 são versões da mesma sala da floresta (o `$28` é o
boss nas três). `room_area50.json` não tem transições nenhumas e
`room_area12.json` só lista 14 e 15.

**O critério, dito pelo utilizador (2026-12-17):** a porta escolhe **14
enquanto o `$28` ainda não tiver sido enfrentado; 50 depois** — não importa se
o jogador ganhou ou perdeu. A **14** é a floresta a arder: ao entrar há uma
pequena acção com guião (a ignição) e o tecto do cenário são as árvores em
chamas, que **impedem voar alto** até ao confronto. A **50** é a mesma sala
depois do incêndio: as copas em chamas já não existem, é o que sobrou do fogo.
O port tem de guardar esta flag no save e aplicá-la ao destino das portas de
12 e de 16 (14 na 1.ª vez, 50 nas seguintes).

### 17.4 Estágio III fechado nas três takes

As três takes de 2026-12-17 (`stage3`, `stage3-scula`, `stage3again`) cobrem
**10, 11, 12, 13, 14, 15, 16 e 50** — o estágio III inteiro. As salas **26 e
51**, que o plano listava como "faltam", não pertencem às rotas do estágio:
- 26 (2048×256; 42 `unknown`, sobretudo 38 `$9C`, e 12 `$10`) nunca é visitada
  em nenhuma take; os records `$7B/$7C` que lá estão são da `boss_table`
  (enganada — a Scula real é a sala 13, §16.3).
- 51 (cópia da 14) nunca é visitada.
Não pedir takes destas duas.
