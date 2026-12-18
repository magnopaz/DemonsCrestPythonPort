# Placar do 1.0 — medido por `tools/finish_status.py`

*Snapshot de 2026-12-17. Os portões são os de `docs/FINISH_PLAN.md` §3; re-correr `python3 tools/finish_status.py` depois de cada sessão.*

## Portões

| portão | estado | números |
|---|---|---|
| G1 regressão verde | PENDENTE | áudio: 9/17 faixas com WAV, 22 mappings pending |
| G2 mundo | PENDENTE | 113 salas: 69 playable, 44 partial; 45 com problemas; 48 sem BG2; 43 com colisão <8%; 3 objectos fora do mundo |
| G3 sem placeholders | PENDENTE | 555/862 registos unknown; 62 espécies com unknown (53 sem handler, 9 já portadas mas ainda em unknown); 27/82 espécies tipadas |
| G4 bosses fiéis | 3/19 ok | 8 parciais, 5 AI genérica, 2 sem handler, 1 placeholder |
| G5 áudio do ROM | 9/17 WAV | faltam 8: music_title, music_dark_forest_cave, music_poseidonia_depths, music_mountains, music_mountains_valley, music_phalanx, music_demon_hideout, music_ending |
| G6 história e menus | 1/9 | ver a lista abaixo |
| G7 rota real sem hooks | PENDENTE | `tools/check_full_route.py` não existe |

## G4 — bosses e lutas

| luta | espécie | salas | estado | nota |
|---|---|---|---|---|
| Somulo | `$33` | 0 | ok | guião medido |
| Belth | `$68` | 9 | ok | máquina da ROM; falta arte |
| Poço de Ovununu | `$69/$6B/$6C` | 8 | ok | falta arte e lock; sub 4 = tabela medida |
| Arma 1 | `$A5 f0` | 3 | partial | estados 16-22 + chooser |
| Arma 2 | `$A5 f2` | 23 | partial | estados 16-22 + chooser |
| Arma 3 | `$A5 f4` | 36,67 | partial | estados 16-22 + chooser |
| Hippogriff 1 | `$09 f0` | 1,73 | partial | AI manual; variantes não se distinguem |
| Hippogriff 2 | `$09 f2` | 20 | partial | AI manual |
| Hippogriff 3 | `$09 f4` | 37 | partial | AI manual |
| Phalanx 1 | `$86` | 42,75 | partial | AI manual; $88 em falta |
| Phalanx 2 | `$8D` | 42,75 | partial | AI manual |
| Scula | `$7B/$7C/$7F` | 13 | unported | take stage3-scula; $7B tem record ROM na 13 |
| Flame Lord ($28) | `$28` | 14/50/51/68 | unported | takes stage3/stage3again; $58 (86) a confirmar |
| Holothurion | `$6F` | 52 | generic |  |
| Ovnunu $16 | `$16` | 54 | generic |  |
| Crawler | `$82` | 68 | generic |  |
| Flame Lord $58 | `$58` | 86 | generic | boss_table a confirmar |
| Dark Demon | `$BC` | 90 | generic |  |
| Grewon | `$13` | 30/41/71 | placeholder | 3 registos unknown |

## G6 — história e menus

| item | feito | nota |
|---|---|---|
| Intro/coliseu encenada | não | captura initial_cutscene existe |
| Ending bad | sim |  |
| Ending normal | não | sem take |
| Ending good | não | sem take |
| Ending true | não | sem take (Dark Demon) |
| Falas de morte do Phalanx | não | texto na ROM; take de encenação em falta |
| Créditos | não |  |
| NPCs/lojas revistos | não | varredura por fazer |
| Password retail | não | timebox 2 sessões; codec nativo ok |

## G5 — faixas em falta

`music_title`, `music_dark_forest_cave`, `music_poseidonia_depths`, `music_mountains`, `music_mountains_valley`, `music_phalanx`, `music_demon_hideout`, `music_ending`

Mappings que ainda caem no sintetizador (22): area 22, area 26, area 30, area 50, area 52, area 58, area 60, area 62, area 64, area 66, area 68, area 74, area 76, area 78, area 80, area 82, area 86, area 88, area 90, level VI, level VII, level VIII

