# Plano para terminar o port — 2026-12-17

*Análise do estado e plano de fecho do jogo original. Números medidos nesta
data com `tools/report_coverage.py`, `tools/audit_campaign.py`,
`tools/species_census.py`, `tools/check_audio_assets.py` e
`tools/run_regression.py` (394 s). Este documento não substitui o
`NEXT_STEPS.md` (referência por item) nem o `SESSION_HANDOFF.md` (estado da
última sessão): é a ordem para **fechar** a campanha original.*

---

## 0. Veredicto

O projecto não está bloqueado. O motor está completo e a regressão está verde
excepto um único ponto (áudio). O que resta é **conteúdo**, e o conteúdo que
resta é largo: 53 espécies sem handler (421 registos), sete bosses com AI
genérica, oito faixas de música, quatro endings por encenar e um mundo que só
foi verificado até meio.

A sensação de estagnação tem uma causa concreta: a unidade de trabalho é "a
próxima espécie", não "fechar um estágio". Em seis semanas fecharam-se sete
espécies e três bosses, mas **nenhum estágio ficou 100%** — logo o jogo nunca
parece mais perto do fim. O plano abaixo troca isso por entregas fechadas por
estágio, limita o custo de cada item e ataca primeiro o que ainda não foi
medido.

---

## 1. Estado medido (2026-12-17)

### 1.1 Regressão

- `DISPLAY=:99 .venv/bin/python tools/run_regression.py` → **FAIL**, só em
  `audio: asset/playback/determinism check failed`. Os restantes 33 checkers
  e todos os demos passam; 394 s (~6,5 min) com `DC_NO_RENDER=1`.
- O vermelho é permanente e **esconde regressões novas**: o resumo é sempre
  `FAIL` e a lista de `FAIL mapping:` repete-se todos os dias.

### 1.2 Cobertura

| item | valor |
|---|---|
| salas extraídas | 113 (playable 69, partial 44, empty 0) |
| salas com BG2 | 65 / 113 |
| salas com problema estrutural (audit) | 45 |
| objectos colocados / ROM | 853 / 853 (100%) |
| espécies com handler (`SPECIES_KIND_MAP`) | 20 / 80 |
| registos `unknown` (placeholder) | 552 |
| **espécies sem handler real** | **53 espécies / 421 registos** |
| top 20 por registos | 342 registos (**81%**); as outras 33 somam 79 |
| espécies com hitbox / row de dano | 39 / 80 |
| sheets de espécie | 34 |
| objectos fora do mundo | 3 |

Nove espécies já portadas continuam tipadas `unknown` no extractor (`$05`,
`$1D`, `$61`, `$63`, `$68`, `$69`, `$6B`, `$6C`, `$73`). O contador oficial
(552) inclui-as; reclassificá-las é trabalho de F0/F1, não de gameplay.

As salas com mais placeholders: 26 (42), 30 (25), 29 (24), 25 (21),
19 (21), 18 (18), 14 (18), 51 (17), 39 (17), 23 (16), 9 (14), 10 (12),
40 (11), 11 (11), 50 (10), 41 (9), 80 (8), 37 (8), 42 (7).

### 1.3 Bosses (19 lutas)

- **Somulo** (`$33`, área 0): guião medido, ok.
- **Belth** (`$68`, área 9): máquina da ROM portada; falta arte.
- **Poço** (`$69/$6B/$6C`, área 8): abertura, olhos, fecho e lock da arena
  (8→7 fechada durante `pit_fight`) portados; falta arte; `sub 4` mantém a
  tabela medida (2 px de erro). Belth (área 9) não tem transições nem gate.
- **Arma** (`$A5`, áreas 3/23/36/67): estados 0–14 e 24 da ROM; faltam 16–22
  e o chooser (`$809D8E` por descodificar).
- **Hippogriff** (`$09`, áreas 1/20/37/73): AI manual; as três variantes de
  flags não se distinguem. **Phalanx** (`$86`/`$8D`, áreas 42/75): AI manual
  aproximada; o enxame `$88` não está portado.
