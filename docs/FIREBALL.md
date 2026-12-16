# Fireball do jogador — geografia na ROM (2026-11-19)

Fonte: `PORTING_NOTES.md` do recomp (secção widescreen, Fase 5/6) +
disassembly confirmado por mim com `disasm_range.py`.

## Factos medidos/confirmados

1. **O fireball É um objecto do pool** ($1080+stride). As notas do
   widescreen localizaram-no com um WRAM watch nas flags em `$1080`.
   Consequência: **o blob do `trace_stage --objects` vê os tiros** —
   qualquer take futura com tiros reais é legível SEM ferramenta nova.
2. **Spawn: `$A91D`** (phantom arm `SpawnFireball_$A91D` no cpu_trace.c
   do oracle, linha 1644).
3. **Despawn autêntico**: o teste "está no ecrã?" em `$82:E6AC`
   (`and #$FF00` — só mantém enquanto o byte alto de x é zero, x∈[0,255]).
   Fora → killer block **`$82:E49E`**: `lda #$08; sta $00; rts`
   (estado 8 = morto). Reprodução do dono: o tiro morre em
   **dx=+257 / dx=-1** (bordas nativas). Confirmado no disasm:
   `$82:E499 jsr $E6AC; bcs $E4A3` (continua vivo) / `E49E` (mata).
4. **Voo** (`$82:E4A3`+): `jsl $809481` (`$94D3` lê o atributo do tile em
   `$0016`); quando `$0016` é `$1C` ou `$1D` chama `$82877B` com espécie
   `$05`, variante `$03=0` (`$1C`, chama simples) ou `$03=1` (`$1D`, pai que
   larga os 4 embers `$CAE7` a cada 8 frames) na posição do projétil, sem o
   consumir; `$E4CB`: timer `$3A` decresce em 8-bit.
5. **O teste de acerto tiro↔inimigo NÃO está extraído** — deve estar
   dentro de `$809481` ou no despacho seguinte. Próximo passo.

## rec_kill_enemies: porque não deu geometria (medido, não assumido)

Os presses do botão de tiro (bit 8 do input log) caem TODOS em
**estado 2 do jogador** — (128,128)/(184,172), ecrãs 82/83/0 em modo
menu: g10424, g10539, g11095, g11195, g12042, g12172, g12341,
g12423, g14104, g14172. Em estado 2 o jogo ignora o botão —
**nenhum fireball nasce** (scan WRAM diferencial $0000-$8000 com banda
1..0x800/frame: zero palavras a mover à velocidade de tiro nos frames
dos disparos; duas corridas). Os ecrãs da galeria **mostram** inimigos
(por isso parecem cenários), mas são pré-visualizações congeladas.

## Take que fecha a convenção do acerto

Sala normal (área 2 esqueletos / área 10 ogres), inimigo **no chão**,
encarado, um tiro de cada tipo, 2-3 s cada. O `--objects` vê o fireball
nascer/voar/morrer no pool; o frame do impacto + posição do inimigo dá
a caixa de acerto autêntica. Receita completa no SESSION_HANDOFF.md.

## Fechado a 2026-12-05: o tiro é o objecto `$40` e o acerto é a soma das metades

A take nova não foi necessária: `save0` (área 2) + input sintético via
`set_controller` pôs o jogador à frente das colunas `$2C` e um
`block_watch_arm` no alvo capturou o acerto (detalhe em
`docs/COMBAT_HIT.md` §2/§7).

- O tiro é o objecto do pool **espécie `$40`, slot 0**; o segundo `$40` que
  nasce ao lado é a partícula da trilha (fica estático e morre logo). O
  primeiro move-se a **3 px/frame** (`0x0300`), como o port.
- **Spawn medido**: `(player.x ± 18, player.y - 8)` (dois disparos:
  +17.9/−8.3 e +18.7/−8.4). O port usava 10/−18; corrigido em
  `dcpy/projectile.py`. O offset X grande é a boca do sprite, não o centro.
- O hitbox do tiro é o registo `$81:D614` = **4x4** (meias-metades); o alvo
  contribui com o registo `$81:+$28` (ex.: ghoul `$67` = 8x15, coluna `$2C`
  = 8x24). O teste é `|dx| < 4+alvo.half_w` e `|dy| < 4+alvo.half_h`.
- O dano é uma row de **bytes** no banco `$81` em `alvo.$2E`, indexada por
  `atacante.$36` (fireball = 0); HP do alvo em `$36`, e `0xFF` = invulnerável.
  Foi por isso que a take antiga das colunas `$2C` não mostrava clarão: o HP
  do `$2C` é 255.

O port já usa a geometria (`dcpy/hitboxes.py`, `assets/generated/hitboxes.json`,
`tools/dc_extract/extract_hitboxes.py`) e os dez bytes da row de dano para
inimigos nativos (as colunas de `dcpy/bosses.py`, 0=imune), com o checker
`tools/check_hit_geometry.py`. Os bosses continuam com a tabela do
`boss_hp.txt`; ver `docs/COMBAT_HIT.md` §3.

## Ferramenta desta sessão

`tools/oracle/find_projectiles.py` — diferencial WRAM entre janela com
disparos e baseline calma; endereçamento do debug server é **16-bit
apenas** (banco $7E; `$7F` inacessível; comprimento em DECIMAL).