- **AI genérica "voa e dispara"** (o ramo `else` de `OBJECT_BOSS`):
  Holothurion `$6F` (52), Ovnunu `$16` (54), Crawler
  `$82` (68), Flame Lord `$58` (86, a confirmar — ver `$28`), Dark Demon `$BC` (90). Têm HP e dano da
  tabela, mas o combate é inventado.
- **Scula** (`$7B` + `$7C` + `$7F`): a take `stage3-scula` (2026-12-17) mostra a
  luta na **sala 13**, ao fundo à direita (record ROM do `$7B` em (1472,152)).
  O `$7C` não tem record ROM (só existe na 26 pela `boss_table`): **a arena 26
  da Scula é engano** (a 26 nem é do estágio III); o `$7B` também tem record na
  sala 74. Sem handler.
- **`$28` (áreas 14/50/51/68)**: o boss da floresta em chamas (as takes
  `stage3` e `stage3again` de 2026-12-17 mostram a luta inteira: `$28` + 14
  `$2A` + `$4B`, e a saída para o mapa). Está `unknown` no port; **a luta não
  usa o `$58`**, por isso o `$58` da `boss_table` (86) deve ser reexaminado.
  14, 50 e 51 são a mesma arena em versões diferentes: **14 na 1.ª vez** (com a
  acção de ignição ao entrar e o tecto de árvores em chamas, que impede voar
  alto) e **50 depois de o boss ter sido enfrentado** (ganhe ou perca — a
  floresta já queimada, sem fogo no tecto). O critério é uma flag de save; o
  port tem de aplicar ao destino das portas de 12 e 16 e o tecto da 14.
- **Grewon** (`$13`, áreas 30/41/71): ainda placeholder (3 registos).

### 1.4 Áudio

- 17 faixas definidas em `tools/audio/music_tracks.json`; **9 têm WAV**.
  Faltam: `music_title`, `music_dark_forest_cave`, `music_poseidonia_depths`,
  `music_mountains`, `music_mountains_valley`, `music_phalanx`,
  `music_demon_hideout`, `music_ending`.
- SFX: 3 capturados (jump, shoot, pickup); 4 ainda sintetizados (land, break,
  hurt, enemy-hit).

### 1.5 História e menus

- Intro/cutscene: captura existe (`captures/initial_cutscene`, 14 935
  frames), não encenada.
- Endings: só o **bad** tem cenografia (voo + retrato + páginas). Faltam as
  falas de morte do Phalanx, o texto depois de `$81:8DF2` e a cenografia de
  normal/good/true (nem há takes deles).
- Password retail: algoritmo por descobrir; codec nativo funciona.
- Lojas/NPCs/diálogos: existem; falta varredura de completude (o `$96` só
  está colocado numa sala).

### 1.6 O maior risco: o mundo de trás

- **43 salas com <8% de colisão, 40 delas a 0%**; 17 têm 0 colisão e 0
  objectos (56–63, 76–91, 94–112). Parte são arenas/interiores legítimos
  (os dados da ROM são mesmo zero); mas as salas de plataformas dos estágios
  V–VIII **nunca foram pisadas por uma take**. Não se sabe se estão completas.
- 48 salas sem BG2 tilemap.
- As takes existentes cobrem bem I–IV e partes de V. **Estágio III completo**
  nas três takes de 2026-12-17 (`stage3` 10→12→14 com o boss `$28`; `stage3-scula`
  10→11→13→15→12 com a Scula na 13; `stage3again` 10→12→50→16→50) mais a
  antiga (10→12→14→50→16→50): áreas 10, 11, 12, 13, 14, 15, 16 e 50. As salas
  26 e 51 não são do estágio III (26 tem $9C/$10 e nunca é visitada; 51 é
  cópia da 14). Não há takes de 28–35, 43–45, 53, 56–90, nem dos endings
  normal/good/true. **Os estágios não são lineares**: são grafos com ramos e
  bosses múltiplos — a cobertura conta-se por ramo/aresta.

---

## 2. Porque é que parece não evoluir

1. **O custo por espécie domina.** Uma espécie = disasm + transcrição + arte +
   checker ≈ 1 sessão. 53 espécies ≈ 2 meses de sessões. Com o ritmo real
   (117 commits em 14 dias activos desde 3 Nov, ~2 dias/semana) isso são ~6
   meses só nesta frente.
2. **Não há entregas fechadas.** O `NEXT_STEPS` é uma fila por dependência, e
   cada sessão pega o item seguinte: nunca há um "estágio II jogável de ponta
   a ponta sem placeholders" para mostrar.
3. **O pronto é frouxo.** `check_playthrough` e `check_campaign` passam com
   `DC_BOSS_DEFEATED` e com boss de AI genérica; nada mede placeholders nem
   bosses falsos. O progresso não cabe numa linha.
4. **O áudio tapa tudo.** Um vermelho conhecido faz o resumo ser `FAIL` e
   esconde falhas novas.
5. **Deriva de âmbito.** Editor (features #1–#7), docs de investigação e
   sistemas raros ($B0, salas 91–112) consumiram sessões sem mover a
   campanha. É trabalho bom, mas não é o caminho para fechar o jogo.
6. **O fim do jogo é o menos medido.** 43 salas de colisão ~0 e 53 espécies
   concentram-se em V–VIII, onde quase não há takes. O risco aparece tarde.

---

## 3. Definição de terminado (1.0)

"Terminado" = campanha original completa, de arranque a frio aos créditos, sem
hooks de desenvolvimento. Conteúdo expandido fica para depois.

- **G1** Regressão 100% verde (0 falhas conhecidas, sem PENDING), < 7 min.
- **G2** 113/113 salas carregam, têm chão/pisos utilizáveis e são
  atravessáveis; `audit_campaign.py --strict` sem erros; 0 objectos fora do
  mundo.
- **G3** 0 registos `unknown`/placeholder em salas da campanha (allowlist só
  para ecrãs de sistema, se se confirmar que não são jogo).
- **G4** 19/19 lutas com AI da ROM (ou medida na take), HP/dano da tabela,
  lock da arena e morte → gate/ending; 0 bosses na AI genérica.
- **G5** 17/17 faixas + 7 SFX; 0 fallback para o sintetizador.
- **G6** Intro + coliseu + 4 endings + créditos; diálogos completos; password
  retail (ou decisão escrita de manter o codec nativo).
- **G7** Uma take real (input log) do início ao fim sem `DC_*` que não sejam
  `DC_RUN_FRAMES`/traces: `tools/check_full_route.py` verde.

---

## 4. O plano

### F0 — Baseline e placar (1 sessão)

- `tools/finish_status.py`: um comando imprime G1–G7 com números (lidos dos
  assets/docs, sem estimativas) e escreve `docs/FINISH_STATUS.md`. É o
  "quanto falta" oficial; o `report_coverage.py` continua para a cobertura.
- `check_audio_assets.py`: separar **FAIL** (asset inválido) de **PENDING**
  (faixa mapeada sem WAV, lista explícita). A regressão fica verde com o
  contador de pendências visível; `--strict` (para o release) exige 0.
- Limpar docs velhos: README diz "17 WAVs", `PROJECT_STATE.md` é de 2026-11-03
  e manda ler o handoff; `NEXT_STEPS` aponta para este doc na linha 1.
- Congelar features do editor e docs de análise até G1–G6.
- Reclassificar as 9 espécies já portadas em `SPECIES_KIND_MAP` (com os
  checkers delas) para o placar deixar de contar 134 registos já feitos.

**Aceitação:** regressão verde; `finish_status.py` corre e mostra o estado
real; contador de slots 552 → ~418 depois da reclassificação.

**Estado (2026-12-17):** feito — `finish_status.py` + `docs/FINISH_STATUS.md`;
`check_audio_assets.py` com PENDING/`--strict` (regressão PASS, 448 s, com 22
mappings PENDING; playback passa a escolher a área mapeada e corre 12 000
frames sob `DC_NO_RENDER`); README, `PROJECT_STATE.md` e `AUDIO_PLAN.md`
arrumados. A reclassificação das 9
espécies passa para o início de F1 (mexe no extractor e no dispatch do
`objects_init`, não é só placar).

### F1 — Estágio II a 100% (5–7 sessões) — a prova do método

É o estágio com takes completas e bosses já portados. Só faltam **4 espécies
/ 22 registos**: `$7D` (áreas 6/7, 8 registos), `$65` (9, 8), `$79` (9, 5),
`$74` (9, 1).

**Feito (2026-12-18):** reclassificação das 9 espécies já portadas em
`SPECIES_KIND_MAP` (`$05 $1D $61 $63 $68 $69 $6B $6C $73`, todas `enemy` — não
`boss`, senão `check_boss_hp` esperava um `OBJECT_BOSS` no trace) e dispatch
por espécie antes do tipo em `objects_init`; `$68` ficou fora de tipo `boss`
e a sonda do placeholder de 84 (`$86` boss_table) foi revertida a `unknown`;
o afloramento fora-do-mundo `$61` da 31 passou a ser reportado como
"stray" pelo `audit_campaign.py` (qualquer registo ROM fora do mundo é
inerte, seja qual for a espécie). `check_objects` 29/80 handlers, `unknown`
555 → 421, 53 espécies com placeholder; `finish_status.py` regenerado.
Falta: `$74` (2 registos: áreas 9 e 64; boss de 18 estados com filhos `$75/$76/$77/$78/$39`; análise em `docs/BOSS_74.md`), filho/estado 8 do `$65`, arte, lock; `tools/check_stage.py` criado e a falhar só no `$74`.

**Feito (2026-12-18):** `$7D` portado — `_spawn_zombie`/`_zombie_update` com os
6 estados do `$83:E43A` e animações medidas por poll de WRAM; `check_zombie.py`
(unidade+runtime) na regressão; `SPECIES_KIND_MAP 0x7D=enemy` (16 registos;
handlers 30/80, unknown 405). Abertos: variante B da área 41, `$7E`, arte.
**Feito (2026-12-18, 2):** `$65` portado — `_spawn_bonehands`/`_bonehands_update`
(estados 0/2/4/6, bins 6/56/96/120 → zonas da tabela `$DD1F`, suporte `$AA6F`),
`check_bonehands.py` na regressão; 22 registos; handlers 31/80, unknown 383.
Abertos: estado 8 (filho `$AA57`), arte, sons.
**Feito (2026-12-20, 3):** `$79` portado — `_spawn_spike`/`_spike_update`
(estados 0/2/4/6/8, sonda a 16 frames, lançamento, reacção de acerto normal
/time forte, estilhaços `$7A`); `check_skull79.py` na regressão; 35 registos
retipados; handlers 32/80, unknown 383 → 348. Abertos: arte, sons, cursor
`$0F/$0E`; falta `$74` (2 registos).

- Portar as 4 espécies com arte cozida das takes existentes (boneyard, dark
  catacombs) e um checker por espécie.
- Arte do Belth e do poço ($69/$6B/$6C/$6C satélites/$6C central); lock das
  duas arenas (Belth e poço).
- `sub 4` dos olhos fica em dívida documentada (2 px, tabela medida).
- `tools/check_stage.py --areas 4,5,6,7,8,9,46,47,48`: 0 `unknown`, transições,
  bosses, portas. **Criado (2026-12-20):** verifica ficheiros/campaign kind,
  registos in-world desconhecidos, transições/gate, contracto das 6 portas
  medidas, bosses suportados (Belth 21 âncoras, poço 1/1/11, `$96`) e boot
  headless por sala. Estado actual: só falha em `area 9: $74@(1984,384)`.

**Aceitação:** take do estágio II de ponta a ponta sem um placeholder; checker
verde; **medir o custo real** (sessões/espécie) e ajustar F3.

### F2 — Mundo verificado (3–5 sessões + takes)

- Classificar as 43 salas de colisão baixa: legítimas (arenas, interiores,
  ecrãs de sistema) vs extração errada. Para as duvidosas (V–VIII), uma take
  → `scan_take.py`/`replay_capture.py` → corrigir.
- BG2 das 48 salas sem tilemap a partir das takes (generalizar
  `bake_dark_room.py`/`capture_live_species.py`): uma passagem por take.
- Posições dos 3 objectos fora do mundo; `audit_campaign.py --strict` verde.

**Aceitação:** G2; lista escrita das salas cuja colisão é zero por dados da
ROM (e porquê).

### F3 — Espécies em lote (20–28 sessões)

- **Lote A** — as 15 restantes do top-20 (as 4 do estágio II saem em F1):
  ​`$50` (41), `$9C` (38), `$71` (26), `$20` (18), `$B0` (18), `$93` (17),
  `$12` (17), `$06` (16), `$70` (14), `$30` (12), `$3E` (9), `$66` (8),
  `$15` (8), `$22` (8), `$25` (7) ≈ 320 registos.
- **Lote B** — as 30 espécies de ≤4 registos (79 registos), por ordem de
  aparecimento; as de 1 registo por último.
- Ferramentas: `bake_species_from_take.py` — cozer OAM/estados a partir das
  takes em vez de injecção (a injecção falha em `$9C/$79/$73/$70/$30`). Um
  baker por take serve todas as espécies dessa take.
- Regra de custo: **1 sessão por espécie**; se estourar, parqueia e passa à
  seguinte (a fila não para). Cada lote fecha com "0 placeholders no estágio
  X" + checker.

**Aceitação:** G3 no estágio fechado; dívida escrita (porque parqueou, que
medida falta).

### F4 — Bosses a sério (10–14 sessões)

Ordem: **`$28` (14/50/51/68 — primeiro, a take `stage3` já tem a luta)** →
**Scula `$7B/$7C` (13 — a take `stage3-scula` já tem a luta)** → Holothurion
(52) → Ovnunu `$16` (54) → Crawler (68) → Flame Lord `$58` (86; confirmar se é
boss ou engano — ver `$28`) → Dark Demon (90) → Phalanx `$86/$8D` + `$88` →
variantes do Hippogriff (flags 2/4) → Arma 16–22 + chooser → Grewon `$13`.

Cada um: take/save do combate → `measure_*.py`/trace → handler + arte →
`check_<boss>.py` (fases, dano por forma, morte, gate/ending, lock). Sem take
da luta, pedir primeiro (ver §5).

**Estado do mundo do `$28`** (medido nas takes de 2026-12-17): flag de "boss
já enfrentado" (ganhe ou perca) no save; portas de 12 e 16 → **14** antes,
**50** depois; a 14 tem a acção de ignição ao entrar e o tecto de árvores em
chamas que limita o voo até ao confronto; a 50 não. A morte do `$28` repõe o
hp e devolve ao mapa **270 frames** depois (igual nas três takes).

**Aceitação:** G4; `BOSS_STATUS` no placar sem nenhum "generic".

### F5 — História e apresentação (5–7 sessões)

- Intro/coliseu: `captures/initial_cutscene` (texto já em
  `text_strings.json`; as 6 páginas + arte das pedras/estátuas).
- 3 endings em falta + falas de morte do Phalanx + texto pós-`$81:8DF2` +
  créditos.
- Lojas/NPCs completos; subscreen/talismãs com os efeitos confirmados.
- Password retail: timebox 2 sessões; se não sair, fica escrito como decisão
  (codec nativo mantém-se).

**Aceitação:** G6 (com a decisão do password registada).

### F6 — Áudio (2–4 sessões, em paralelo)

- 8 faixas: takes/saves nas salas raw 22/26/30, 50/52, 58–68, 74–86, 88/90 e
  ending; `save_from_take.py` + `make_music_asset.py --use-capture`.
- 4 SFX: capturar na take com HP/evento correlacionado (`land`, `break`,
  `hurt`, `enemy-hit`); o pipeline de captura já existe.
- `check_audio_assets.py --strict` verde.

**Aceitação:** G5.

### F7 — Fecho e release (4–6 sessões)

- `tools/check_full_route.py`: takes reais reproduzidas de ponta a ponta sem
  hooks.
- CI (regressão + strict + audit), build Windows, packaging com extracção da
  ROM pelo utilizador; docs finais (README, GAME_GUIDE, esta definição de
  terminado).
- Varrer `DC_*` de teste do fluxo normal; substituir o que resta de
  placeholder.

**Aceitação:** G1–G7 numa execução de CI.

**Total: ~50–70 sessões.** A 2 sessões/semana: 6–7 meses; a 3–4: 4 meses.
F3 é o sorvedouro; o limite por espécie e a arte por take são o que o
controla.

---

## 5. Caminho crítico: takes que faltam (pedir já)

O que existe cobre I–IV e partes de V. **O estágio III está fechado** pelas
três takes de 2026-12-17 (10, 11, 12, 13, 14, 15, 16, 50; §17.4 do TAKES.md).
Sem takes, cada boss/sala custa 2–3× (disasm às cegas). **Os estágios não são
lineares** (vários bosses e ramos conforme a direção): o pedido é por ramo, não
por estágio. Pedidos concretos, pela ordem do plano:

| take | conteúdo |
|---|---|
| estágio V (48–57) | Poseidonia inteira, incluindo o boss 52 (Holothurion) e a câmara 54 (`$16`) |
| estágio VI (58–73) | montanhas/palácio de gelo; bosses 68 (Crawler) e Grewon (30/41/71) |
| estágio VII (74–87) | fortaleza do Phalanx; boss 86 (Flame Lord), corredores 107/108, câmara 42 (2ª forma do Phalanx) |
| estágio VIII (88–90) | esconderijo, boss 90 (Dark Demon) |
| endings | normal, good e true (um save/take por variant, até aos créditos) |
| créditos | a sequência final a seguir a um ending |

Formato: `tools/record_take.sh --name <nome>` (input-only chega). Para cada
boss, 20–30 s de luta a mostrar os ataques; se possível uma morte.

---

## 6. Primeiras três sessões (amanhã)

1. **F0** — `finish_status.py`, separar PENDING de FAIL no áudio, limpar docs,
   reclassificar as 9 espécies já portadas.
2. **F1** — `$7D` (áreas 6/7): a única espécie das catacumbas escuras; a take
   existente cobre a área 7.
3. **F1** — `$65`, `$79`, `$74` (área 9, boneyard) + arte das takes; locks e
   arte do Belth/poço.

Depois: fechar F1 com o `check_stage.py` e só então começar F3.

---

## 7. Regras (o que muda daqui para a frente)

- Uma entrega = **um estágio/sistema fechado** com checker; nada de "a
  próxima espécie" solta.
- Cobertura de rotas **por ramo/aresta** do grafo do estágio (os estágios têm
  vários bosses e caminhos), não "estágio feito" a olho.
- Orçamento de **1 sessão por espécie**; excedeu, parqueia e fica em dívida
  escrita.
- **Arte sai das takes** (um baker), não de injecção por espécie.
- **Nenhum boss passa por pronto com AI genérica**: `BOSS_STATUS` no placar
  lista cada luta como ROM / measure / generic.
- Áudio pendente conta como **PENDING visível**, não como FAIL que tapa tudo.
- Se um estado não tem take nem ROM medido, **não se inventa**: fica em
  dívida documentada.
- Editor e docs de análise: congelados até 1.0 (só bugs que bloqueiem o jogo).

---

## 8. Riscos

- **Salas de V–VIII com colisão 0** (43 salas): se forem de plataformas, é
  re-extração; é o maior risco de calendário → F2 numa frente paralela a F1.
- **Takes**: sem elas, F3/F4 ficam 2–3× mais lentos → o pedido da §5 é o
  primeiro e-mail da F0.
- **F3**: 49 espécies; se o custo médio passar de 1 sessão, cortar para o
  Lote A e aceitar dívida nas de 1 registo.
- **Scope creep** (password retail, editor, conteúdo expandido): timebox ou
  adiar.
