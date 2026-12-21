"""Level object pool, spawn rules and per-species AI (port of object.c).

The pool keeps 41 reusable slots (the ROM's $1080..$1D4F); ``events`` carries the one-frame flags the
audio/HUD layers consume, and the boss bookkeeping mirrors the C struct. All
positions are 8.8 fixed point, exactly like the native port, so every spawn,
hop, bob and projectile speed keeps the ROM's numbers.
"""

from __future__ import annotations

import math
import re
from types import SimpleNamespace

from . import enemy_defs, hitboxes
from .bosses import BossDamage, boss_damage, boss_hp

from .consts import (
    CREST_TIME, CREST_ULTIMATE, LEVEL_OBJECT_BOSS,
    LEVEL_OBJECT_ENEMY, LEVEL_OBJECT_NPC, LEVEL_OBJECT_PICKUP_CREST,
    LEVEL_OBJECT_PLATFORM, LEVEL_OBJECT_TALISMAN, LEVEL_OBJECT_UNKNOWN,
    LEVEL_OBJECT_URN,
    OBJECT_BOSS, OBJECT_CREST_ITEM,
    OBJECT_ENEMY, OBJECT_ENEMY_SHOT, OBJECT_EVENT_BOSS_DEFEATED,
    OBJECT_EVENT_BREAK, OBJECT_EVENT_CREST_PICKUP, OBJECT_EVENT_ENEMY_HIT,
    OBJECT_EVENT_ENEMY_SHOOT,
    OBJECT_EVENT_FIRE_PIECE, OBJECT_EVENT_PICKUP, OBJECT_EVENT_TALISMAN,
    OBJECT_NONE, OBJECT_NPC, OBJECT_PICKUP, OBJECT_PLATFORM, OBJECT_POOL_SIZE,
    OBJECT_TALISMAN, OBJECT_URN, SFX_NAME_TO_ID,
)
from .level import (level_attr_at, level_floor_at, level_is_solid_at,
                    level_is_wall_at)
from .util import as_int, eprint, env, env_flag, float_to_fx, fx_to_float

FX_ONE = 256
HEART_POPUP_FX = 0x0400  # $85:C1D1 initial upward velocity 4.0
HEART_GRAVITY_FX = 0x0040  # $85:C1D1 gravity 0.25
HEART_BOUNCE_FX = 0x0400  # $85:C1D1 bounce decay 4.0 -> 3.0 ...
HEART_BOUNCE_STEP = 0x0100

URN_HALF = 8.0
HEART_HALF = 8.0

# Species $05 is the dark-room flame (`docs/DARK_ROOM.md`).  Its ROM init
# ($82:91DD) increments $1D53, sets `$38 = 0xA4` (164 frames) and, on the
# fire-shot variant (`$03 == 1`), drops up to four embers from the room's
# `$CAE7` table every 8 frames.  The measured cluster around the fire-shot
# parent is (-25,-6), (+25,-6), (-9,+7), (+9,+7).
LIGHT_SPECIES = 0x05
LIGHT_LIFETIME = 0xA4
LIGHT_FLAGS = 0x52
LIGHT_EMBER_OFFSETS = ((-25.0, -6.0), (25.0, -6.0),
                       (-9.0, 7.0), (9.0, 7.0))
LIGHT_EMBER_START = 0x20      # $3A = 0x20 for fire-shot variant ($03 == 1)
LIGHT_EMBER_INTERVAL = 8      # $82:928A AND #$0007
# $82:E4A3: a player fireball whose current tile attribute ($0016 from
# $809481/$94D3) is $1C or $1D spawns a $05 flame at its position; $1D passes
# variant $03=1 (ember parent), $1C passes variant 0 (plain flame).
LIGHT_TILE_PLAIN = 0x1C
LIGHT_TILE_EMBER = 0x1D

# Area-7 enemies, ported from the ROM handlers (docs/DARK_ROOM.md):
# $1D ghost ($82:BCF9 init, $82:BD25 update) is a light-side flame eater:
#   state 0 hidden, waits for the player inside 120x112 and $1D51 != 0;
#   state 2 appears, at the animation loop point picks the nearest $05 flame;
#   state 10 turns (anim 10 flips the mirror at marker 4, enters state 4 at 8);
#   state 4 chases the flame with $809D8E/$809EE3 (row $7E), distance < 12 ->
#   state 6; state 6 plays anim 4, kills the flame at marker (1,4) [update 30]
#   and rescans at (1,6) [update 60]; state 8 plays anim 8 (62 frames) and
#   hides when `$0E == $10`.
# $73 bat ($83:DCBD init, $83:DD06 update) is the dark-side attacker:
#   state 0 perched, wakes when $1D51 == 0 and the player is inside the
#   $81:E9D4 box (96x80) from a right/below direction code (bit $10 clear);
#   state 2 flies with $809EE3 (row 0), re-aims every 4 frames, rolls RNG every
#   15 re-aims for the $45 dash, starts state 8 on hitbox contact;
#   state 4 retreats upward until collision (sets $46 on detachment, re-engages
#   state 2 after 60 frames); state 6 holds 60 frames then returns to state 0;
#   state 8 latches onto the player, damages every 60 frames for 140 frames.
GHOST_SPECIES = 0x1D
BAT_SPECIES = 0x73
GHOST_HP = 4
BAT_HP = 1
GHOST_WAKE_X = 120.0          # $82:BD3C CPX #$78
GHOST_WAKE_Y = 112.0          # $82:BD3E CPY #$70
GHOST_TOUCH_DIST = 12.0       # $82:BE15 CMP #$000C (sum |dx|+|dy|)
GHOST_DIR_ROW = 7             # $82:BEFF LDY #$007E (byte offset = row 7)
# Animation scripts from the room's WRAM bank $7F data (slot `$14` pointer,
# entries are [duration][frame], `00 00` loops to offset 0; handlers test
# `$0E` countdown and `$0F` script offset before stepping the animation):
#   anim 0  @ $7F:03C4: 3+3+3+3+3+3+4+4+6+7+7+8+8+16 = 78 frames ->
#            state 2 scans for a $05 flame when it wraps to ($0E=3, $0F=0);
#   anim 4  @ $7F:03EC: 16+6+8+30 = 60 frames -> state 6 kills the flame at
#            ($0E=1, $0F=4) [update 30] and rescans at ($0E=1, $0F=6) [60];
#   anim 8  @ $7F:0406: 16+12+8+6+6+4+4+6 = 62 frames -> state 8 hides when
#            the animation wraps to the 16-frame entry ($0E == $10);
#   anim 10 @ $7F:0418: 16+8+16+8+16 = 64 frames -> state 10 flips the mirror
#            at ($0E=1, $0F=4) [update 40] and enters state 4 at
#            ($0E=1, $0F=8) [update 64].
GHOST_SCAN_FRAMES = 78        # state 2 scans at the anim 0 loop point
GHOST_TURN_FRAMES = 64        # state 10 anim 10 total (update 64 -> state 4)
GHOST_TURN_FLIP = 40          # state 10 mirror flip (marker 0E=1, 0F=4)
GHOST_ABSORB_KILL = 30        # state 6 update 30: marker (0E=1,0F=4)
GHOST_ABSORB_NEXT = 60        # state 6 update 60: marker (0E=1,0F=6)
GHOST_VANISH_FRAMES = 62      # state 8 anim 8 total, then hide
BAT_WAKE_X = 0x60             # $81:E9D4 half extents
BAT_WAKE_Y = 0x50
BAT_HIT_X = 7                 # $81:E9C1 hitbox
BAT_HIT_Y = 9
BAT_REACQUIRE_FRAMES = 60     # $83:DEBE state-4 re-engage timer
BAT_STUN_FRAMES = 60          # $83:DE0F state-6 timer
BAT_ATTACH_FRAMES = 140       # $83:DF0E $47 = $8C
BAT_BITE_FRAMES = 60          # $83:DF0A $3A = $3C
BAT_TURN_FRAMES = 8           # $83:DF3C $47 = 8
BAT_SOUND_START = 8          # $83:DF14 $4A = 8
BAT_SOUND_PERIOD = 0x10      # $83:DE5B $4A = $10
# $009C/$009D value read from dark_place.sav at resume; the port has no other
# RNG consumers between room entry and the bats' first 15-re-aim roll.
DARK_RNG_SEED = 0x92D2
# $81:8189: eight 9-word speed rows for $809D8E/$809EE3 (max speed in $20/$22).
_DIR_ROWS = (
    (0x0000, 0x0031, 0x0061, 0x008E, 0x00B5, 0x00D4, 0x00EC, 0x00FB, 0x0100),
    (0x0000, 0x003E, 0x007A, 0x00B1, 0x00E2, 0x010A, 0x0127, 0x0139, 0x0140),
    (0x0000, 0x004A, 0x0092, 0x00D5, 0x010F, 0x013F, 0x0162, 0x0178, 0x0180),
    (0x0000, 0x0057, 0x00AB, 0x00F8, 0x013C, 0x0174, 0x019D, 0x01B7, 0x01C0),
    (0x0000, 0x0063, 0x00C3, 0x011C, 0x016A, 0x01A9, 0x01D8, 0x01F6, 0x0200),
    (0x0000, 0x007C, 0x00F4, 0x0163, 0x01C4, 0x0214, 0x024F, 0x0273, 0x0280),
    (0x0000, 0x0095, 0x0125, 0x01AA, 0x021F, 0x027E, 0x02C5, 0x02F1, 0x0300),
    (0x0000, 0x0025, 0x0049, 0x006A, 0x0087, 0x009F, 0x00B1, 0x00BC, 0x00C0),
)

_ATOF_RE = re.compile(
    r"[ \t\n\r\v\f]*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)")


class Object:
    """One pooled level object (C ``Object``)."""

    def __init__(self):
        self.active = False
        self.type = OBJECT_NONE
        self.species = 0
        self.flags = 0
        self.x_fx = 0
        self.y_fx = 0
        self.origin_x_fx = 0
        self.origin_y_fx = 0
        self.vx_fx = 0
        self.vy_fx = 0
        self.bounce_fx = 0  # $39: remaining bounce velocity for pickups
        self.state = 0
        self.substate = 0  # $06: per-species state machine substate
        self.phase = 0  # countdown for the current substate ($3B)
        self.hops = 0  # $38: hop counter inside a burst
        self.burst = 0  # $3A: animation step inside a burst
        self.spit_cd = 0  # $3C: frames until the next child in a volley
        self.spit_left = 0  # $3D: children left in the volley
        self.saved_state = 0  # $42: state a finished action returns to
        self.hide_timer = 0  # $43: cooldown before the next decision
        self.target_x_fx = 0  # $3F: x the leap was aimed at
        self.landings = 0  # $41: ground contacts of the leap
        self.hit_flash = 0  # frames of white flash after taking a hit
        self.facing = 0  # $09: 1 right, -1 left
        self.hp = 0
        self.max_hp = 0
        self.damage = 1  # authored contact damage
        self.attack_cd = 0  # authored attack cooldown, in frames
        self.attack_index = 0  # round-robin through authored patterns
        self.attack_flag = 0  # $00 bit 5: enemy attack/contact flag
        self.attack_timer = 0  # $2C: attack flag value (mimic sets 0x3C)
        self.anim_frame = 0  # $3F: animation frame (sub 18 spin target)
        self.anim_phase = 0  # $40: $CF6E animation phase
        self.anim_timer = 0  # $41: frames left in the animation phase
        self.eye_scale = 0  # $3D/$3E: 16-bit speed scale of the launch
        self.probe_timer = 0  # $44: frames before the player probe runs
        self.ret_timer = 0  # $47/$48: 16-bit flight timer ($D198/$D1AE)
        self.tail = 0  # $49: $CCBF tail index (0/2/4)
        self.tail_a = 0  # $4A: tail countdown
        self.tail_b = 0  # $4B: tail animation
        self.tail_c = 0  # $4C: tail animation id
        self.tail_d = 0  # $4D: nonzero freezes movement
        self.tail_e = 0  # $4E: return-state direction phase
        self.tail_f = 0  # $4F: frames per animation step
        self.launched = False  # $1DDE[flag]: this eye already left the park
        # Dark-room species ($05/$1D/$73) record fields (docs/DARK_ROOM.md).
        self.hidden = False       # $0C bit 7: drawn only when clear
        self.move_dir = 0         # $09 bits: 1=+x, 2=-x, 4=+y, 8=-y
        self.dir_code = 0         # $38: 32-way direction code
        self.anim_id = 0          # $0D animation stream id
        self.anim_subtimer = 0    # $0E frame duration counter
        self.anim_cursor = 0      # $0F stream cursor
        self.turn_flag = 0        # $49: bat turn-in-progress flag
        self.turn_timer = 0       # $47: bat turn/attach timer
        self.dash_timer = 0       # $45: bat 30-frame dash flag
        self.reacquire_flag = 0   # $46: bat detached, re-engage after state 4
        self.target_slot = -1     # $4A: ghost target pool index
        self.sound_timer = 0      # $4A: bat latch sound cadence
        self.light_state_timer = 0  # $3C: bat RNG cadence (15 re-aims)
        # $05 fire-shot ember schedule: $3A countdown, $3C spawned count.
        self.ember_timer = -1     # -1 = not the fire-shot parent variant
        self.ember_count = 0
        self.timer = 0
        self.body_flags = 0       # $0A: zombie facing bit $40 / $20 body flag
        self.walk_parity = 0      # $7D state-0 1/2-px walk bob parity
        # $79 bouncing skull-ball (docs/SKULL_79.md) and its $7A shards.
        self.spike_ay = 0          # $26 acceleration
        self.ax = 0                # $24 x acceleration/velocity word
        self.spike_ax = 0          # $24 horizontal deceleration
        self.spike_anchor = 0      # $39 pixel-y anchor
        self.spike_saved_dir = 0   # $3D saved $09 for the hit-stun restore
        self.spike_saved_anim = 0  # $45 saved $0D
        self.spike_hits = 0        # $48 hits counted by the strong branch
        self.spike_pause = 0       # E1E2 $0F/$0E restore wait (approx.)
        self.parent_obj = None     # $1DD0/$1DD2/$1DD4 parent slot link
        self.anim_ptr = 0          # $2A animation pointer/table word
        self.anim_table = 0        # $28 animation table word


class ObjectPool:
    def __init__(self):
        self.slots = [Object() for _ in range(OBJECT_POOL_SIZE)]
        # Authored spawners (docs/EDITOR_NEXT_FEATURES.md #5): entries
        # waiting for their cadence frame.  (species, x, y, flags, wait)
        self.spawner_queue: list = []
        self.events = 0  # one-frame sound/effect flags
        self.boss_alive = False
        self.boss_defeated = False
        self.boss_present = False  # an OBJECT_BOSS was spawned in this room
        # Species of the last boss whose death ran the generic hit path; the
        # ending trigger needs to tell Phalanx's second body ($8D) from the
        # first one ($86), which only changes phase.
        self.boss_killed_species = -1
        self.boss_phase = 0  # 1 until a two-form boss transforms
        # Belth ($68, docs/BELTH_68.md): fight bookkeeping shared by the
        # pieces and the state-2 controller.
        self.belth_spawned = False   # the controller exists (this room)
        self.belth_rng = 1           # deterministic anchor picker
        self.belth_piece_cd = 90     # frames until the next piece respawn
        self.belth_wait = BELTH_SPAWN_DELAY   # room frames before the fight
        self.pit_fight = False  # area 8: $69 raised $1DEA (the fight started)
        self.pit_rng = 0  # $009C/$009D: the fight's 16-bit LCG seed
        # $009C/$009D shared LCG (`$BC904B`); seed measured in dark_place.sav.
        self.dark_rng = DARK_RNG_SEED
        # $7D zombie rolls ($E4D2/$E650/$E676).  Kept apart from dark_rng so
        # the area-7 bat/ghost replays keep their measured RNG stream.
        self.zombie_rng = DARK_RNG_SEED
        # $65 skeletal-arm decisions ($BC904B via $A7C6, state 6 glide).
        self.bonehands_rng = DARK_RNG_SEED
        self.boss74_rng = DARK_RNG_SEED
        self.boss74_1dd6 = 0
        self.boss74_1dd8 = 0
        self.boss74_1ddb = 0
        self.boss74_1dd7 = 0
        self.boss74_child76 = None
        self.boss74_child77 = None
        # The $69 launch controller ($83:B9F1) and the fight's shared bytes.
        self.pit_parked = [9] * 10  # $1DDE[0..9]: 9 new, 1 back from a flight, 0 launched
        self.pit_launched = 0  # $1DE9: eyes the controller has released
        self.pit_dead = 0  # $1DF8: eyes destroyed (no damage yet, so it stays 0)
        self.pit_armed = 0  # $1DF6: 1 once $6B finishes its climb
        self.pit_opened = 0  # $1DEB: 1 when the controller has nothing left to send
        self.pit_leave = 0  # frames since the body started its leave blink
        self.pit_ctl = 0  # $40: $B9F1's dispatch (0/2/4/6)
        self.pit_burst = 0  # $3F: eyes left in the current burst
        self.pit_wait = 0  # $3E: frames until the next release
        self.pit_count = 0  # $00C4:$45: the $69's 24-bit countdown
        self.last_fire_piece = 0
        self.last_talisman = 0  # 1..4 = Buster/Tornado/Claw/Demon Fire
        self.sfx_queue: list[int] = []  # authored sounds to play this frame
        self.light_count = 0  # live $05 flames ($1D53): dark-room light


# --------------------------------------------------------------------------
# C-compatible scalar helpers
# --------------------------------------------------------------------------

def _atoi(text: str) -> int:
    """C atoi: optional whitespace/sign, leading digits, 0 when none."""
    i = 0
    n = len(text)
    while i < n and text[i] in " \t\n\r\v\f":
        i += 1
    sign = 1
    if i < n and text[i] in "+-":
        if text[i] == "-":
            sign = -1
        i += 1
    start = i
    while i < n and text[i].isdigit():
        i += 1
    if i == start:
        return 0
    return sign * int(text[start:i])


def _atof(text: str) -> float:
    """C atof: parse the leading float, 0.0 when there is none."""
    match = _ATOF_RE.match(text)
    if match is None:
        return 0.0
    return float(match.group(1))


def _c_int(value: float) -> int:
    """C (int32_t) cast: truncation toward zero."""
    if value >= 0.0:
        return int(math.floor(value))
    return int(math.ceil(value))


def _c_div(value: int, divisor: int) -> int:
    """C integer division: truncation toward zero (Python // floors)."""
    if value < 0:
        return -((-value) // divisor)
    return value // divisor


def _reset_object(o: Object) -> None:
    """memset(o, 0, sizeof(*o))."""
    o.active = False
    o.type = OBJECT_NONE
    o.species = 0
    o.flags = 0
    o.x_fx = 0
    o.y_fx = 0
    o.origin_x_fx = 0
    o.origin_y_fx = 0
    o.vx_fx = 0
    o.vy_fx = 0
    o.bounce_fx = 0
    o.state = 0
    o.substate = 0
    o.phase = 0
    o.hops = 0
    o.burst = 0
    o.spit_cd = 0
    o.spit_left = 0
    o.saved_state = 0
    o.hide_timer = 0
    o.target_x_fx = 0
    o.landings = 0
    o.hit_flash = 0
    o.facing = 0
    o.hp = 0
    o.max_hp = 0
    o.damage = 1
    o.attack_cd = 0
    o.attack_index = 0
    o.attack_flag = 0
    o.attack_timer = 0
    o.anim_frame = 0
    o.anim_phase = 0
    o.anim_timer = 0
    o.eye_scale = 0
    o.probe_timer = 0
    o.ret_timer = 0
    o.tail = 0
    o.tail_a = 0
    o.tail_b = 0
    o.tail_c = 0
    o.tail_d = 0
    o.tail_e = 0
    o.tail_f = 0
    o.launched = False
    o.hidden = False
    o.move_dir = 0
    o.dir_code = 0
    o.anim_id = 0
    o.anim_subtimer = 0
    o.anim_cursor = 0
    o.turn_flag = 0
    o.turn_timer = 0
    o.dash_timer = 0
    o.reacquire_flag = 0
    o.target_slot = -1
    o.sound_timer = 0
    o.light_state_timer = 0
    o.ember_timer = -1
    o.ember_count = 0
    o.timer = 0
    o.body_flags = 0
    o.walk_parity = 0
    o.spike_ay = 0
    o.ax = 0
    o.spike_ax = 0
    o.spike_anchor = 0
    o.spike_saved_dir = 0
    o.spike_saved_anim = 0
    o.spike_hits = 0
    o.spike_pause = 0
    o.parent_obj = None
    o.anim_ptr = 0
    o.anim_table = 0


def _alloc(pool: ObjectPool):
    for o in pool.slots:
        if not o.active:
            return o
    return None


# --------------------------------------------------------------------------
# Spawners
# --------------------------------------------------------------------------

def _spawn_urn(pool: ObjectPool, src) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_URN
    o.species = src.species
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.hp = 1
    o.max_hp = 1


def _spawn_light_at(pool: ObjectPool, x_fx: int, y_fx: int):
    """Allocate a $05 flame at an 8.8 position (shared by brazier/embers)."""
    o = _alloc(pool)
    if o is None:
        return None
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = LIGHT_SPECIES
    o.flags = LIGHT_FLAGS
    o.x_fx = x_fx
    o.y_fx = y_fx
    o.origin_x_fx = x_fx
    o.origin_y_fx = y_fx
    o.hp = 1
    o.max_hp = 1
    o.damage = 0
    o.state = 0
    o.timer = 0
    return o


def _spawn_light(pool: ObjectPool, src):
    """Spawn one $05 flame at a brazier/light spot.

    The ROM's $82:91DD init increments $1D53, sets flags $50 (live flags $52),
    HP 1 and `$38 = $A4`; its update decrements $1D53 on expiry.  The flame is
    damage 0 and never enters the contact tail.
    """
    return _spawn_light_at(pool, float_to_fx(src.x), float_to_fx(src.y))


def _light_update(pool: ObjectPool, o: Object) -> None:
    """$82:9241: `$38` lifetime and the fire-shot ember schedule.

    A fire-shot parent starts with `$3A = 0x20`, `$3B = 0` and variant
    `$03 == 1`.  Each frame `$3A` decrements; when `$3A & 7 == 0` the ROM
    increments `$3C` and, while it is below 5, spawns a `$05` child at
    `$CAE7[($3C-1)*4]` relative to the parent (updates 8/16/24/32).
    """
    o.timer += 1
    if o.timer >= LIGHT_LIFETIME:
        o.active = False
        return
    if o.ember_timer < 0:
        return
    o.ember_timer -= 1
    if o.ember_timer < 0 or \
            (o.ember_timer & (LIGHT_EMBER_INTERVAL - 1)) != 0:
        return
    o.ember_count += 1
    if o.ember_count > len(LIGHT_EMBER_OFFSETS):
        return
    dx, dy = LIGHT_EMBER_OFFSETS[o.ember_count - 1]
    _spawn_light_at(pool, o.x_fx + int(dx) * FX_ONE,
                    o.y_fx + int(dy) * FX_ONE)


def objects_fire_shot_lights(pool: ObjectPool, level, projectiles) -> int:
    """$82:E4A3: fireball-over-tile -> $05 flame spawn.

    The player projectile's own handler looks up the terrain attribute at its
    position (`$809481` -> `$94D3`, result in `$0016`).  Attribute `$1C`
    (near the braziers in area 7) spawns the plain `$03=0` flame; `$1D` (the
    ceiling emitter tiles) spawns the `$03=1` ember parent.  The light is
    created at the projectile position and the shot is not consumed.
    """
    spawned = 0
    for p in projectiles.slots:
        if not p.active:
            continue
        px = fx_to_float(p.x_fx)
        py = fx_to_float(p.y_fx)
        attr = level_attr_at(level, px, py)
        if attr == LIGHT_TILE_EMBER:
            variant = 1
        elif attr == LIGHT_TILE_PLAIN:
            variant = 0
        else:
            continue
        if objects_light_from_fire(pool, px, py, variant=variant):
            spawned += 1
    return spawned


def _spawn_dark_enemy(pool: ObjectPool, src) -> None:
    """Spawn a $1D ghost or $73 bat from the room record.

    $1D init ($82:BCF9) sets `$0C` bit 7 (hidden) and waits in state 0 until
    the player is near with light; $73 init ($83:DCBD) starts visible in
    state 0 on its perch.
    """
    species = int(src.species)
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = species
    o.flags = getattr(src, "flags", 0) | 0x80
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.hp = GHOST_HP if species == GHOST_SPECIES else BAT_HP
    o.max_hp = o.hp
    o.damage = 1
    o.state = 0
    o.hidden = species == GHOST_SPECIES
    o.timer = 0


def _dark_dir_velocity(code: int, row: int = 0):
    """$809D8E/$809EE3: 32-way code -> ($09 bits, vx, vy) from $81:8189.

    Codes 0..8 are right->down, 9..16 down->left, 17..24 left->up, 25..31
    up->right.  The table row is selected by the caller's Y offset (Y=0 for
    the bat, Y=$7E=row 7 for the ghost); `$20` is vx and `$22` is vy.
    """
    code &= 0x1F
    if code < 9:
        a = code
        bits = 5                 # +x, +y
    elif code < 17:
        a = 16 - code
        bits = 6                 # -x, +y
    elif code < 25:
        a = code - 16
        bits = 10                # -x, -y
    else:
        a = 32 - code
        bits = 9                 # +x, -y
    row_vals = _DIR_ROWS[row & 7]
    vx = row_vals[8 - a]
    vy = row_vals[a]
    return bits, vx, vy


def _dark_apply_dir(o: Object, code: int, row: int) -> None:
    """$809EE3: store $09 direction bits and $20/$22 velocities."""
    bits, vx, vy = _dark_dir_velocity(code, row)
    o.move_dir = bits
    o.vx_fx = vx
    o.vy_fx = vy
    o.facing = 1 if (bits & 1) else -1


def _dark_direction_code(dx: float, dy: float) -> int:
    """$809D8E without the player -8 y offset (callers pass target y)."""
    return _pit_direction_code(dx, dy)


def _dark_face_player(o: Object, player) -> bool:
    """$809E7F: update facing toward the player; True when it flipped."""
    old = o.facing
    o.facing = 1 if player.x >= fx_to_float(o.x_fx) else -1
    return o.facing != old


def _dark_probe_player(o: Object, player, hw: float, hh: float) -> bool:
    """$809CA4: record half extents + the player's own hitbox half extents."""
    return (abs(player.x - fx_to_float(o.x_fx)) < hw + PLAYER_PROBE_HALF[0]
            and abs(player.y - fx_to_float(o.y_fx)) <
            hh + PLAYER_PROBE_HALF[1])


def _dark_light_level(pool: ObjectPool) -> int:
    """Approximate `$1D51`: 2 while any $05 flame burns, 0 when dark."""
    return 2 if pool.light_count > 0 else 0


def _dark_rng(pool: ObjectPool) -> int:
    """$BC904B 16-bit LCG returning the new low byte (bat $3C/$45 roll)."""
    seed = pool.dark_rng & 0xFFFF
    high = ((seed * 3) >> 8) & 0xFF
    low = (high + (seed & 0xFF)) & 0xFF
    pool.dark_rng = (high << 8) | low
    return low


def _dark_nearest_light(pool: ObjectPool, o: Object) -> int:
    """The $82:BD6A scan: nearest live $05 slot by |dx|+|dy| (8.8 pixels).

    `$82:BEC1` temporarily installs the candidate flame's position into the
    player-coordinate globals with `y + 8` (`$82:BED3 ADC #$0008`), and the
    scan calls `$809C28` on that; the distance metric therefore compares to
    the flame's y+8 anchor.  `$809D8E` later subtracts 8 again for the aim.
    """
    best = -1
    best_dist = 0
    for idx, other in enumerate(pool.slots):
        if not other.active or other.species != LIGHT_SPECIES:
            continue
        if other.flags & 0x08:
            continue
        dist = abs(other.x_fx - o.x_fx) + \
            abs(other.y_fx + 8 * FX_ONE - o.y_fx)
        if best < 0 or dist < best_dist:
            best = idx
            best_dist = dist
    return best


def _dark_contact_player(player, o: Object) -> None:
    _damage_player(player, fx_to_float(o.x_fx),
                   o.damage if o.damage > 0 else 1)


def _ghost_acquire(pool: ObjectPool, o: Object) -> bool:
    """$82:BD6A/BDBE: pick the nearest flame and aim/turn toward it."""
    target = _dark_nearest_light(pool, o)
    if target < 0:
        o.target_slot = -1
        o.state = 8             # $82:BDB3: no flame -> vanish
        o.timer = 0
        o.anim_id = 8
        return False
    o.target_slot = target
    tgt = pool.slots[target]
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)
    tx = fx_to_float(tgt.x_fx)
    ty = fx_to_float(tgt.y_fx)
    old_facing = o.facing
    code = _dark_direction_code(tx - ox, ty - oy)
    o.dir_code = code
    _dark_apply_dir(o, code, GHOST_DIR_ROW)
    # $82:BEEB calls $809E7F before $809EE3: the ghost's mirror is chosen by
    # target.x - obj.x (>= 0 faces right), not by the direction code's bits.
    o.facing = 1 if tx >= ox else -1
    o.timer = 0
    if o.facing != old_facing:
        o.facing = old_facing   # $82:BE25 restores the old mirror for the turn
        o.state = 10
        o.anim_id = 10
    else:
        o.state = 4
        o.anim_id = 2
        # $82:BDD6: X=4, A=$10 ($838FF5 sets state=4 and $2C=0x10)
    return True


def _ghost_update(pool: ObjectPool, o: Object, player) -> None:
    """$82:BD25: six states at even byte offsets (0/2/4/6/8/10)."""
    lit = _dark_light_level(pool) != 0
    px = player.x
    py = player.y
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)

    if o.state == 0:             # $82:BD38 - hidden, wait for light + player
        o.hidden = True
        if abs(px - ox) >= GHOST_WAKE_X or abs(py - oy) >= GHOST_WAKE_Y:
            return
        if not lit:
            return
        o.hidden = False
        _dark_face_player(o, player)
        o.state = 2
        o.timer = 0
        o.anim_id = 0
        return

    if o.state == 2:             # $82:BD5C - appear; at loop point scan flame
        o.timer += 1
        if o.timer < GHOST_SCAN_FRAMES:
            return
        _ghost_acquire(pool, o)
        return

    if o.state == 10:            # $82:BE9B - turn animation (anim 10)
        o.timer += 1
        if o.timer == GHOST_TURN_FLIP:
            o.facing = -o.facing
        elif o.timer >= GHOST_TURN_FRAMES:
            o.state = 4
            o.timer = 0
            o.anim_id = 2
            # Keep the facing written by the flip; the velocity was already
            # set by _dark_apply_dir during acquisition.
            bits, vx, vy = _dark_dir_velocity(o.dir_code, GHOST_DIR_ROW)
            o.move_dir = bits
            o.vx_fx = vx
            o.vy_fx = vy
        return

    if o.state == 4:             # $82:BDDF - chase the chosen flame
        target = o.target_slot
        if target < 0 or target >= len(pool.slots):
            _ghost_acquire(pool, o)
            return
        tgt = pool.slots[target]
        if not tgt.active or tgt.species != LIGHT_SPECIES or \
                (tgt.flags & 0x08):
            # $82:BDF3 -> BD6A: rescan without leaving state 4
            _ghost_acquire(pool, o)
            return
        # $82:BDF6 -> move with the direction bits/velocity from BEEB
        if o.move_dir & 1:
            o.x_fx += o.vx_fx
        if o.move_dir & 2:
            o.x_fx -= o.vx_fx
        if o.move_dir & 4:
            o.y_fx += o.vy_fx
        if o.move_dir & 8:
            o.y_fx -= o.vy_fx
        ox = fx_to_float(o.x_fx)
        oy = fx_to_float(o.y_fx)
        tx = fx_to_float(tgt.x_fx)
        ty = fx_to_float(tgt.y_fx)
        # $809C28 returns pixel distances; $82:BE15 checks their sum < 12.
        # BEC1's target y is flame_y+8, as in the scan at $82:BD6A.
        if abs(tx - ox) + abs(ty + 8.0 - oy) < GHOST_TOUCH_DIST:
            o.state = 6
            o.timer = 0
            o.anim_id = 4
            return
        old_facing = o.facing
        code = _dark_direction_code(tx - ox, ty - oy)
        o.dir_code = code
        _dark_apply_dir(o, code, GHOST_DIR_ROW)
        # $82:BEEB: mirror follows target.x - obj.x (see _ghost_acquire).
        o.facing = 1 if tx >= ox else -1
        if o.facing != old_facing:
            o.facing = old_facing
            o.state = 10
            o.timer = 0
            o.anim_id = 10
        return

    if o.state == 6:             # $82:BE42 - absorb animation (anim 4)
        o.timer += 1
        target = o.target_slot
        if o.timer == GHOST_ABSORB_KILL:
            if 0 <= target < len(pool.slots):
                tgt = pool.slots[target]
                if tgt.active and tgt.species == LIGHT_SPECIES:
                    # $82:BE6E $8289F9 marks the flame consumed; clearing it
                    # here drops $1D53 / the light count on the next frame.
                    tgt.active = False
        elif o.timer >= GHOST_ABSORB_NEXT:
            # $82:BE52 jumps to BD6A: rescan the flame field; the acquisition
            # sets state 4/8/10 from the new facing/target (leaving state 6).
            _ghost_acquire(pool, o)
            return
        return

    if o.state == 8:             # $82:BE82 - vanish, hide, back to state 0
        o.timer += 1
        if o.timer >= GHOST_VANISH_FRAMES:
            o.state = 0
            o.hidden = True
            o.timer = 0
            o.anim_id = 0
        return

    # Unknown state: recover to hidden state 0.
    o.state = 0
    o.hidden = True


def _bat_move(o: Object, level, x: bool, y: bool) -> bool:
    """$808C77/$808C8B movement with the $808C31/$808BED collision probe.

    Returns True when the move would enter a solid tile; the position is then
    left unchanged and the caller resets to state 4.
    """
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)
    dx = 0
    dy = 0
    if x:
        if o.move_dir & 1:
            dx = o.vx_fx
        elif o.move_dir & 2:
            dx = -o.vx_fx
    if y:
        if o.move_dir & 4:
            dy = o.vy_fx
        elif o.move_dir & 8:
            dy = -o.vy_fx
    nx = ox + dx / 256.0 + (6.0 if dx > 0 else -6.0 if dx < 0 else 0.0)
    ny = oy + dy / 256.0 + (8.0 if dy > 0 else -8.0 if dy < 0 else 0.0)
    if dx and level_is_solid_at(level, nx, oy - 4.0):
        return True
    if dy and level_is_solid_at(level, ox, ny):
        return True
    o.x_fx += dx
    o.y_fx += dy
    return False


def _bat_retreat(o: Object) -> None:
    """$83:DDE5: state 4 (fly back up), anim 0, $22 = 0, $09 = up.

    The ROM clears the re-engage flag `$46`; `$3C`/`$45` are only reset by
    the detach path at `$83:DEB6`, not by a light-triggered retreat.
    """
    o.state = 4
    o.move_dir = 8
    o.vy_fx = 0
    o.reacquire_flag = 0
    o.anim_id = 0
    o.timer = 0


def _bat_aim(o: Object, player) -> None:
    """$83:DED7: compute direction code/velocity toward the player."""
    code = _dark_direction_code(
        player.x - fx_to_float(o.x_fx),
        (player.y - 8.0) - fx_to_float(o.y_fx))
    o.dir_code = code
    _dark_apply_dir(o, code, 0)


def _bat_contact_player(player, o: Object) -> None:
    _dark_contact_player(player, o)


def _bat_update(pool: ObjectPool, o: Object, player, level) -> None:
    """$83:DD06: states 0/2/4/6/8 at even byte offsets."""
    lit = _dark_light_level(pool)

    if o.state == 0:             # $83:DD1B - perch, wake in the dark
        if lit != 0:
            return
        if not _dark_probe_player(o, player, BAT_WAKE_X, BAT_WAKE_Y):
            return
        code = _dark_direction_code(
            player.x - fx_to_float(o.x_fx),
            (player.y - 8.0) - fx_to_float(o.y_fx))
        if code & 0x10:          # $83:DD30: only some approach sides wake it
            return
        o.dir_code = code
        _dark_apply_dir(o, code, 0)
        o.burst = 0x1E           # $3A = 30
        o.anim_id = 0
        o.state = 2
        o.dash_timer = 0          # $83:DD38 STZ $45
        o.turn_flag = 0
        o.turn_timer = 0
        o.reacquire_flag = 0
        return

    if o.state == 2:             # $83:DD45 - fly / chase / bite trigger
        if lit & 2:              # $83:DD47: light makes it retreat
            _bat_retreat(o)
            return
        if o.turn_flag:          # $83:DD51: 8-frame turn animation
            o.turn_timer -= 1
            if o.turn_timer <= 0:
                o.turn_flag = 0
                o.anim_id = 0
        if _dark_probe_player(o, player, BAT_HIT_X, BAT_HIT_Y):
            # $83:DF08: latch onto the player and bite once immediately
            o.state = 8
            o.burst = BAT_BITE_FRAMES          # $83:DF0A $3A = 60
            o.sound_timer = BAT_SOUND_START    # $83:DF14 $4A = 8
            o.turn_timer = BAT_ATTACH_FRAMES   # $83:DF0E $47 = $8C
            o.anim_id = 6
            o.reacquire_flag = 0
            _bat_contact_player(player, o)
            return
        if o.dash_timer:         # $83:DD75: hold still until the 30f dash ends
            o.burst -= 1
            if o.burst > 0:
                return
            o.dash_timer = 0
            # falls through to $83:DDB1 (re-aim)
        else:
            if _bat_move(o, level, True, True):
                _bat_retreat(o)
                return
            o.burst -= 1
            if o.burst > 0:
                return
            o.light_state_timer += 1
            if o.light_state_timer >= 15:
                o.light_state_timer = 0
                if _dark_rng(pool) >= 0xA0:   # $83:DDA0/$DDA6
                    o.dash_timer = 1
                    o.burst = 0x1E
                    return
        # $83:DDB1: re-aim every 4 frames: smooth the 32-way code by one
        # step, update the horizontal facing/turn animation and velocities.
        o.burst = 4
        target = _dark_direction_code(
            player.x - fx_to_float(o.x_fx),
            (player.y - 8.0) - fx_to_float(o.y_fx))
        old_code = o.dir_code & 0x1F
        if target != old_code:
            diff = (target - old_code) & 0x1F
            if diff < 16:
                o.dir_code = (old_code + 1) & 0x1F
            elif diff > 16:
                o.dir_code = (old_code - 1) & 0x1F
            # diff == 16: decced twice then incremented once in $83:DDC0
            else:
                o.dir_code = (old_code - 1) & 0x1F
        old_facing = o.facing
        _dark_apply_dir(o, o.dir_code, 0)
        if old_facing == 0:
            return
        if o.facing != old_facing and not o.turn_flag:
            o.turn_flag = 1
            o.turn_timer = BAT_TURN_FRAMES
            o.anim_id = 4
        return

    if o.state == 4:             # $83:DDFD - retreat upward, collide -> stun
        if _bat_move(o, level, False, True):
            o.state = 6
            o.burst = BAT_STUN_FRAMES
            o.anim_id = 2
            o.turn_flag = 0
            return
        if o.reacquire_flag:
            o.burst -= 1
            if o.burst <= 0:
                # $83:DE26 -> JSR $DED7: aim only when the 32-way code has
                # bit $10 clear; the caller ignores the carry and still
                # enters state 2 with the 30-frame dash (`$45`).
                code = _dark_direction_code(
                    player.x - fx_to_float(o.x_fx),
                    (player.y - 8.0) - fx_to_float(o.y_fx))
                o.dir_code = code
                if not (code & 0x10):
                    _dark_apply_dir(o, code, 0)
                o.state = 2
                o.dash_timer += 1         # $83:DE2F INC $45
                o.burst = 0x1E
                o.reacquire_flag = 0
            return
        if o.vy_fx != 0x0180:
            o.vy_fx += 0x0040    # $808B9C gravity `$26 = $40`
        return

    if o.state == 6:             # $83:DE4C - stun 60 frames -> perch
        o.burst -= 1
        if o.burst <= 0:
            o.state = 0
            o.anim_id = 0
            o.hidden = False
        return

    if o.state == 8:             # $83:DE55 - latched to the player
        o.sound_timer -= 1
        if o.sound_timer <= 0:
            o.sound_timer = BAT_SOUND_PERIOD
        if lit & 2:
            _bat_detach(o, player)
            return
        # Follow the player at the measured offsets ($E9DC/$E9E0,
        # $E9E4/$E9E6): normal +5/-5 at y-7; wall cling (player state 8)
        # uses the opposite sign +-9 at y-4 (`$E9E0`, `$E9E6`).
        cling = player.state == 8
        side = 1.0 if player.facing >= 0 else -1.0
        off = (-9.0 if cling else 5.0) * side
        dy = 4.0 if cling else 7.0
        o.x_fx = player.x_fx + _c_int(off * FX_ONE)
        o.y_fx = player.y_fx - _c_int(dy * FX_ONE)
        o.burst -= 1
        if o.burst <= 0:
            _bat_contact_player(player, o)
            o.burst = BAT_BITE_FRAMES
        o.turn_timer -= 1
        if o.turn_timer <= 0 or player.hp <= 0:
            _bat_detach(o, player)
        return

    o.state = 0
    o.hidden = False


def _bat_detach(o: Object, player) -> None:
    """$83:DEB6: back to state 4 with the 60-frame re-engage countdown."""
    _bat_retreat(o)
    o.reacquire_flag = 1           # $83:DEBC INC $46
    o.burst = BAT_REACQUIRE_FRAMES
    o.light_state_timer = 0        # $83:DEBE STZ $3C
    o.x_fx = player.x_fx


def _dark_enemy_update(pool: ObjectPool, o: Object, player,
                       level=None) -> None:
    if o.species == GHOST_SPECIES:
        _ghost_update(pool, o, player)
    elif o.species == BAT_SPECIES:
        if level is None:
            return
        _bat_update(pool, o, player, level)


def _count_lights(pool: ObjectPool) -> int:
    return sum(1 for o in pool.slots
               if o.active and o.species == LIGHT_SPECIES)


def objects_light_from_fire(pool: ObjectPool, x: float, y: float,
                            variant: int = 1) -> bool:
    """Spawn the `$05` flame that `$82:91DD` makes for a fireball tile.

    Variant `$03 == 1` (`$1D` tile) creates the parent flame with
    `$3A = 0x20`; `_light_update` then drops the four embers every 8 frames
    at the `$CAE7` offsets `(-25,-6)`, `(+25,-6)`, `(-9,+7)`, `(+9,+7)`.
    Variant 0 (`$1C` tile) is a plain flame with no ember schedule.  Refuses
    to stack while a light is already close.
    """
    x_fx = float_to_fx(x)
    y_fx = float_to_fx(y)
    for o in pool.slots:
        if o.active and o.species == LIGHT_SPECIES and \
                abs(o.x_fx - x_fx) < 36 * FX_ONE and \
                abs(o.y_fx - y_fx) < 36 * FX_ONE:
            return False
    parent = _spawn_light_at(pool, x_fx, y_fx)
    if parent is None:
        return False
    if variant == 1:
        parent.ember_timer = LIGHT_EMBER_START
        parent.ember_count = 0
    return True



def _spawn_pickup(pool: ObjectPool, x: float, bottom_y: float) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_PICKUP
    o.x_fx = float_to_fx(x)
    o.y_fx = float_to_fx(bottom_y)
    o.vy_fx = -HEART_POPUP_FX  # object convention: positive is up
    o.bounce_fx = HEART_BOUNCE_FX
    o.state = 0


def _queue_def_sound(pool: ObjectPool, defn: dict, slot: str) -> None:
    """Queue one of the authored sound slots (spawn/attack/hurt/death)."""
    sounds = defn.get("sounds") if isinstance(defn, dict) else None
    if not isinstance(sounds, dict):
        return
    name = sounds.get(slot)
    sfx_id = SFX_NAME_TO_ID.get(name) if isinstance(name, str) else None
    if sfx_id is not None:
        pool.sfx_queue.append(sfx_id)


def _spawn_enemy(pool: ObjectPool, src) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = src.species
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    defn = enemy_defs.get(src.species, src.flags)
    if defn is not None:
        status = defn.get("status") or {}
        o.hp = max(1, as_int(status.get("hp"), 2))
        o.damage = max(0, as_int(status.get("contact_damage"), 1))
        _queue_def_sound(pool, defn, "spawn")
    else:
        # Native HP from the bank-$81 record when it was extracted.  A
        # negative byte (0xFF) means "not a damage target" in the ROM; no
        # spawned enemy type currently hits that case, so fall back to the
        # port's old defaults rather than inventing an invulnerable flag.
        rom_hp = hitboxes.hp(src.species)
        if rom_hp is not None and rom_hp < 0x80:
            o.hp = max(1, rom_hp)
        else:
            o.hp = 3 if src.species == 0x26 else 2
    o.max_hp = o.hp
    if env_flag("DC_BOSS_HURT"):  # test hook: show the damage tint
        o.hp = o.max_hp // 2 if o.max_hp > 1 else 1
    o.state = 0  # emerge / init
    o.timer = 24
    o.vx_fx = 0x0080 if (src.flags & 1) else -0x0080
    o.facing = 1 if o.vx_fx >= 0 else -1
    o.attack_cd = 45 if defn is not None else 0
    if src.species == MIMIC_SPECIES:
        # $83:9BD3 mimic init: $3B = record variant ($03), $38 cooldown=0,
        # $3C alert=0, animation stream 0 reset; $36 HP=2 is already set.
        o.phase = int(o.flags) & 0x0F
        o.substate = 0
        o.hops = 0
        o.spit_cd = 0
        o.burst = 0
        o.attack_flag = 0
        o.attack_timer = 0
        _mimic_anim_reset(o, 0)


# Hostile projectile spawned by the species $67 ghoul ($82877B in the
# original): the child object runs its own species handler, so the native port
# models it as a straight-flying object with the captured $67 sprite.
def _spawn_enemy_shot(pool: ObjectPool, x: float, y: float, vx: int,
                      vy: int, species: int = 0x67,
                      damage: int = 1) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY_SHOT
    o.species = species
    o.x_fx = float_to_fx(x)
    o.y_fx = float_to_fx(y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.vx_fx = vx
    o.vy_fx = vy
    o.hp = 1
    o.damage = max(0, damage)


# Somulo's fireball: a normal hostile shot, but marked so that hitting the
# ground spawns a firewall (its `substate` is used as a flag).
def _spawn_boss_fireball(pool: ObjectPool, x: float, y: float, vx: int,
                         vy: int) -> None:
    _spawn_enemy_shot(pool, x, y, vx, vy)
    for o in pool.slots:
        if (o.active and o.type == OBJECT_ENEMY_SHOT and
                o.x_fx == float_to_fx(x) and o.y_fx == float_to_fx(y)):
            o.substate = 1
            o.species = 0x34  # the fireball object in Area 0
            break


# Firewall: three short-lived flames standing on the ground where a fireball
# landed. They are enemy shots flagged with state 1 so the update path keeps
# them in place.
def _spawn_firewall(pool: ObjectPool, x: float, y: float) -> None:
    for k in range(-1, 2):
        o = _alloc(pool)
        if o is None:
            return
        _reset_object(o)
        o.active = True
        o.type = OBJECT_ENEMY_SHOT
        o.species = 0x34
        o.state = 1
        o.x_fx = float_to_fx(x + float(k) * 9.0)
        o.y_fx = float_to_fx(y)
        o.origin_x_fx = o.x_fx
        o.origin_y_fx = o.y_fx
        o.hp = 1


def _spawn_platform(pool: ObjectPool, src) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_PLATFORM
    o.species = src.species
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.vx_fx = 0x0080


def _spawn_crest_item(pool: ObjectPool, src) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_CREST_ITEM
    o.species = src.species
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx


# Talismans (crown/skull/armor/fang/hand) float in place until collected.
def _spawn_talisman(pool: ObjectPool, src) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_TALISMAN
    o.species = src.flags if 0 <= src.flags < 5 else 3
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx


def _spawn_boss(pool: ObjectPool, src) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_BOSS
    pool.boss_present = True
    o.species = src.species
    o.flags = src.flags
    # Test hook: boot the second Phalanx form directly so its art and AI can
    # be smoke-tested without scripting the first form's death.
    phase_env = env("DC_BOSS_PHASE")
    forced_second = bool(phase_env) and _atoi(phase_env) == 2 and \
        o.species == 0x86
    if forced_second:
        o.species = 0x8D
        o.substate = 1
    bx = src.x
    by = src.y
    if src.species == 0x33 and bx < 120.0:
        bx = 220.0
        by = 160.0
    elif src.species == 0xA5 and by < 64.0:
        by = 140.0
    # The ROM stores a boss's y at the centre of its hitbox, while the port
    # anchors sprites at their feet. Somulo's box is 92 px tall (80x92), so his
    # feet sit 23 px below the stored value -- exactly the colosseum floor
    # (170 + 23 = 193 against a 192 floor line). Without this he stands in the
    # air, which is how the fight shipped until now.
    if src.species == 0x33:
        by += 23.0
    # Test hook: place the boss where a grounded demo can reach it.
    bx_env = env("DC_BOSS_X")
    by_env = env("DC_BOSS_Y")
    if bx_env:
        bx = _atof(bx_env)
    if by_env:
        by = _atof(by_env)
    o.x_fx = float_to_fx(bx)
    o.y_fx = float_to_fx(by)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.hp = boss_hp(o.species, src.flags)
    o.facing = 1  # sheets face right; the AI updates this as it turns
    hp_env = env("DC_BOSS_HP")
    if hp_env:
        o.hp = _atoi(hp_env)
    boss_def = enemy_defs.get(o.species, src.flags)
    if boss_def is not None and not hp_env:
        o.hp = max(1, as_int((boss_def.get("status") or {}).get("hp"), o.hp))
        o.damage = max(0, as_int(
            (boss_def.get("status") or {}).get("contact_damage"), 1))
    if boss_def is not None and boss_def.get("attacks"):
        o.attack_cd = 90
    o.max_hp = o.hp
    o.state = 0
    pool.boss_alive = True
    if env_flag("DC_BOSS_DEFEATED"):
        # Test hook: the boss starts already defeated so the clear flow can be
        # exercised without fighting. Set the full defeat state, not just an
        # inactive slot.
        o.active = False
        o.hp = 0
        pool.boss_alive = False
        pool.boss_defeated = True
        pool.events |= OBJECT_EVENT_BOSS_DEFEATED


# City NPCs ($96): inert, talkable, drawn from the captured sheet.
def _spawn_npc(pool: ObjectPool, src) -> None:
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_NPC
    o.species = (src.species if src.species else 0x96) & 0xFF
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.hp = 1
    o.facing = -1


def _spawn_unknown(pool: ObjectPool, src) -> None:
    """Pool a species whose handler is only partly ported.

    The pit boss trio ($69/$6B/$6C) needs a live position for its measured
    opening; the renderer draws these as debug boxes (render.py)."""
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = LEVEL_OBJECT_UNKNOWN
    o.species = src.species
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    # docs/boss_hp.txt: Ovununu is 3 HP per eye.  The body takes no damage
    # (docs/PIT_BOSS.md 7.14), so it spawns inert.
    if src.species == PIT_EYE_SPECIES:
        o.hp = PIT_EYE_HP
    else:
        o.hp = 1
    o.max_hp = o.hp


def _spawn_belth_piece(pool: ObjectPool, src) -> None:
    """A Belth anchor record ($68): pieces park on the room's 21 anchors
    (docs/BELTH_68.md 7/8 -- every record position was observed as a parking
    spot in the take).  They self-delete on a per-record stagger so the live
    count churns the way the measurement shows (3-10 pieces); the controller
    re-spawns them during the fight.  Art is still pending, so they keep the
    unknown-species placeholder look."""
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = LEVEL_OBJECT_UNKNOWN
    o.species = src.species
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.state = 0
    o.hp = 1
    o.max_hp = 1
    # deterministic per-record stagger (flags 129..244 in area 9)
    o.timer = 0
    o.burst = 240 + (src.flags % 7) * 60   # $3A: frames until self-delete


def _spawn_ogre(pool: ObjectPool, src) -> None:
    """An ogre record ($63): a real enemy with its 1-pose sheet baked.
    States cycle idle -> armed -> airborne -> landed, and the landed
    phase slowly walks toward the player (measured on the stage-3 take:
    ~0.5-0.75 px/frame while grounded; docs/OGRE_63.md)."""
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = src.species
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    defn = enemy_defs.get(src.species, src.flags)
    if defn is not None:
        status = defn.get("status") or {}
        o.hp = max(1, as_int(status.get("hp"), 2))
        o.damage = max(0, as_int(status.get("contact_damage"), 1))
    else:
        rom_hp = hitboxes.hp(src.species)
        o.hp = (max(1, rom_hp) if rom_hp is not None and rom_hp < 0x80
                else 2)
    o.max_hp = o.hp
    o.state = 0
    o.substate = 0
    o.timer = 0
    o.facing = 1 if src.x < 512.0 else -1


def objects_init(pool: ObjectPool, level, player=None) -> None:
    # memset(pool, 0, sizeof(*pool)), then the phase default.
    for slot in pool.slots:
        _reset_object(slot)
    pool.events = 0
    pool.boss_alive = False
    pool.boss_defeated = False
    pool.boss_present = False
    pool.pit_fight = False
    pool.pit_rng = 0
    pool.dark_rng = DARK_RNG_SEED
    pool.zombie_rng = DARK_RNG_SEED
    pool.bonehands_rng = DARK_RNG_SEED
    pool.boss74_rng = DARK_RNG_SEED
    pool.boss74_1dd6 = 0
    pool.boss74_1dd8 = 0
    pool.boss74_1ddb = 0
    pool.boss74_1dd7 = 0
    pool.boss74_child76 = None
    pool.boss74_child77 = None
    pool.pit_parked = [9] * 10
    pool.pit_launched = 0
    pool.pit_dead = 0
    pool.pit_armed = 0
    pool.pit_opened = 0
    pool.pit_ctl = 0
    pool.pit_burst = 0
    pool.pit_wait = 0
    pool.pit_count = 0
    pool.pit_leave = 0
    pool.last_fire_piece = 0
    pool.last_talisman = 0
    pool.sfx_queue = []
    pool.light_count = 0
    pool.boss_phase = 1
    pool.boss_killed_species = -1
    pool.belth_spawned = False
    pool.belth_rng = 1
    pool.belth_piece_cd = BELTH_PIECE_SPAWN_CD
    # Authored spawners: the first drop lands at room entry, the rest
    # wait their cadence frames.  The extractor never writes a
    # "spawners" key, so anything here is authored intent -- the ROM's
    # own dynamic spawns (the gallery screens' pools) are NOT this.
    pool.spawner_queue = []
    for sp in getattr(level, "spawners", None) or []:
        _spawn_enemy(pool, SimpleNamespace(species=sp.species,
                                           flags=sp.flags,
                                           x=sp.x, y=sp.y))
        for i in range(1, sp.count):
            pool.spawner_queue.append((sp.species, sp.x, sp.y, sp.flags,
                                       i * max(1, sp.cadence)))
    # Explicit test hooks (DC_BOSS_*) mean the fight is being forced: skip
    # the measured room-entry delay so short runs can exercise it.
    pool.belth_wait = 0 if (env("DC_BOSS_X") or env("DC_BOSS_Y")
                            or env("DC_BOSS_HP")) else BELTH_SPAWN_DELAY
    # $96 is the script/NPC actor: the shopkeepers and the library old man in
    # 46..49/55, the avenue's townsperson in area 4, and the arena controller
    # in the boss rooms (52/53/54, where it shares the boss's position). The
    # extractor types every $96 record "boss", which blocks every door in the
    # room and shows a boss placeholder. In a room with a real boss it is the
    # controller and stays invisible; anywhere else it is a talkable NPC.
    room_has_boss = any(o.type == LEVEL_OBJECT_BOSS and o.species != 0x96
                        for o in level.objects)
    if env_flag("DC_DEBUG_OBJ"):
        eprint(f"objects: init with {len(level.objects)} level objects",
              flush=True)
    for src in level.objects:
        # Ported species whose runtime routine owns the slot.  The extractor
        # types them by their retail kind ("enemy" since the 2026-12-17
        # reclassification), so they dispatch by species before the type
        # table: Belth's anchors ($68), the ogre ($63), the mimic ($61), the
        # dark-room light/ghost/bat ($05/$1D/$73) and the pit trio
        # ($69/$6B/$6C) all have their own spawn function.
        if src.species == BELTH_SPECIES:
            _spawn_belth_piece(pool, src)
            continue
        if src.species == OGRE_SPECIES:
            _spawn_ogre(pool, src)
            continue
        if src.species == MIMIC_SPECIES:
            _spawn_enemy(pool, src)
            continue
        if src.species == LIGHT_SPECIES:
            _spawn_light(pool, src)
            continue
        if src.species in (GHOST_SPECIES, BAT_SPECIES):
            _spawn_dark_enemy(pool, src)
            continue
        if src.species in (PIT_CORE_SPECIES, PIT_BODY_SPECIES,
                           PIT_EYE_SPECIES):
            _spawn_unknown(pool, src)
            continue
        if src.species == ZOMBIE_SPECIES:
            _spawn_zombie(pool, src, level)
            continue
        if src.species == BONEHANDS_SPECIES:
            _spawn_bonehands(pool, src, level)
            continue
        if src.species == SPIKE_SPECIES:
            _spawn_spike(pool, src, player)
            continue
        if src.species == B74_SPECIES:
            _spawn_b74(pool, src, player)
            continue
        if src.type == LEVEL_OBJECT_URN:
            _spawn_urn(pool, src)
        elif src.type == LEVEL_OBJECT_ENEMY:
            _spawn_enemy(pool, src)
        elif src.type == LEVEL_OBJECT_PLATFORM:
            _spawn_platform(pool, src)
        elif src.type == LEVEL_OBJECT_PICKUP_CREST:
            _spawn_crest_item(pool, src)
        elif src.type == LEVEL_OBJECT_BOSS:
            if src.species == 0x96:
                if not room_has_boss:
                    _spawn_npc(pool, src)
            else:
                _spawn_boss(pool, src)
        elif src.type == LEVEL_OBJECT_NPC:
            _spawn_npc(pool, src)
        elif src.type == LEVEL_OBJECT_TALISMAN:
            _spawn_talisman(pool, src)
    if env_flag("DC_DEBUG_OBJ"):
        n = 0
        for i, o in enumerate(pool.slots):
            if o.active:
                eprint(f"objects: slot {i} type {int(o.type)} "
                      f"species {o.species} at {fx_to_float(o.x_fx):.0f},"
                      f"{fx_to_float(o.y_fx):.0f}", flush=True)
                n += 1
        eprint(f"objects: {n} active", flush=True)


def _player_touches(o: Object, player) -> bool:
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx) - HEART_HALF
    px = player.x
    py = player.y - 10.0
    return abs(ox - px) < 16.0 and abs(oy - py) < 20.0


# The player's own record half extents.  $809CA4 reads the player pointer at
# $1028 and adds its first two words to the caller's record before the box
# test; the port player is a 12x22 body (6x11 half extents).
PLAYER_PROBE_HALF = (6.0, 11.0)


def _probe_player_box(o: Object, player, dx: float, dy: float) -> bool:
    """$809CA4: the player inside the object's (dx, dy) record box.

    The ROM adds the player's own half extents to the record's first two
    words; the resulting range is symmetric around the object origin.  Used
    by the mimic ($61, record $81:DB5E = 64x64) and the other player-task
    traps.  The carry is inverted in the callers, so this returns "inside".
    """
    return (abs(player.x - fx_to_float(o.x_fx)) < dx + PLAYER_PROBE_HALF[0] and
            abs(player.y - fx_to_float(o.y_fx)) < dy + PLAYER_PROBE_HALF[1])


def _damage_player(player, ox: float, amount: int) -> None:
    if player.invuln_timer > 0 or player.hp <= 0:
        return
    # Time/Ultimate Gargoyle and Armor Talisman halve incoming damage.
    if (player.crest_form == CREST_TIME or
            player.crest_form == CREST_ULTIMATE or
            player.active_talisman == 2) and amount > 1:
        amount = (amount + 1) // 2
    player.hp -= amount
    if player.hp < 0:
        player.hp = 0
    player.invuln_timer = 60
    player.knockback_timer = 8
    player.knockback_dir = 1 if ox < player.x else -1
    player.hurt_event = True


# --------------------------------------------------------------------------
# Species $67 - Graveyard Ghoul
#
# Port of the ROM's own handler: init $83:AF19, update $83:AF74, which
# dispatches on $05 through the table at $AF7F and on $06 through per-state
# tables. States are even byte offsets, so each state has four substates
# (0/2/4/6):
#
#   0 $AF89  small hop loop        sub 0 decide, 2 windup, 4 airborne, 6 land
#   2 $B065  long hop              sub 0 face, 2 windup 32, 4 airborne, 6 land
#   4 $B0E4  stand and spit        sub 0 face, 2 windup 32, 4 three children
#                                  on a 64-frame cadence, 6 hold 32
#   6 $B1AF  leap / child flight   sub 0 aim, 2 fly, 4 impact, 6 despawn
#   8 $B249  cooldown              sub 0 wait $43, 2 re-check range
#
# The hop constants are the ROM's: launch `$22 = 0x0398` (`0x04D0` on odd
# hops), `$20 = 0x0050`, gravity `$26 = 0x0040`, `$34 -= 9` at launch and
# `+7` on landing. The long hop uses `$20 = 0x0120`, `$22 = 0x0540`.
# The live oracle trace (`/tmp/ghoul_trace`, 300 frames, area 1) confirms the
# observed order 4 -> 0(2,4,6) -> 0(2,...) with the 32/64/32 volley cadence.
# --------------------------------------------------------------------------
GHOUL_GRAVITY = 0x0040
GHOUL_RANGE_X = 0x00E0
GHOUL_RANGE_Y = 0x0050


def _ghoul_face(o: Object, p) -> None:
    o.facing = 1 if p.x_fx >= o.x_fx else -1


# $B2E8: |(x + 0x70) - player.x| < 0xE0, the $03 bit 6 flag set, and the
# player above the ghoul or no more than 0x50 below it.
def _ghoul_in_range(o: Object, p) -> bool:
    dx = (o.x_fx + 0x70 * FX_ONE) - p.x_fx
    if abs(dx) >= GHOUL_RANGE_X * FX_ONE:
        return False
    if not (o.flags & 0x40):
        return False
    dy = p.y_fx - o.y_fx  # y grows downward
    return dy < GHOUL_RANGE_Y * FX_ONE


# One applied step of the ROM's move + gravity, returning true on landing.
def _ghoul_move(o: Object, level) -> bool:
    o.x_fx += o.vx_fx
    o.y_fx += o.vy_fx
    o.vy_fx += GHOUL_GRAVITY
    fx = fx_to_float(o.x_fx)
    fy = fx_to_float(o.y_fx)
    if o.vy_fx > 0:
        surf = level_floor_at(level, fx, fy + 2.0)
        if surf is not None and surf <= fy + 10.0:
            o.y_fx = float_to_fx(surf)
            o.vx_fx = 0
            o.vy_fx = 0
            return True
    return False


# $B14F: the spit. The ROM spawns another $67 object at (+-0x13, -0x14) and
# sets its state to 6, so the "projectile" is a small diving ghoul.
def _ghoul_spit(pool: ObjectPool, o: Object) -> None:
    ox = fx_to_float(o.x_fx) + float(o.facing * 0x13)
    oy = fx_to_float(o.y_fx) - 0x14
    # The child is aimed at its parent's own x ($3F is written from $31 at
    # $B17C), so the distance band is the near one: vx = 0x80, vy = 0x03A0.
    # It does not home across the room; it lobs and falls.
    _spawn_enemy_shot(pool, ox, oy, o.facing * 0x0080, -0x03A0)


def _ghoul_update(o: Object, level, p, pool: ObjectPool) -> None:
    if env_flag("DC_DEBUG_GHOUL"):
        eprint(f"ghoul t={o.timer} st={o.state} sub={o.substate} "
              f"ph={o.phase} x={fx_to_float(o.x_fx):.1f} "
              f"y={fx_to_float(o.y_fx):.1f}", flush=True)
    if o.state == 0:  # $AF89 small hop loop
        if o.substate == 0:
            if _ghoul_in_range(o, p):
                _ghoul_face(o, p)
                o.hops = 0
                o.substate = 2
                o.phase = 3  # $3B = 3
            else:
                # $DEA2 picks at random; the port rotates deterministically so
                # a replay is reproducible: hop, volley, long hop.
                o.saved_state = (o.saved_state + 1) % 3
                if o.saved_state == 1:
                    o.state = 4
                    o.substate = 0
                elif o.saved_state == 2:
                    o.state = 2
                    o.substate = 0
                else:
                    # The rotation's third beat is the plain small hop.
                    _ghoul_face(o, p)
                    o.hops = 0
                    o.substate = 2
                    o.phase = 3
        elif o.substate == 2:
            _ghoul_face(o, p)
            o.phase -= 1
            if o.phase <= 0:
                o.y_fx -= 9 * FX_ONE  # $B2B1
                o.vx_fx = o.facing * 0x0050
                o.vy_fx = -0x04D0 if (o.hops & 1) else -0x0398
                o.substate = 4
        elif o.substate == 4:
            if _ghoul_move(o, level):
                o.y_fx += 7 * FX_ONE  # $B2C7
                o.substate = 6
                o.phase = 6
        elif o.substate == 6:
            o.phase -= 1
            if o.phase <= 0:
                o.hops += 1  # $B034
                if o.hops >= 3:
                    o.substate = 0
                else:
                    o.facing = -o.facing
                    o.substate = 2
                    o.phase = 3
        else:
            o.substate = 0

    elif o.state == 2:  # $B065 long hop
        if o.substate == 0:
            _ghoul_face(o, p)
            o.substate = 2
            o.phase = 0x20
        elif o.substate == 2:
            o.phase -= 1
            if o.phase <= 0:
                o.y_fx -= 9 * FX_ONE
                o.vx_fx = o.facing * 0x0120
                o.vy_fx = -0x0540
                o.substate = 4
                o.landings = 0
        elif o.substate == 4:
            if _ghoul_move(o, level):
                o.y_fx += 7 * FX_ONE
                o.substate = 6
                o.phase = 0x10
        elif o.substate == 6:
            o.phase -= 1
            if o.phase <= 0:
                o.state = 4  # $B0DD
                o.substate = 0
        else:
            o.substate = 0

    elif o.state == 4:  # $B0E4 stand and spit three children
        if o.substate == 0:
            _ghoul_face(o, p)
            o.substate = 2
            o.phase = 0x20
        elif o.substate == 2:
            o.phase -= 1
            if o.phase <= 0:
                o.substate = 4
                o.spit_left = 3  # $3D = 3
                o.spit_cd = 0x40  # $3C = 0x40
        elif o.substate == 4:
            o.spit_cd -= 1
            if o.spit_cd <= 0:
                _ghoul_spit(pool, o)
                o.spit_left -= 1
                o.spit_cd = 0x40
                if o.spit_left <= 0:
                    o.substate = 6
                    o.phase = 0x20
        elif o.substate == 6:
            o.phase -= 1
            if o.phase <= 0:
                # $B1AB jumps straight into the hop entry, not to the state
                # dispatcher, so a volley always ends in hops.
                _ghoul_face(o, p)
                o.state = 0
                o.hops = 0
                o.substate = 2
                o.phase = 3
        else:
            o.substate = 0

    elif o.state == 6:  # $B1AF leap, and the child's flight
        if o.substate == 0:
            _ghoul_face(o, p)
            o.target_x_fx = p.x_fx
            dx = o.target_x_fx - o.x_fx
            dist = abs(dx)
            # $DEB2/$DEBA/$DEC2: farther targets get more speed and lift.
            if dist > 96 * FX_ONE:
                o.vx_fx = o.facing * 0x0120
                o.vy_fx = -0x0540
            elif dist > 48 * FX_ONE:
                o.vx_fx = o.facing * 0x00C0
                o.vy_fx = -0x0480
            else:
                o.vx_fx = o.facing * 0x0080
                o.vy_fx = -0x03A0
            o.substate = 2
        elif o.substate == 2:
            if _ghoul_move(o, level):
                o.substate = 4
                o.phase = 8
                o.landings += 1
        elif o.substate == 4:
            o.phase -= 1
            if o.phase <= 0:
                o.substate = 6
                o.phase = 0x20
        elif o.substate == 6:
            o.phase -= 1
            if o.phase <= 0:
                o.active = False  # $828777
        else:
            o.substate = 0

    elif o.state == 8:  # $B249 cooldown
        if o.substate == 0:
            o.substate = 2
            o.hide_timer = 0x50  # $43 = 0x50
        elif o.substate == 2:
            o.hide_timer -= 1
            if o.hide_timer <= 0:
                if not _ghoul_in_range(o, p):
                    o.state = 4
                    o.substate = 0
                else:
                    o.state = 0
                    o.substate = 0
        else:
            o.substate = 0

    else:
        o.state = 0
        o.substate = 0


# --------------------------------------------------------------------------
# Species $7D - catacomb zombie (docs/ZOMBIE_7D.md)
#
# Init $83:E380, update $83:E43A (state table $83:E42E), handlers:
#   0 $E4B4  walk.  Animation 0 has five cursor entries (0/2/4/6/8); on each
#            cursor change the walk speed word comes from $81:EA47[cursor]
#            (0/3/2/1/2 px, away from the facing in $09) and the y bobs 0.5 px.
#            At cursor 8, last frame ($0E=1): $38 += 1; at 4 rolls $E676;
#            otherwise the $EA37[$38] RNG gate, face the player ($809E63) and
#            either keep walking (same side, $E650) or turn ($E531).
#   2 $E584  alert.  Animation 2; at cursor 4, last frame: if $39=$0A run the
#            attack gate $E5A3, else enter state $39 (6).
#   4 $E5DA  attack.  13-frame $3D countdown while $3E=0; then allocates a $7E
#            child (x +- 0x0C from $EA43, y - 8) and jumps to state 10 once
#            animation 4 leaves cursor 0 with $0E=1.  $7E is not modelled yet:
#            the body contact box covers the melee.
#   6 $E56C  recovery.  $3D (0x3B) countdown; at 0 -> state 8 when $3F!=0,
#            else the attack gate.
#   8 $E53B  turn.  Animation 8; at cursor 6, $0E=1: $0A ^= $40, $09 ^= 3
#            (1<->2), state 0, animation 0 reset.
#  10 $E629  short idle.  Animation 10; $0E=1 and cursor != 0 -> state 0.
#
# Animation scripts (cursor -> duration) measured from the area-6 take
# (replay poll, docs/ZOMBIE_7D.md): only the cursor values the handlers test
# and the entry durations are needed; the art bake will name the frames.
# --------------------------------------------------------------------------
ZOMBIE_SPECIES = 0x7D
ZOMBIE_PROJ_SPECIES = 0x7E
ZOMBIE_HP = 2                 # $36 = 2 (init $E38B)
ZOMBIE_HP_AREA41 = 6          # $E3A3: $008D == $52 -> $36 = 6
ZOMBIE_ANIM = {
    0: ((0, 15), (2, 14), (4, 17), (6, 11), (8, 12)),
    2: ((0, 14), (2, 10), (4, 13), (6, 9), (8, 9)),
    4: ((0, 16), (2, 8)),
    6: ((0, 59), (2, 10)),
    8: ((0, 16), (2, 15), (4, 14), (6, 12)),
    10: ((0, 15), (2, 8)),
}
# $81:EA47 words indexed by the animation-0 cursor value.
ZOMBIE_WALK_SPEED = {0: 0.0, 2: 3.0, 4: 2.0, 6: 1.0, 8: 2.0}
# $81:EA37 thresholds for $38 = 1..3.
ZOMBIE_ROLL_THRESHOLD = {1: 0x30, 2: 0x40, 3: 0x80}
# $81:EA3B/$EA3F bands indexed by $09 & 2 (0 = facing right, 2 = left).
ZOMBIE_ATTACK_BAND = ((0x1A, 0x1F), (0x12, 0x18))
ZOMBIE_ATTACK_BOX = (0x120, 0x80)   # $81:EA60 probe box
ZOMBIE_COOLDOWN = 0x3B              # $E684 $3D for the turn/recovery timer
ZOMBIE_ATTACK_FRAMES = 0x0D         # $E5C9 $3D before the $7E child
ZOMBIE_ALERT_ATTACK = 0x0A          # $39 = $0A: state 2 calls the attack gate


def _zombie_anim_reset(o: Object, anim_id: int) -> None:
    order = ZOMBIE_ANIM.get(anim_id, ZOMBIE_ANIM[0])
    o.anim_id = anim_id
    o.anim_cursor = order[0][0]
    o.anim_subtimer = order[0][1]


def _zombie_anim_tick(o: Object) -> None:
    """$80F83D on $7D: decrement the entry timer; at 0 advance the cursor."""
    order = ZOMBIE_ANIM.get(o.anim_id, ZOMBIE_ANIM[0])
    if o.anim_subtimer > 0:
        o.anim_subtimer -= 1
    if o.anim_subtimer > 0:
        return
    idx = 0
    for i, (cursor, _dur) in enumerate(order):
        if cursor == o.anim_cursor:
            idx = i
            break
    cursor, dur = order[(idx + 1) % len(order)]
    o.anim_cursor = cursor
    o.anim_subtimer = dur


def _zombie_rng(pool: ObjectPool) -> int:
    """$BC904B ($E4D2/$E66C/$E676): the 16-bit LCG, low byte."""
    seed = pool.zombie_rng & 0xFFFF
    high = ((seed * 3) >> 8) & 0xFF
    low = (high + (seed & 0xFF)) & 0xFF
    pool.zombie_rng = (high << 8) | low
    return low


def _zombie_alert(o: Object, mark_turn: bool = False) -> None:
    """$E682: state 2, $3D=0x3B, $39=6, animation 2 reset.

    $E531 increments $3F (the turn latch) before falling into $E682; the
    plain $E650 tail calls $E682 without touching $3F.
    """
    if mark_turn:
        o.anim_frame = (o.anim_frame + 1) & 0xFF
    o.spit_left = ZOMBIE_COOLDOWN   # $3D
    o.burst = 6                     # $39
    o.state = 2
    _zombie_anim_reset(o, 2)


def _zombie_roll(o: Object, pool: ObjectPool) -> None:
    """$E676: X=$0A, RNG; >= $C0 sets $39=$0A (attack intent) else $E682."""
    if _zombie_rng(pool) >= 0xC0:
        o.burst = ZOMBIE_ALERT_ATTACK
        o.state = 2
        _zombie_anim_reset(o, 2)
    else:
        _zombie_alert(o)


def _zombie_state10(o: Object) -> None:
    """$E645: state 10, animation 0x0A reset."""
    o.state = 0x0A
    _zombie_anim_reset(o, 0x0A)


def _zombie_dir_code(o: Object, player) -> int:
    return _dark_direction_code(player.x - fx_to_float(o.x_fx),
                                (player.y - 8.0) - fx_to_float(o.y_fx))


def _zombie_face_player(o: Object, player) -> None:
    """$809E63: $09 &= ~3; bit 0 set when the player is to the right."""
    if player is None:
        return
    side = 1 if player.x >= fx_to_float(o.x_fx) else 2
    o.move_dir = side
    o.facing = 1 if side == 1 else -1


def _zombie_check_direction(o: Object, pool: ObjectPool, player) -> None:
    """$E650: direction toward the player; $E676 or a turn roll."""
    if player is None:
        return
    code = _zombie_dir_code(o, player)
    t = code & 0x0F
    if t == 0 or t == 1 or t >= 0x0E:
        return
    if code & 0x10:
        _zombie_roll(o, pool)
        return
    if _zombie_rng(pool) >= 0x40:
        return
    _zombie_alert(o)


def _zombie_attack_gate(pool: ObjectPool, o: Object, player) -> None:
    """$E5A3: direction band ($EA3B/$EA3F) + $EA60 probe -> state 4."""
    if player is None:
        _zombie_state10(o)
        return
    code = _zombie_dir_code(o, player)
    o.spit_cd = code                # $3C stored for the $7E child
    idx = 1 if (o.move_dir & 2) else 0
    low, high = ZOMBIE_ATTACK_BAND[idx]
    if not (low <= code < high):
        _zombie_state10(o)
        return
    if not _probe_player_box(o, player, ZOMBIE_ATTACK_BOX[0],
                             ZOMBIE_ATTACK_BOX[1]):
        _zombie_state10(o)
        return
    o.spit_left = ZOMBIE_ATTACK_FRAMES   # $3D = 0x0D
    o.landings = 0                       # $3E = 0
    o.state = 4
    _zombie_anim_reset(o, 4)


def _zombie_walk_step(pool: ObjectPool, o: Object, level, player) -> None:
    """$E4F3: the frame the animation cursor changes while walking."""
    o.anim_phase = o.anim_cursor          # $40 = last cursor
    # 808C77/808CBF: the ROM's double move cancels; the net step is 808BED
    # with $20 = $EA47[cursor], and the y bobs half a pixel per step.
    o.walk_parity ^= 1
    o.y_fx = o.origin_y_fx + (0x80 if o.walk_parity else 0)
    speed = ZOMBIE_WALK_SPEED.get(o.anim_cursor, 0.0)
    if speed <= 0.0:
        return
    direction = 1 if (o.move_dir & 1) else -1
    nx_fx = o.x_fx + _c_int(direction * speed * FX_ONE)
    nx = fx_to_float(nx_fx)
    oy = fx_to_float(o.y_fx)
    # $808BED -> $91C7/$91D9: only the wall test; the ROM has no ledge test
    # (gravity in $808CBF handles drops).
    blocked = level_is_solid_at(level, nx + direction * 4.0, oy - 6.0)
    if blocked:
        # $808BED carry -> $E531 -> $E682: turn around and mark $3F.
        _zombie_alert(o, mark_turn=True)
        return
    o.x_fx = nx_fx


def _zombie_update(pool: ObjectPool, o: Object, level, player) -> None:
    """Species $7D: update $83:E43A state machine (docs/ZOMBIE_7D.md)."""
    _zombie_anim_tick(o)

    if o.state == 0:                     # $E4B4 walk
        if o.anim_cursor != o.anim_phase:
            _zombie_walk_step(pool, o, level, player)
            return
        if o.anim_cursor == 8 and o.anim_subtimer == 1:
            o.hops += 1                  # $38
            if o.hops == 4:
                _zombie_roll(o, pool)    # $E676
                return
            if _zombie_rng(pool) >= ZOMBIE_ROLL_THRESHOLD.get(o.hops, 0x100):
                return
            o.hops = 0
            o.phase = o.move_dir         # $3B = $09
            _zombie_face_player(o, player)
            if o.move_dir == o.phase:
                _zombie_check_direction(o, pool, player)   # $E650
            else:
                o.move_dir = o.phase
                o.facing = 1 if (o.move_dir & 1) else -1
                _zombie_alert(o, mark_turn=True)           # $E531
        return

    if o.state == 2:                     # $E584 alert
        if o.anim_subtimer == 1 and o.anim_cursor == 4:
            if o.burst == ZOMBIE_ALERT_ATTACK:
                _zombie_attack_gate(pool, o, player)
            else:
                o.state = o.burst        # 6
                _zombie_anim_reset(o, o.burst)
        return

    if o.state == 4:                     # $E5DA attack
        if o.landings == 0:              # $3E == 0
            o.spit_left -= 1
            if o.spit_left <= 0:
                o.landings = 1           # $3E = 1 (spawn already released)
                # $82877B species $7E child at x +- 0x0C, y - 8: the $7E
                # machine is not ported yet; see docs/ZOMBIE_7D.md.
        if o.anim_subtimer == 1 and o.anim_cursor != 0:
            _zombie_state10(o)
        return

    if o.state == 6:                     # $E56C recovery countdown
        o.spit_left -= 1
        if o.spit_left <= 0:
            if o.anim_frame != 0:        # $3F
                o.state = 8
                _zombie_anim_reset(o, 8)
            else:
                _zombie_attack_gate(pool, o, player)
        return

    if o.state == 8:                     # $E53B turn around
        if o.anim_subtimer == 1 and o.anim_cursor == 6:
            o.anim_frame = 0
            o.body_flags ^= 0x40
            o.move_dir ^= 3
            o.facing = 1 if (o.move_dir & 1) else -1
            o.state = 0
            _zombie_anim_reset(o, 0)
        return

    if o.state == 0x0A:                  # $E629 short idle
        if o.anim_subtimer == 1 and o.anim_cursor != 0:
            o.state = 0
            _zombie_anim_reset(o, 0)
        return

    o.state = 0                           # unknown state: recover to 0
    _zombie_anim_reset(o, 0)


def _spawn_zombie(pool: ObjectPool, src, level=None) -> None:
    """$83:E380 init for a $7D room record (variant A; flags $80 in 6/7)."""
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = ZOMBIE_SPECIES
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.hp = (ZOMBIE_HP_AREA41 if getattr(level, "area_id", None) == 41
            else ZOMBIE_HP)
    o.max_hp = o.hp
    o.damage = 1
    subtype = src.flags & 0x7F
    # $E391: $09 = 2 when $03 == 0 else 1 ($03 is the record flags byte).
    o.move_dir = 1 if subtype else 2
    o.facing = 1 if (o.move_dir & 1) else -1
    # $E39B/$E3D8: $0A = $20, then $809B53 mirrors the facing into bit $40.
    o.body_flags = 0x20 | (0x40 if (o.move_dir & 1) else 0)
    o.vx_fx = 0x1A                       # $20 = $001A before the first step
    o.anim_frame = 0
    o.anim_phase = 0
    o.walk_parity = 0
    o.state = 0
    o.hops = 0
    o.burst = 0
    o.spit_cd = 0
    o.spit_left = 0
    o.landings = 0
    _zombie_anim_reset(o, 0)             # $E3D8: animation 0 reset


# --------------------------------------------------------------------------
# Species $65 - skeletal arms of the boneyard (docs/HANDS_65.md)
#
# Init $83:A6B6, update $83:A727 (table $A732: 0=A73C, 2=A7E7, 4=A82F,
# 6=A891, 8=A907; animation tick after the handler).
#   0 $A73C  hidden: sub 0 -> 2 (anim 0, $3A=8) -> 4.  Sub 4 gates on the
#            record side (flags bit 6: $B0 fires for the player on the left,
#            $F0 on the right), 4 nested $809CA4 probes $DD0F/13/17/1B
#            (6/56/96/120 x 80) into $3A zones, then RNG $BC904B picks
#            $DD1F[$3A + rng&15]: 0x81/82/83 -> state 2 ($3B=1/2/3), 4 or 6.
#            Player >= 0x2A below forces A=$81.  After every state-0 frame
#            $AA6F probes the tile at x +/- 0x30 (side from $0A bit 6),
#            y+8: attr & $E0 != $E0 -> state 6.
#   2 $A7E7  sub 0 spawns a $65 child ($AA57, child state 8; NOT modelled),
#            anim 2, $3A=0x39, $3D=0, $3C=0x0A; sub 2 runs $3A down to 0,
#            anim 0 reset, $3A=$3C; sub 4 runs it down, dec $3B: 0 -> state
#            0, else support probe: solid restarts sub 0, broken -> state 6.
#   4 $A82F  sub 0 spawns a child, anim 4, $3A=0x4E, $3C=0x0E; sub 2 at
#            $3A=$13 stores the |dx| band (+2/4/6/8/10 for 24/48/74/96/128
#            from $DDB7) in $3D, at 0 anim 0 and $3A=$10; sub 4 -> state 0.
#   6 $A891  sub 0 faces the player ($809E7F), anim 6, $3A=0x1E; sub 2 at
#            0 sets $20=0x0175, $26=0x40 and enters the hop; sub 4 moves x
#            with $808BED + gravity/$808CBF: ground/wall contact -> sub 6
#            (5 frames); sub 6 flips $09^=3 / $0A^=$40 and re-enters sub 4.
#   8 $A907  child bone: not ported (children are not spawned); see docs.
# --------------------------------------------------------------------------
BONEHANDS_SPECIES = 0x65
BONEHANDS_HP = 5
BONEHANDS_CHILD_HP = 1
BONEHANDS_TIMER_I = 0x39      # state 2 sub 0 $3A
BONEHANDS_TIMER_II = 0x0A     # state 2 $3C (second sub timer)
BONEHANDS_ATTACK_WIND = 0x4E  # state 4 sub 0 $3A
BONEHANDS_ATTACK_BAND = 0x13  # frame when state 4 measures |dx|
BONEHANDS_ATTACK_REST = 0x10  # state 4 sub 4 $3A
BONEHANDS_ALERT = 0x1E        # state 6 sub 0 $3A
BONEHANDS_HOP_VX = 0x0175     # $20/$21 word set by state 6 sub 2 ($75,$01)
BONEHANDS_GRAVITY = 0x0040    # $26
BONEHANDS_TURN_WAIT = 5       # state 6 sub 4 $3A after contact
BONEHANDS_PROBES = ((6, 80), (56, 80), (96, 80), (120, 80))
BONEHANDS_DECISION = (
    0x83, 0x82, 0x82, 0x82, 0x81, 0x81, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04,
    0x06, 0x06, 0x06, 0x06, 0x83, 0x83, 0x82, 0x82, 0x82, 0x82, 0x82, 0x81,
    0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x83, 0x83, 0x82, 0x82,
    0x82, 0x82, 0x82, 0x81, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04,
)
BONEHANDS_DX_BANDS = (24.0, 48.0, 74.0, 96.0, 128.0)   # $DDB7..


def _bonehands_rng(pool: ObjectPool) -> int:
    """$BC904B ($A7C6/$AA26): the shared 16-bit LCG, low byte."""
    seed = pool.bonehands_rng & 0xFFFF
    high = ((seed * 3) >> 8) & 0xFF
    low = (high + (seed & 0xFF)) & 0xFF
    pool.bonehands_rng = (high << 8) | low
    return low


def _bonehands_side(o: Object) -> int:
    """The wall side of a record: +0x30, or -0x30 when $0A bit 6 is set."""
    return -0x30 if (o.body_flags & 0x40) else 0x30


def _bonehands_support(o: Object, level) -> bool:
    """$AA6F: tile at (x + $AA6F offset, y + 8) has attr & $E0 == $E0."""
    attr = level_attr_at(level, fx_to_float(o.x_fx) + _bonehands_side(o),
                         fx_to_float(o.y_fx) + 8.0)
    return (attr & 0xE0) == 0xE0


def _bonehands_face_player(o: Object, player) -> None:
    """$809E7F: $09 bits 0-1 face the player; $0A bit 6 mirrors right."""
    side = 1 if player.x >= fx_to_float(o.x_fx) else 2
    o.move_dir = side
    o.body_flags = (o.body_flags & 0xBF) | (0x40 if (side & 1) else 0)
    o.facing = 1 if (side & 1) else -1


def _bonehands_state0_probe(o: Object, pool: ObjectPool, player) -> None:
    """$A762: side gate, nested boxes, RNG decision table."""
    if player is None:
        return
    flag = 0x40 if (o.body_flags & 0x40) else 0
    x = 0x40 if fx_to_float(o.x_fx) >= player.x else 0
    if x == flag:
        return
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)

    def inside(box):
        return (abs(player.x - ox) < box[0] + PLAYER_PROBE_HALF[0] and
                abs(player.y - oy) < box[1] + PLAYER_PROBE_HALF[1])

    if inside(BONEHANDS_PROBES[0]):          # $A788: inside 6 -> return
        return
    if inside(BONEHANDS_PROBES[1]):          # $A78C hit 56: zone 0
        o.burst = 0
    elif inside(BONEHANDS_PROBES[2]):        # $A799 hit 96: zone 0x10
        o.burst = 0x10
    elif inside(BONEHANDS_PROBES[3]):        # $A7AB hit 120: zone 0x20
        o.burst = 0x20
    else:                                    # $A7AB miss 120: return
        return
    # $A7AD: vertical gate
    dy = player.y - oy
    if dy >= 0x2A:
        value = 0x81
    else:
        value = BONEHANDS_DECISION[(o.burst + (_bonehands_rng(pool) & 0x0F))
                                   % len(BONEHANDS_DECISION)]
    if value & 0x80:
        o.phase = value & 0x7F                  # $3B
        o.state = 2
    else:
        o.state = value
    o.substate = 0


def _bonehands_state6_move(o: Object, level) -> bool:
    """$808BED + $808CBF while hopping: returns True on wall/ground contact."""
    direction = 1 if (o.move_dir & 1) else -1
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)
    hit = False
    nx_fx = o.x_fx + direction * o.vx_fx
    if level_is_solid_at(level, fx_to_float(nx_fx) + direction * 6.0,
                         oy - 6.0):
        hit = True
    else:
        o.x_fx = nx_fx
    # gravity step ($808CBF): $22 -= $26 (word $22 kept in o.vy_fx)
    o.vy_fx -= BONEHANDS_GRAVITY
    dy = -o.vy_fx
    ny_fx = o.y_fx + dy
    if dy > 0:
        surf = level_floor_at(level, fx_to_float(o.x_fx),
                              fx_to_float(ny_fx) + 2.0)
        if surf is not None and surf <= fx_to_float(o.y_fx) + 12.0:
            o.y_fx = float_to_fx(surf)
            o.vy_fx = 0
            hit = True
        else:
            o.y_fx = ny_fx
    elif dy < 0:
        if level_is_solid_at(level, fx_to_float(o.x_fx),
                             fx_to_float(ny_fx) - 4.0):
            o.vy_fx = 0
            hit = True
        else:
            o.y_fx = ny_fx
    return hit


def _bonehands_update(pool: ObjectPool, o: Object, level, player) -> None:
    """Species $65: update $83:A727 state machine (docs/HANDS_65.md)."""
    if o.state == 0:                     # $A73C hidden + probe
        sub = o.substate
        if sub == 0:
            o.substate = 2
            o.anim_id = 0
            o.burst = 8
        elif sub == 2:
            o.burst -= 1
            if o.burst <= 0:
                o.substate = 4
        elif sub == 4:
            _bonehands_state0_probe(o, pool, player)
        else:
            o.substate = 0
        if o.state == 0 and not _bonehands_support(o, level):
            o.state = 6
            o.substate = 0
        return

    if o.state == 2:                     # $A7E7 spawn loop
        sub = o.substate
        if sub == 0:
            o.substate = 2
            o.anim_id = 2
            o.burst = BONEHANDS_TIMER_I
            o.spit_left = 0
            o.spit_cd = BONEHANDS_TIMER_II
            # $AA57: a $65 child (state 8) is allocated here; its machine is
            # not ported yet (docs/HANDS_65.md state 8).
        elif sub == 2:
            o.burst -= 1
            if o.burst <= 0:
                o.substate = 4
                o.anim_id = 0
                o.burst = o.spit_cd
        elif sub == 4:
            o.burst -= 1
            if o.burst <= 0:
                o.phase -= 1
                if o.phase <= 0:
                    o.state = 0
                    o.substate = 0
                elif _bonehands_support(o, level):
                    o.substate = 0          # $A829 -> $A7F2: loop
                else:
                    o.state = 6
                    o.substate = 0
        else:
            o.substate = 0
        return

    if o.state == 4:                     # $A82F timed attack
        sub = o.substate
        if sub == 0:
            o.substate = 2
            o.anim_id = 4
            o.burst = BONEHANDS_ATTACK_WIND
            o.spit_cd = 0x0E
            # $AA57 child spawn (not modelled)
        elif sub == 2:
            if o.burst == BONEHANDS_ATTACK_BAND and player is not None:
                dx = abs(player.x - fx_to_float(o.x_fx))
                band = 0x0A
                for i, thresh in enumerate(BONEHANDS_DX_BANDS):
                    if dx < thresh:
                        band = 2 + 2 * i
                        break
                o.spit_left = band         # $3D
            o.burst -= 1
            if o.burst <= 0:
                o.substate = 4
                o.anim_id = 0
                o.burst = BONEHANDS_ATTACK_REST
        elif sub == 4:
            o.burst -= 1
            if o.burst <= 0:
                o.state = 0
                o.substate = 0
        else:
            o.substate = 0
        return

    if o.state == 6:                     # $A891 face, hop, turn
        sub = o.substate
        if sub == 0:
            o.substate = 2
            o.anim_id = 6
            if player is not None:
                _bonehands_face_player(o, player)
            o.burst = BONEHANDS_ALERT
        elif sub == 2:
            o.burst -= 1
            if o.burst <= 0:
                o.substate = 4
                o.vx_fx = BONEHANDS_HOP_VX
                o.vy_fx = 0
        elif sub == 4:
            if _bonehands_state6_move(o, level):
                o.substate = 6
                o.burst = BONEHANDS_TURN_WAIT
        elif sub == 6:
            o.burst -= 1
            if o.burst <= 0:
                o.substate = 4
                o.move_dir ^= 3
                o.body_flags ^= 0x40
                o.facing = 1 if (o.move_dir & 1) else -1
        else:
            o.substate = 0
        return

    if o.state == 8:                     # $A907 child bone: not ported
        return

    o.state = 0
    o.substate = 0


def _spawn_bonehands(pool: ObjectPool, src, level=None) -> None:
    """$83:A6B6 init for a $65 room record (HP 5; docs/HANDS_65.md)."""
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = BONEHANDS_SPECIES
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.hp = BONEHANDS_HP
    o.max_hp = o.hp
    o.damage = 1
    o.body_flags = int(src.flags)     # $0A = $03 (record flags)
    o.move_dir = 0                    # $09 (set by $809E7F in state 6)
    o.facing = 1 if (src.flags & 0x40) else -1
    o.hide_timer = 0x14               # $42
    o.state = 0
    o.substate = 0
    o.burst = 0
    o.phase = 0
    o.spit_cd = 0
    o.spit_left = 0
    o.hops = 0                        # $38 (child target index; parent 0)
    o.anim_id = 0
    o.anim_subtimer = 0
    o.anim_cursor = 0


# --------------------------------------------------------------------------
# Species $79 - bouncing skull-ball (docs/SKULL_79.md)
#
# Init $83:DF75, update $83:E09B (preamble $E09B, state table $E091:
# E0C5 E114 E258 E281 E2C3 = states 0,2,4,6,8), secondary $83:DFF9 (hit
# reaction), aux $83:DFD3 (sound only).  It spawns three $7A shards.
# --------------------------------------------------------------------------
SPIKE_SPECIES = 0x79
SPIKE_SHARD_SPECIES = 0x7A
SPIKE_HALF = (5, 12)                   # bank-$81 record $E9E8
SPIKE_PROBES = ((52, 80), (256, 80))   # $81:EA01 / $81:EA05 half extents
SPIKE_LAUNCH_VX = 0x0080
SPIKE_LAUNCH_VY = 0x0102
SPIKE_LAUNCH_AY = 6
SPIKE_KNOCK_VX = 0x0250
SPIKE_KNOCK_AX = 0x0021
SPIKE_FALL_VY = 0x03FF
SPIKE_FALL_AY = 0x002A
SPIKE_FALL_PHASE = 0x18
SPIKE_RESTORE_WAIT = 4                 # approx. of E1E2 $0F==4/$0E==1
# $81:E9EC / $81:E9EE: [hide 0, hide 1] for $03 bit 0 clear / set.
SPIKE_SPEED_TABLE = {0: (0x0180, 0x0144), 1: (0x0144, 0x0180)}
# $7A shard init ($83:E318) indexed by the child's $38:
# (vx, vy, y offset px, x offset px, anim id) from $81:EA09/0F/15/1B/21.
SHARD_TABLE = {
    0: (0x00C0, 0x0400, 12, 0, 0x0C),
    1: (0x010F, 0x02D4, -8, 8, 0x0E),
    2: (0x0180, 0x0200, -12, 4, 0x10),
}
SHARD_ANIM = 0x40                      # $26


def _s16(value: int) -> int:
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def _spike_face(o: Object, player, mirror: bool = True) -> None:
    """$809E63 ($809E7F with $0A bit 6): $09 low bits face the player."""
    if player is None:
        return
    side = 1 if player.x >= fx_to_float(o.x_fx) else 2
    o.move_dir = (o.move_dir & ~0x03) | side
    o.facing = 1 if (side & 1) else -1
    if mirror:
        o.body_flags = (o.body_flags & 0xBF) | (0x40 if (side & 1) else 0)


def _spike_move_x(o: Object) -> None:
    """$808C77: bit 1 (+) / bit 2 (-) move the x by vx."""
    bits = o.move_dir & 0x03
    if bits & 0x01:
        o.x_fx += o.vx_fx
    elif bits & 0x02:
        o.x_fx -= o.vx_fx


def _spike_move_y(o: Object) -> None:
    """$808C8B: bit 4 (+) / bit 8 (-) move the y by vy."""
    bits = o.move_dir & 0x0C
    if bits & 0x04:
        o.y_fx += o.vy_fx
    elif bits & 0x08:
        o.y_fx -= o.vy_fx


def _spike_spawn_shards(pool: ObjectPool, parent: Object) -> None:
    """$83:E2FA: three $7A shards with $38 = 2,1,0 and the parent's $09."""
    parent.phase = 0
    for index in (2, 1, 0):
        o = _alloc(pool)
        if o is None:
            return
        _reset_object(o)
        o.active = True
        o.type = OBJECT_ENEMY
        o.species = SPIKE_SHARD_SPECIES
        o.flags = 0
        # $82877B copies the parent's pixel position and $0A body flags.
        o.x_fx = (parent.x_fx >> 8) << 8
        o.y_fx = (parent.y_fx >> 8) << 8
        o.body_flags = parent.body_flags
        o.move_dir = parent.move_dir & 0xFF
        o.vy_fx = 0
        o.vx_fx = 0
        vx, vy, yoff, xoff, anim = SHARD_TABLE[index]
        o.spike_ay = SHARD_ANIM
        o.vx_fx = vx
        o.vy_fx = vy
        o.y_fx -= yoff * 256
        if o.body_flags & 0x40:
            o.x_fx += xoff * 256
        else:
            o.x_fx -= xoff * 256
        o.hops = index            # $38
        o.hp = 1
        o.max_hp = 1
        o.damage = 0
        o.anim_id = anim
        if index == 0:
            o.attack_flag = 2     # $0B = 2 when $38 == 0 (E35E)


def _spike_shard_update(pool: ObjectPool, o: Object, level,
                        player) -> None:
    """$83:E373 update for a $7A shard: gravity arc (clamped) + x move."""
    # $808D03: vy -= $26, clamp -0x600; y -= vy.
    o.vy_fx = _s16(o.vy_fx - o.spike_ay)
    if o.vy_fx < -0x0600:
        o.vy_fx = -0x0600
    o.y_fx -= o.vy_fx
    _spike_move_x(o)
    o.timer += 1
    x = fx_to_float(o.x_fx)
    y = fx_to_float(o.y_fx)
    if (o.timer > 600 or y > float(level.world_h) + 48.0 or y < -48.0 or
            x < level.play_min_x - 48.0 or x > level.play_max_x + 48.0):
        o.active = False


def _spike_launch(o: Object, anchor: int | None = None) -> None:
    """$83:E1B8..E1CB ($E18A): enter state 4 with the bounce velocity."""
    if anchor is None:
        anchor = (o.y_fx >> 8) & 0xFFFF
    o.spike_anchor = anchor & 0xFFFF
    o.vx_fx = SPIKE_LAUNCH_VX
    o.vy_fx = SPIKE_LAUNCH_VY
    o.spike_ay = SPIKE_LAUNCH_AY
    o.probe_timer = 0
    horiz = 1 if (o.body_flags & 0x40) else 2
    if o.flags & 0x01:
        o.hide_timer = 1
        vert = 0x04
        anim = 6
    else:
        o.hide_timer = 0
        vert = 0x08
        anim = 0x0A
    o.move_dir = horiz | vert
    o.facing = 1 if (horiz & 1) else -1
    o.state = 4
    o.anim_id = anim


def _spike_probe(o: Object, level, player) -> None:
    """$83:E15D: probe around (x, anchor - 12 px); on a hit launch.

    E15D temporarily writes $34 = $39 - 12 (pixel y) for $809CA4 and E18A
    then stores that same shifted value back into $39 (the anchor climbs
    12 px per successful probe).
    """
    if player is None:
        return
    centre_y = (o.spike_anchor - 12) & 0xFFFF
    half_w, half_h = SPIKE_PROBES[1 if (o.flags & 0x04) else 0]
    inside = (abs(player.x - fx_to_float(o.x_fx)) <
              half_w + PLAYER_PROBE_HALF[0] and
              abs(player.y - float(centre_y)) <
              half_h + PLAYER_PROBE_HALF[1])
    if inside:
        _spike_launch(o, anchor=centre_y)


def _spike_knock_step(pool: ObjectPool, o: Object) -> None:
    """$83:E1E2: while frozen, slide by vx (ax decel); then restore."""
    if o.vx_fx >= 0:
        _spike_move_x(o)
        o.vx_fx = _s16(o.vx_fx - o.spike_ax)
        return
    o.spike_pause += 1
    if o.spike_pause < SPIKE_RESTORE_WAIT:
        return
    o.spike_pause = 0
    o.move_dir = o.spike_saved_dir
    o.facing = 1 if (o.move_dir & 1) else -1
    o.turn_flag = 0
    o.anim_id = o.spike_saved_anim
    o.vx_fx = 0x0080


def _spike_on_hit(pool: ObjectPool, o: Object, player,
                  flags: int = 1) -> None:
    """$83:DFF9 hit reaction: knockback stun or the strong-hit shatter.

    ``flags`` is the attacker's $2E word ($82880F returns it in A); the
    player fireball carries 1 ($82:E41B).  Bit 4 ignores the hit; the
    $0C02 mask is the strong-hit branch (fragments + state 8).
    """
    if flags & 0x04:
        return
    if o.hops == 0:            # $38 == 0: aux sound only
        return
    _spike_face(o, player, mirror=False)
    if (o.move_dir & 0x03) != (o.target_x_fx & 0x03):
        # $DFC2: the player crossed sides since the last probe -> flip,
        # reset the animation and throw the three shards without a stun.
        o.move_dir ^= 0x03
        o.anim_id = 0
        _spike_spawn_shards(pool, o)
        return
    if (flags & 0x0C02) == 0:
        # $E057 ordinary hit.
        if o.turn_flag == 0:
            o.turn_flag = 1
            if o.state < 4:
                _spike_launch(o)
            o.spike_saved_dir = o.move_dir
            o.spike_saved_anim = o.anim_id
        o.anim_id = ((o.hops + 1) << 1) & 0xFF
        o.vx_fx = SPIKE_KNOCK_VX
        o.spike_ax = SPIKE_KNOCK_AX
        o.move_dir = (o.target_x_fx & 0x03) ^ 0x03
        o.facing = 1 if (o.move_dir & 1) else -1
        o.spike_pause = 0
        _spike_knock_step(pool, o)
        return
    # Strong hit: count, freeze, spawn the shards, enter the falling state.
    if not (flags & 0x02):
        o.spike_hits = (o.spike_hits + 1) & 0xFF
    o.turn_flag = 1
    o.hops = 0
    o.probe_timer = 0
    o.hp = 1
    _spike_spawn_shards(pool, o)
    # $E224.
    o.spike_ay = SPIKE_FALL_AY
    o.vy_fx = SPIKE_FALL_VY
    o.vx_fx = 0x0100
    o.state = 8
    o.anim_id = 0
    o.move_dir = (o.move_dir & 0x03) | 0x04
    o.spike_saved_dir = o.move_dir
    o.phase = SPIKE_FALL_PHASE
    o.hide_timer = 0
    o.spike_saved_anim = 4
    # $E078 / $E1CD tail (the $49 flag is already set, so $3D/$45 are not
    # re-saved).
    o.anim_id = 2
    o.vx_fx = SPIKE_KNOCK_VX
    o.spike_ax = SPIKE_KNOCK_AX
    o.move_dir = (o.target_x_fx & 0x03) ^ 0x03
    o.facing = 1 if (o.move_dir & 1) else -1
    o.spike_pause = 0
    _spike_knock_step(pool, o)


def _spike_state0(o: Object) -> None:
    """$83:E0C5: rise, brake at the top, rest phase 8 -> state 2."""
    if o.spit_cd != 0:
        o.phase = (o.phase - 1) & 0xFF
        if o.phase != 0:
            return
        o.phase = 8
        o.spit_cd = 0
        o.hide_timer = 0
        o.spike_ay = 8
        o.vy_fx = 0
        o.state = 2
        o.anim_id = 6
        return
    if ((o.vy_fx & 0xFFFF) >> 8) & 0xFF:
        o.hide_timer = (o.hide_timer + 1) & 0xFF
        o.spike_ay = 8
    o.y_fx -= o.vy_fx
    if o.hide_timer == 0:
        o.vy_fx = _s16(o.vy_fx + o.spike_ay)
    else:
        o.vy_fx = _s16(o.vy_fx - o.spike_ay)
    if o.vy_fx == 0:
        o.spit_cd = (o.spit_cd + 1) & 0xFF


def _spike_state2(o: Object) -> None:
    """$83:E114: mirror of state 0 (falls), rest phase 0x10 -> state 0."""
    if o.spit_cd != 0:
        o.phase = (o.phase - 1) & 0xFF
        if o.phase != 0:
            return
        o.phase = 0x10
        o.spit_cd = 0
        o.hide_timer = 0
        o.spike_ay = 8
        o.vy_fx = 0
        o.state = 0
        o.anim_id = 0x0A
        return
    if ((o.vy_fx & 0xFFFF) >> 8) & 0xFF:
        o.hide_timer = (o.hide_timer + 1) & 0xFF
        o.spike_ay = 8
    o.y_fx += o.vy_fx
    if o.hide_timer == 0:
        o.vy_fx = _s16(o.vy_fx + o.spike_ay)
    else:
        o.vy_fx = _s16(o.vy_fx - o.spike_ay)
    if o.vy_fx == 0:
        o.spit_cd = (o.spit_cd + 1) & 0xFF


def _spike_state4(o: Object) -> None:
    """$83:E258: decelerating flight; at vy 0 flip vertical bits -> 6."""
    _spike_move_y(o)
    _spike_move_x(o)
    o.vy_fx = _s16(o.vy_fx - o.spike_ay)
    if o.vy_fx != 0:
        return
    o.move_dir ^= 0x0C
    o.state = 6
    o.anim_id ^= 0x0C


def _spike_state6(o: Object) -> None:
    """$83:E281: accelerating return; toggle at the anchor pixel line."""
    _spike_move_y(o)
    _spike_move_x(o)
    o.vy_fx = _s16(o.vy_fx + o.spike_ay)
    ypix = (o.y_fx >> 8) & 0xFFFF
    anchor = o.spike_anchor & 0xFFFF
    if o.hide_timer == 0:
        if anchor >= ypix:
            return
    else:
        if anchor < ypix:
            return
    o.state = 4
    o.hide_timer ^= 1
    table = SPIKE_SPEED_TABLE[o.flags & 0x01]
    o.vy_fx = table[o.hide_timer & 0x01]


def _spike_state8(o: Object) -> None:
    """$83:E2C3: post-hit fall, phase 0x18 alternating acceleration."""
    _spike_move_y(o)
    _spike_move_x(o)
    if o.hide_timer != 0:
        o.vy_fx = _s16(o.vy_fx + o.spike_ay)
    else:
        o.vy_fx = _s16(o.vy_fx - o.spike_ay)
    o.phase = (o.phase - 1) & 0xFF
    if o.phase != 0:
        return
    o.phase = 0x18
    o.hide_timer ^= 1
    if o.hide_timer == 0:
        return
    o.move_dir ^= 0x0C
    o.anim_id ^= 0x04


def _spike_update(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:E09B preamble + state dispatch for a $79 skull-ball."""
    if o.probe_timer:
        o.probe_timer -= 1
        if o.probe_timer == 0:
            _spike_face(o, player, mirror=True)
            o.target_x_fx = o.move_dir & 0x03
            o.probe_timer = 0x10
            if (o.flags & 0xFF) != 2:
                _spike_probe(o, level, player)
    if o.turn_flag:
        _spike_knock_step(pool, o)
        return
    if o.state == 0:
        _spike_state0(o)
    elif o.state == 2:
        _spike_state2(o)
    elif o.state == 4:
        _spike_state4(o)
    elif o.state == 6:
        _spike_state6(o)
    elif o.state == 8:
        _spike_state8(o)


def _spawn_spike(pool: ObjectPool, src, player=None) -> None:
    """$83:DF75 init for a $79 room record."""
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = SPIKE_SPECIES
    o.flags = src.flags
    o.x_fx = float_to_fx(src.x)
    o.y_fx = float_to_fx(src.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.hp = 1
    o.max_hp = 1
    o.damage = 0
    o.hops = 3                # $38
    o.body_flags = 0x30       # $0A
    o.spike_anchor = (o.y_fx >> 8) & 0xFFFF   # $39
    o.spike_ay = 0x10         # $26
    o.vy_fx = 0               # $22
    o.vx_fx = 0
    o.phase = 0x10            # $3B
    o.attack_flag = 1         # $0B
    o.probe_timer = 0x10      # $3E
    o.anim_id = 0x0A          # $0D (init $80F81D with A = 0x0A)
    o.move_dir = 0
    o.target_x_fx = 0
    o.hide_timer = 0
    o.spit_cd = 0
    o.turn_flag = 0
    o.state = 0
    _spike_face(o, player, mirror=True)
    o.target_x_fx = o.move_dir & 0x03   # $3F


# --------------------------------------------------------------------------
# Species $75 - the ice-shard projectile spawned by the $74 boss
# (docs/BOSS_74.md; init $83:F01D, update $83:F0EE, secondary $83:F0A5,
# aux $83:F09E).  18 velocity slots $81:EB35/$81:EB63; $03 bit 0 is the
# spawner variant that emits $38 = 5..17 children and then frees itself.
# --------------------------------------------------------------------------
B75_SPECIES = 0x75
B75_VX = (0x021F, 0x0100, 0x0127, 0x005A, 0x0072, 0x0049, 0x0040, 0x0030,
          0x006E, 0x00AB, 0x016A, 0x0088, 0x0068, 0x0105, 0x00F2, 0x0279,
          0x020A, 0x024F, 0x00B5, 0x009C, 0x0200, 0x005A, 0x0068)  # 23 words $81:EB35
B75_VY = (0x02D4, 0x0400, 0x0376, 0x05A8, 0x0478, 0x0376, 0x0400, 0x054A,
          0x06ED, 0x0478, 0x02D4, 0x077B, 0x04E6, 0x04E6, 0x0653, 0x02D4,
          0x04E6, 0x0376, 0x05A8, 0x04E6, 0x0400, 0x02D4, 0x04E6)  # 23 words $81:EB63
B75_YOFF = (0x0010, 0x0008, 0x0010, 0x0020, 0x0020, 0x0008)  # $81:EB93
B75_SPAWN_FIRST = 5
B75_SPAWN_LAST = 0x11
B75_SPAWN_CD = 4


def _boss74_rng(pool: ObjectPool) -> int:
    """$BC904B shared LCG, private sequence so area-9 demos stay stable."""
    seed = pool.boss74_rng & 0xFFFF
    high = ((seed * 3) >> 8) & 0xFF
    low = (high + (seed & 0xFF)) & 0xFF
    pool.boss74_rng = (high << 8) | low
    return low


def _b75_init(o: Object, pool: ObjectPool) -> None:
    """$83:F01D init (after the raw slot fields are set, like $82877B)."""
    if o.flags & 0x01:
        return                      # spawner variant: update owns the fields
    subtype = o.flags & 0xFF
    if o.hops < 0x12:
        o.body_flags = 0x20
        if o.hops & 0x01:
            o.move_dir ^= 0x03
        if o.move_dir & 0x01:
            o.body_flags |= 0x40
    idx = o.hops
    if idx >= len(B75_VX):
        idx = 0
    o.spike_ay = 0x0040
    o.vy_fx = B75_VY[idx]
    o.vx_fx = B75_VX[idx]
    o.hops = 0
    if subtype != 2:
        o.anim_id = ((_boss74_rng(pool) & 0x03) << 1) & 0xFF
    else:
        slot = o.burst & 0x3F
        if slot >= len(B75_YOFF):
            slot = 0
        o.y_fx += B75_YOFF[slot] * 256
        o.anim_id = o.spike_anchor & 0xFF   # $39 was the anim id in $03==2


def _spawn_b75(pool: ObjectPool, parent, flags: int = 0, index: int = 0,
               move_dir: int | None = None,
               body_flags: int | None = None,
               burst: int | None = None,
               anchor: int | None = None) -> Object | None:
    """$82877B for $75: pixel-aligned position, then init F01D."""
    o = _alloc(pool)
    if o is None:
        return None
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = B75_SPECIES
    o.flags = flags
    o.x_fx = (parent.x_fx >> 8) << 8
    o.y_fx = (parent.y_fx >> 8) << 8
    if body_flags is None:
        body_flags = parent.body_flags if hasattr(parent, "body_flags") else 0
    o.body_flags = body_flags & 0xFF
    o.move_dir = (parent.move_dir if move_dir is None
                  else move_dir) & 0xFF
    o.hops = index & 0xFF
    o.hp = 1
    o.max_hp = 1
    o.damage = 0
    if burst is not None:
        o.burst = burst & 0xFF              # $3A ($03 == 2 variant)
    if anchor is not None:
        o.spike_anchor = anchor & 0xFF      # $39 (anim id for $03 == 2)
    _b75_init(o, pool)
    return o


def _b75_spawner_update(pool: ObjectPool, o: Object) -> None:
    """$83:F0AC: $38 = 5 -> 0x11 children, two per burst then free."""
    if o.hops == 0:
        o.hops = B75_SPAWN_FIRST
        o.phase = 2                # $3B: children left in this burst
        o.burst = B75_SPAWN_CD     # $3A: frames until the next burst
    if o.burst > 0:
        o.burst -= 1
        if o.burst > 0:
            return
    while True:
        _spawn_b75(pool, o, flags=0, index=o.hops,
                   move_dir=o.move_dir, body_flags=o.body_flags)
        o.hops = (o.hops + 1) & 0xFF
        if o.hops == B75_SPAWN_LAST:
            _spawn_b75(pool, o, flags=0, index=B75_SPAWN_LAST,
                       move_dir=o.move_dir, body_flags=o.body_flags)
            o.active = False       # $F089 -> falls into the aux $828777
            return
        o.phase = (o.phase - 1) & 0xFF
        if o.phase == 0:
            break
    o.phase = 2
    o.burst = B75_SPAWN_CD


def _b75_update(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:F0EE: spawner (flags bit 0) or the gravity arc projectile."""
    if o.flags & 0x01:
        _b75_spawner_update(pool, o)
        return
    o.anim_phase = 0              # stz $0C
    if o.hops == 4:
        o.hops = 0
        o.anim_phase = 0x80
    o.hops = (o.hops + 1) & 0xFF
    o.vy_fx = _s16(o.vy_fx - o.spike_ay)
    if o.vy_fx < -0x0600:
        o.vy_fx = -0x0600
    o.y_fx -= o.vy_fx
    if o.move_dir & 0x01:
        o.x_fx += o.vx_fx
    else:
        o.x_fx -= o.vx_fx
    o.timer += 1
    x = fx_to_float(o.x_fx)
    y = fx_to_float(o.y_fx)
    if (o.timer > 600 or y > float(level.world_h) + 64.0 or y < -64.0 or
            x < level.play_min_x - 64.0 or x > level.play_max_x + 64.0):
        o.active = False


# --------------------------------------------------------------------------
# Species $78 - the three orbiting $74 satellites (init $83:F4B7, update
# $83:F4FE, secondary $83:F4E7, aux $83:F4F9).  They copy the parent's pixel
# position and animation id, then step x by the three words at $81:EC4D
# (+16, -16, 0) every 2 frames cycling $38 0..2; the secondary frees them
# once the parent's $3A is 0 (or $1DD6 is set).
# --------------------------------------------------------------------------
B78_SPECIES = 0x78
B78_XOFF = (16, -16, 0)                # $81:EC4D words
B78_STEP = 2                           # $3F


def _spawn_b78(pool: ObjectPool, parent, index: int = 0) -> Object | None:
    """$83:EF1D spawn: raw slot at the parent pixel, caller's $38, then init."""
    o = _alloc(pool)
    if o is None:
        return None
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = B78_SPECIES
    o.flags = 0
    o.x_fx = (parent.x_fx >> 8) << 8
    o.y_fx = (parent.y_fx >> 8) << 8
    o.body_flags = parent.body_flags & 0xFF
    o.move_dir = parent.move_dir & 0xFF
    o.parent_obj = parent
    o.hops = index & 0xFF
    o.hp = 1
    o.max_hp = 1
    o.damage = 0
    # $83:F4B7 init.
    o.attack_flag = 2                  # $0B = 2
    o.phase = B78_STEP                 # $3F = 2
    o.hops = 0                         # stz $38
    o.anim_id = parent.anim_id         # lda $000D,X of $1DD4
    o.anim_subtimer = 1                # $0E
    o.anim_cursor = 0x12               # $0F
    return o


def _b78_update(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:F4FE update + $F4E7 secondary free condition."""
    if o.phase > 0:
        o.phase -= 1
    if o.phase == 0:
        o.phase = B78_STEP
        parent = o.parent_obj
        if parent is None:
            o.active = False
            return
        x = ((parent.x_fx >> 8) + B78_XOFF[o.hops % len(B78_XOFF)]) << 8
        o.x_fx = x
        o.hops = (o.hops + 1) % len(B78_XOFF)
    parent = o.parent_obj
    parent_3a = getattr(parent, "burst", 0) if parent is not None else 0
    if not (parent_3a != 0 and pool.boss74_1dd6 == 0):
        o.active = False
    o.timer += 1
    if o.timer > 600:
        o.active = False


# --------------------------------------------------------------------------
# Species $39 - the $74 boss's rising spike/debris projectile
# (init $85:AE83, update $85:AEC0, secondary $85:AEB9 = rtl, aux $85:AEBA =
# $828777).  $03 bit 7 gives vy=$80 (y -= vy), bit 6 toggles $0C every frame,
# bits 0-1 go to $0B, bits 4-5 to $0A, bits 2-3 pick the animation id
# (((v>>2)+2)<<1); it frees when the animation reaches $0E=1/$0F=$20 --
# measured in the boneyard take as 32 updates after spawn (slot 14:
# y 351 -> 335 at -0.5 px/frame, then the slot went stale).
# --------------------------------------------------------------------------
B39_SPECIES = 0x39
B39_LIFETIME = 32                      # measured cursor endpoint (32 updates)


def _spawn_b39(pool: ObjectPool, parent, flags: int = 0xB8,
               parent_offset: bool = False) -> Object | None:
    o = _alloc(pool)
    if o is None:
        return None
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = B39_SPECIES
    o.flags = flags
    o.x_fx = (parent.x_fx >> 8) << 8
    o.y_fx = (parent.y_fx >> 8) << 8
    o.hp = 1
    o.max_hp = 1
    o.damage = 1
    o.attack_flag = flags & 0x03         # $0B
    o.body_flags = flags & 0x30          # $0A
    o.anim_id = (((flags & 0x0C) >> 2) + 2) << 1
    o.vy_fx = 0x0080 if (flags & 0x80) else 0
    o.anim_phase = 0                     # $0C
    o.timer = 0
    if parent_offset:
        off = -16 if not (parent.move_dir & 0x02) else 16
        o.x_fx += off * 256
        o.y_fx += 37 * 256               # $ECDA: +$25
    return o


def _b39_update(pool: ObjectPool, o: Object, level, player) -> None:
    """$85:AEC0 update: optional rise, $0C toggle, free after 32 frames."""
    if o.flags & 0x80:
        o.y_fx -= o.vy_fx                # $808C99
    if o.flags & 0x40:
        o.anim_phase ^= 0xFF
    o.timer += 1
    if o.timer >= B39_LIFETIME:
        o.active = False


# --------------------------------------------------------------------------
# Species $77 - the $74 boss's persistent second child (init $83:F3CD,
# update $83:F486, secondary $83:F3F1, aux $83:F406).  It follows the parent
# through the parent's $1DD2 copy; when $1DDB is set the aux spawns five
# $75 flags-2 projectiles ($38 = 0x12..0x16, $3A = 4..0, $39 = $81:EC39
# bytes, $09 = $81:EC3E bytes with the parent-$0A bit 0x40 flip), then frees
# itself via $828777 after loading $1DD8 = 0x0A.  Without $1DDB it only
# ticks its own animation (skip when parent $42 != 0).
# --------------------------------------------------------------------------
B77_SPECIES = 0x77
B77_EC43 = (0x0008, 0x0000, 0x0000, 0x0008, 0x0000)  # words, r=0..4
B77_EC3E = (0x02, 0x01, 0x01, 0x02, 0x01)            # move_dir by r
B77_EC39 = (0x10, 0x0E, 0x10, 0x12, 0x12)            # $75 $39 (anim id)
B77_INIT_ANIM = 0x0C                                 # WRAM $0D5C in area 9


def _spawn_b77(pool: ObjectPool, parent) -> Object | None:
    """$74 init spawn: raw slot at the parent pixel, then init $F3CD."""
    o = _alloc(pool)
    if o is None:
        return None
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = B77_SPECIES
    o.flags = 0
    o.x_fx = (parent.x_fx >> 8) << 8
    o.y_fx = (parent.y_fx >> 8) << 8
    o.parent_obj = parent
    o.hp = 0                             # $36 unset: visual child
    o.max_hp = 0
    o.damage = 0
    o.body_flags = 0x20                  # $0A = $20
    o.spike_ay = 0x0040                        # $26 = $40
    o.anim_id = B77_INIT_ANIM            # $0D5C -> $08
    o.anim_ptr = 0xEC1D                  # $2A
    o.hops = 0                           # $38
    return o


def _b77_aux(pool: ObjectPool, o: Object, parent) -> None:
    """$83:F406 aux (folded into update)."""
    if not pool.boss74_1ddb:
        return                               # $808CBF is a no-op when still
    body = parent.body_flags if parent is not None else 0
    for k in range(5):
        r = 4 - k
        off = B77_EC43[r]
        md = B77_EC3E[r]
        if body & 0x40:
            md ^= 0x03
        child = _spawn_b75(pool, parent if parent is not None else o,
                           flags=2, index=0x12 + k, move_dir=md,
                           body_flags=body, burst=r, anchor=B77_EC39[r])
        if child is None:
            continue
        if body & 0x40:
            child.x_fx += off * 256
        else:
            child.x_fx -= off * 256
    pool.boss74_1dd8 = 0x0A
    o.active = False


def _b77_update(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:F486 update + $F3F1 secondary + $F406 aux."""
    parent = o.parent_obj
    if o.hops != 0:
        o.hops = 0
        if parent is not None:
            o.anim_id = parent.anim_id    # reload from parent $1DD4 $0D
        # $80F915 palette select by $81:EC21[anim] (visual only)
    elif parent is None or parent.saved_state == 0:
        pass                               # $80F83D anim tick (visual only)
    if pool.boss74_1dd6:
        o.body_flags |= 0x08              # secondary F3F1 flag bit
    _b77_aux(pool, o, parent)
    o.timer += 1


# --------------------------------------------------------------------------
# Species $76 - the $74 boss's persistent first child (init $83:F125,
# update $83:F2D8, secondary $83:F151, aux $83:F173).  The full visual state
# machine is mostly animation-table selection ($81:EBB5/$EBB9/$EBBD/$EBC1/
# $EBD1/$EC0D by the animation cursor $0F); the gameplay-relevant part is the
# mirror state 16/18 ($F3A6), which copies the parent's $05 and $0D, and the
# $F331/$F31B/$F383 state transitions (20->22, 26->28, 24->12) with $39=0.
# Aux $F173 (the $1DD8 countdown that launches $75 volleys) is NOT ported
# here; see docs/BOSS_74.md.
# --------------------------------------------------------------------------
B76_SPECIES = 0x76
B76_INIT_ANIM = 0x0C                # WRAM $0D5B in area 9


def _spawn_b76(pool: ObjectPool, parent) -> Object | None:
    """$74 init spawn: raw slot at the parent pixel, then init $F125."""
    o = _alloc(pool)
    if o is None:
        return None
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = B76_SPECIES
    o.flags = 0
    o.x_fx = (parent.x_fx >> 8) << 8
    o.y_fx = (parent.y_fx >> 8) << 8
    o.parent_obj = parent
    o.hp = 0                             # $36 unset: visual child
    o.max_hp = 0
    o.damage = 0
    o.body_flags = 0x20                  # $0A = $20
    o.spike_ay = 0x0040                        # $26 = $40
    o.anim_id = B76_INIT_ANIM            # $0D5B -> $08
    o.anim_table = 0xEBB5                # $28
    o.anim_ptr = 0xEBB1                  # $2A
    o.state = 0                          # $05
    o.substate = 0                       # $06
    o.bounce_fx = 0                      # $39
    return o


B76_EB9F = (0x06, 0x08, 0x0A, 0x0C)   # shot anim ids by RNG index
B76_EC19 = (0x02, 0x00, 0x01, 0x00)   # move_dir by ($40 & 2)


def _b76_phys(o: Object, level) -> bool:
    """Approximation of $808CBF for the $76 aux: gravity + floor carry.

    $76's own pixel position is re-imposed by the $74 secondary every frame,
    so the only observable result is the carry flag used by aux state 2
    (substate 2 -> 4).  Horizontal motion and the $808BED probe are omitted.
    """
    o.vy_fx = _s16(o.vy_fx - o.spike_ay)
    if o.vy_fx < -0x0600:
        o.vy_fx = -0x0600
    dy = -o.vy_fx
    if dy > 0:
        ny = o.y_fx + dy
        surf = level_floor_at(level, fx_to_float(o.x_fx),
                              fx_to_float(ny) + 2.0)
        if surf is not None and surf <= fx_to_float(o.y_fx) + 12.0:
            o.y_fx = float_to_fx(surf)
            o.vy_fx = 0
            return True
        o.y_fx = ny
    elif dy < 0:
        o.y_fx += dy
    return False


def _b76_aux(pool: ObjectPool, o: Object, level, parent) -> None:
    """$83:F173 aux (substate $06: 0 wait/countdown, 2 volley, 4 effect)."""
    sub = o.substate
    if sub == 0:
        if pool.boss74_1dd8 == 0:
            return                       # $F180: $808CBF (no velocity)
        pool.boss74_1dd8 = (pool.boss74_1dd8 - 1) & 0xFF
        if pool.boss74_1dd8 != 0:
            return
        pool.boss74_1dd6 = 0             # stz $1DD6
        o.substate = 2                   # inc $06 twice
        o.anim_id = 0x0E
        # $F1A2: save parent pixel y in $3E and x +/- $10 in $3A.
        py = (parent.y_fx >> 8) if parent is not None else (o.y_fx >> 8)
        o.eye_scale = py & 0xFFFF        # $3E
        sx = ((parent.x_fx >> 8) if parent is not None else (o.x_fx >> 8))
        sx += 0x10 if (o.body_flags & 0x40) else -0x10
        o.burst = sx & 0xFFFF            # $3A
        o.x_fx += (0x30 if (o.body_flags & 0x40) else -0x30) * 256
        o.vy_fx = 0x06ED                 # $22
        o.vx_fx = 0x0049                 # $20
        o.spit_left = 2                  # $40
        o.hops = 0x16                    # $38
        # Two flags-2 $75 out of $3A/$3E (indices 0x16 then 0x15).
        for r in (2, 1):
            md = 0x01 if (r & 2) else 0x02
            if (parent.body_flags if parent is not None else 0) & 0x40:
                md ^= 0x03
            child = _spawn_b75(
                pool, o, flags=2, index=o.hops, move_dir=md,
                body_flags=(parent.body_flags if parent is not None
                            else o.body_flags),
                burst=r, anchor=(r & 2))
            if child is not None:
                child.x_fx = (o.burst & 0xFFFF) << 8
            o.hops = (o.hops - 1) & 0xFF
        o.spit_left = 4                  # lda #4; sta $40
        # $1DDA from aux state 0 ($E79A): 1 if parent $0A bit 0x40 else 2.
        o.move_dir = (1 if ((parent.body_flags if parent is not None else 0)
                            & 0x40) else 2) & 0xFF
        o.hops = 5
        o.bounce_fx = 2                  # $39
        pool.boss74_1dd7 = (pool.boss74_1dd7 + 1) & 0xFF
        return
    if sub == 2:
        # $F241: $808CBF; carry -> substate 4 / anim 0x10 / $1DD7++.
        if _b76_phys(o, level):
            o.substate = 4
            pool.boss74_1dd7 = (pool.boss74_1dd7 + 1) & 0xFF
            o.anim_id = 0x10
        if o.spit_left == 0:
            return                       # $F2C2 anim tick
        o.spit_left = (o.spit_left - 1) & 0xFF
        if o.spit_left != 0:
            return
        # $F26A: spawn a stream of flags-2 $75 at ($3A, $3E); RNG picks
        # $39 = $EB9F[Y] (Y 0..3, different from the previous $3C).
        while True:
            while True:
                y = _boss74_rng(pool) & 0x03
                if y != o.spit_cd:
                    break
            o.spit_cd = y
            child = _spawn_b75(
                pool, o, flags=2, index=o.hops, move_dir=o.move_dir,
                body_flags=o.body_flags, burst=5, anchor=B76_EB9F[y])
            if child is not None:
                child.x_fx = (o.burst & 0xFFFF) << 8
                # $F278 writes the saved $3E pixel y before the deferred
                # $75 init adds $81:EB93[$3A] (burst = 5 here).
                child.y_fx = (((o.eye_scale & 0xFFFF) +
                               B75_YOFF[5]) << 8)
            o.hops = (o.hops + 1) & 0xFF
            if o.hops == 0x11:
                o.spit_left = 0
            elif o.hops == 0x12:
                return
            o.bounce_fx = (o.bounce_fx - 1) & 0xFF
            if o.bounce_fx != 0:
                continue                 # bne $F26A: next shot this frame
            o.bounce_fx = 2
            o.spit_left = 4
            return
    # substate 4 ($F2C7): when $1DD6 is set the ROM calls $8287E9 with
    # A=$F221 (engine effect hook, not modelled in the port).
    return


def _b76_update(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:F2D8 update + $F151 secondary + $F173 aux."""
    parent = o.parent_obj
    st = o.state
    if st in (0x10, 0x12):               # $F3A6 mirror parent state+anim
        o.anim_table = 0xEBB5
        o.bounce_fx = 0
        if parent is not None:
            o.state = parent.state & 0xFF
            o.anim_id = parent.anim_id & 0xFF
    elif st == 0x14:                     # $F331 -> state 22, anim 8
        o.bounce_fx = 0
        o.state = 0x16
        o.anim_id = 0x08
        o.anim_table = 0xEBBD
        o.anim_ptr = 0xEBB1
    elif st == 0x1A:                     # $F31B -> state 28, anim 6
        o.bounce_fx = 0
        o.state = 0x1C
        o.anim_id = 0x06
        o.anim_table = 0xEBBD
    elif st == 0x18:                     # $F383 -> state 12, anim 0x0E
        o.bounce_fx = 0
        o.state = 0x0C
        o.anim_id = 0x0E
        o.anim_table = 0xEBBD
    # Secondary $F151: $1DD6 != 0 resets substate/animation.
    if pool.boss74_1dd6:
        o.substate = 0
        o.anim_id = 0
    _b76_aux(pool, o, level, parent)
    o.timer += 1


# --------------------------------------------------------------------------
# Species $74 - the boneyard boss (docs/BOSS_74.md; init $83:E715,
# update $83:E94B).  First ported slice (2026-12-20): init, state $00
# (entry/proximity trigger), state $02 (ascent + $75 spawns), persistent
# children $76/$77, and the secondary's child position copy.  States
# $04..$24 are not ported yet (state $22/$34 is stored and left inert).
# --------------------------------------------------------------------------
B74_SPECIES = 0x74
B74_HP = 0x20
B74_START_WAIT = 90                # approximation of the state-0 room timer
B74_START_DX = 240.0
B74_START_DY = 160.0
B74_SPAWN_X = 0x07B0               # $0075 spawn at (1968, 352)
B74_SPAWN_Y = 0x0160
B74_VY_LEAP = 0x087C               # $22 on state 2 -> 34
B74_STATE_PTR = (0xE980, 0xE9EC, 0xEB88, 0xEB88, 0xEC5B, 0xED5D,
                 0xEDB2, 0xEE7B, 0xEB88, 0xEB88, 0xEC69, 0xED53,
                 0xEDD1, 0xEE0C, 0xEE32, 0xEB4B, 0xEB29, 0xEA7F,
                 0xEAF1)


def _b74_sync_children(pool: ObjectPool, o: Object) -> None:
    """$83:E92A: $76 = parent pixel -1, $77 = parent pixel -2."""
    px = (o.x_fx >> 8) & 0xFFFFFF
    py = (o.y_fx >> 8) & 0xFFFFFF
    for attr, delta in (("boss74_child76", 1), ("boss74_child77", 2)):
        child = getattr(pool, attr, None)
        if child is None:
            continue
        if not child.active:
            setattr(pool, attr, None)
            continue
        child.x_fx = ((px - delta) & 0xFFFFFF) << 8
        child.y_fx = ((py - delta) & 0xFFFFFF) << 8


def _spawn_b74(pool: ObjectPool, src, player=None) -> Object | None:
    """$83:E715 init: HP 32, two persistent children, state 0."""
    o = _alloc(pool)
    if o is None:
        return None
    _reset_object(o)
    o.active = True
    o.type = OBJECT_ENEMY
    o.species = B74_SPECIES
    o.flags = getattr(src, "flags", 0x80)
    o.x_fx = float_to_fx(getattr(src, "x", 1984.0))
    o.y_fx = float_to_fx(getattr(src, "y", 384.0))
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.hp = B74_HP
    o.max_hp = B74_HP
    o.damage = 1
    o.spike_ay = 0x0040              # $26 = 40
    o.ax = 0x0010                    # $24 = 0010
    o.saved_state = 1                # inc $42
    o.anim_ptr = 0xEA7C              # $2A
    o.anim_table = 0xEA8C            # $28
    o.spit_cd = 3                    # $3C = 03
    o.state = 0                      # $05
    o.timer = 0
    o.substate = 0
    o.hops = 0
    o.bounce_fx = 0
    o.spit_left = 0
    o.attack_flag = 0
    o.tail = 0
    o.anim_frame = 0
    # $809E63 faces the player: bit 0/1 of $09; $0A mirrors it with 0x40.
    bx = fx_to_float(o.x_fx)
    facing_right = True
    if player is not None:
        facing_right = getattr(player, "x", bx) >= bx
    o.move_dir = 1 if facing_right else 2
    o.body_flags = 0x20 | (0x40 if facing_right else 0x00)
    # spawn $76 then $77 and copy the $09 word (move_dir + $0A body).
    c76 = _spawn_b76(pool, o)
    c77 = _spawn_b77(pool, o)
    for c in (c76, c77):
        if c is not None:
            c.move_dir = o.move_dir
            c.body_flags = o.body_flags
    pool.boss74_child76 = c76
    pool.boss74_child77 = c77
    _b74_sync_children(pool, o)
    return o


def _b74_state0(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:E980: entry timer + probe; approximation uses proximity."""
    o.timer += 1
    if player is not None and o.timer >= B74_START_WAIT:
        dx = abs(getattr(player, "x", 0.0) - fx_to_float(o.x_fx))
        dy = abs(getattr(player, "y", 0.0) - fx_to_float(o.y_fx))
        if dx <= B74_START_DX and dy <= B74_START_DY:
            # $49=$00C4; $00|=40; $05=2; $39=2; $3C=0A; $3F=F0;
            o.attack_flag |= 0x40
            o.state = 0x02
            o.bounce_fx = 2          # $39
            o.spit_cd = 0x0A         # $3C
            o.anim_frame = 0xF0      # $3F
            o.hops = 0               # $38
            o.timer = 0
    _b74_sync_children(pool, o)


def _b74_state2(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:E9EC: countdown $3F then state 34 + flags-1 $75; $75 stream."""
    o.anim_frame = (o.anim_frame - 1) & 0xFFFF
    if o.anim_frame == 0:
        o.anim_frame = 0x14
        o.state = 0x22               # 34
        o.anim_ptr = 0xEA88          # $2A
        o.vy_fx = B74_VY_LEAP        # $22
        _spawn_b75(pool, o, flags=1, index=0, move_dir=o.move_dir,
                   body_flags=o.body_flags)
        _b74_sync_children(pool, o)
        return
    if o.bounce_fx != 0:             # dec $39; 0 -> 2 and toggle $38
        o.bounce_fx = (o.bounce_fx - 1) & 0xFF
        if o.bounce_fx == 0:
            o.bounce_fx = 2
            o.hops ^= 0x01
    if o.spit_cd != 0:               # dec $3C
        o.spit_cd = (o.spit_cd - 1) & 0xFF
    if o.spit_cd == 0:
        o.spit_cd = 5
        child = _spawn_b75(pool, o, flags=0, index=o.spit_left,
                           move_dir=o.move_dir, body_flags=o.body_flags)
        if child is not None:
            child.x_fx = B74_SPAWN_X << 8
            child.y_fx = B74_SPAWN_Y << 8
        o.spit_left = (o.spit_left + 1) & 0xFF
        if o.spit_left & 0x08:
            o.spit_left = 0
    o.y_fx -= 0x20                   # $33 -= $20 (0.125 px/frame)
    _b74_sync_children(pool, o)


B74_FALL_FLOOR_SLACK = 12.0


def _b74_gravity(o: Object) -> None:
    """$808D03: vy -= ay (clamp -0x600), y -= vy."""
    o.vy_fx = _s16(o.vy_fx - o.spike_ay)
    if o.vy_fx < -0x0600:
        o.vy_fx = -0x0600
    o.y_fx -= o.vy_fx


def _b74_fall_carry(o: Object, level) -> bool:
    """Approximation of the $808CBF carry used by states 34/24/26.

    Only when vy < 0 ($23 sign bit set).  Without the full $808BED helper we
    test the floor under the next y and treat contact as carry.
    """
    if o.vy_fx >= 0:
        return False
    ny = o.y_fx - o.vy_fx
    surf = level_floor_at(level, fx_to_float(o.x_fx),
                          fx_to_float(ny) + 2.0)
    if surf is not None and surf <= fx_to_float(o.y_fx) + B74_FALL_FLOOR_SLACK:
        o.y_fx = float_to_fx(surf)
        return True
    return False


def _b74_state34(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EA7F: $3F countdown; on flight/landing -> state 36."""
    if o.anim_frame != 0:
        o.anim_frame = (o.anim_frame - 1) & 0xFFFF
        if o.anim_frame != 0:
            _b74_sync_children(pool, o)
            return
        # $EA8B: stz $42; inc $38; $39=$40; child $1DD2 $38++,
        # child $1DD0 $39++, $05=$1E, anim 2.
        o.saved_state = 0
        o.hops = (o.hops + 1) & 0xFF
        o.bounce_fx = 0x40
        c77 = pool.boss74_child77
        if c77 is not None and c77.active:
            c77.hops = (c77.hops + 1) & 0xFF
        c76 = pool.boss74_child76
        if c76 is not None and c76.active:
            c76.bounce_fx = (c76.bounce_fx + 1) & 0xFF
            c76.state = 0x1E
            c76.anim_id = 2
    # $EAAA: if vy < 0 apply $808CBF; carry -> state 36 / $3F=0x1E / $39=4
    if o.vy_fx < 0 and _b74_fall_carry(o, level):
        o.state = 0x24
        o.anim_frame = 0x1E
        o.bounce_fx = 4
    # $EACB: jsl $808D03 (always, also on the frame of the transition)
    _b74_gravity(o)
    # $EACF: dec $39; old $39 bit 3 and toggle $38 every frame while $39>0.
    if o.bounce_fx != 0:
        old = o.bounce_fx
        o.bounce_fx = (o.bounce_fx - 1) & 0xFF
        # eor $01 / lsr: the carry path only touches the global $00C4 timer.
        o.hops ^= 0x01
    _b74_sync_children(pool, o)


def _b74_state36(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EAF1: $3F countdown -> state 32, $2A=$EA7C; $39=4 toggles $38."""
    if o.anim_frame != 0:
        o.anim_frame = (o.anim_frame - 1) & 0xFFFF
        if o.anim_frame == 0:
            o.state = 0x20
            o.anim_ptr = 0xEA7C
            _b74_sync_children(pool, o)
            return
        if o.bounce_fx != 0:
            o.bounce_fx = (o.bounce_fx - 1) & 0xFF
            if o.bounce_fx == 0:
                o.bounce_fx = 4
                o.hops ^= 0x01
        _b74_sync_children(pool, o)
        return
    # $3F already 0: the ROM dec wraps; keep the state inert for now.
    _b74_sync_children(pool, o)


B74_EB88_STATE = (0x0E, 0x04, 0x06, 0x08, 0x0A, 0x0C)   # $EABF bytes
B74_EA70 = (0xEA8C, 0xEA8C, 0xEA8C, 0xEA8C, 0xEA90, 0xEA94)  # words
B74_EACB = (0x0A, 0x00, 0x0C, 0x06, 0x04, 0x02)           # words $EACB
B74_STATE30_WAIT = 60              # approx. of the $0F==$0E cursor wait


def _b74_select_eb88(pool: ObjectPool, o: Object) -> None:
    """$EBF4 tail: state/anim table indexed by $38 ($EB88 block)."""
    idx = o.hops if o.hops < len(B74_EB88_STATE) else 0
    o.state = B74_EB88_STATE[idx]
    o.anim_table = B74_EA70[idx]
    o.anim_id = B74_EACB[idx]
    if o.state in (0x08, 0x0A, 0x0C, 0x0E):
        o.timer = 0
        o.hide_timer = 0


def _b74_ebc3(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EBC3..$EC15 body of the $EB88 block (also called by state 30).

    Probe $EAAF is approximated as 'no carry' for now.
    """
    o.phase = (o.phase + 1) & 0xFF        # inc $3B
    o.hide_timer = 0
    o.spit_cd = 0x2D                      # $3C
    o.tail_b = 0x16                       # $4B = $3C >> 1
    o.vx_fx = 0x70                        # $20
    # $809CA4 with Y=$EAAF: no carry in this slice -> $20=0x4B, $38++, ...
    o.vx_fx = 0x4B
    o.hops = (o.hops + 1) & 0xFF
    o.spit_cd = 0x32
    o.tail_b = 0x19
    o.move_dir ^= 0x03
    _b74_select_eb88(pool, o)
    _b74_ebc3_child(pool)


def _b74_state32(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EB29: hand off to state 30 and advance the two children."""
    o.state = 0x1E
    o.timer = 0
    c77 = pool.boss74_child77
    if c77 is not None and c77.active:
        c77.hops = (c77.hops + 1) & 0xFF
    c76 = pool.boss74_child76
    if c76 is not None and c76.active:
        c76.state = 0x1A
        c76.bounce_fx = (c76.bounce_fx + 1) & 0xFF
    o.anim_id = 0x06
    _b74_sync_children(pool, o)


def _b74_state30(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EB4B: wait $0F==$0E (timer approx.), then enter the $EB88 block."""
    o.timer += 1
    if o.timer < B74_STATE30_WAIT:
        _b74_sync_children(pool, o)
        return
    # $EB51..$EB84
    o.tail = 0x12                         # $37 = $12 (sound/timer id)
    o.attack_flag ^= 0x40                 # lda $00; eor #$40; sta $00
    o.hops = 1                            # $38 = 1
    c76 = pool.boss74_child76
    if c76 is not None and c76.active:
        c76.hops = 1                      # child $1DD0 $38 = 1
        c76.bounce_fx = (c76.bounce_fx + 1) & 0xFF
        c76.state = 0x12                  # $05 = $12
    o.burst = 2                           # $3A = 2
    _b74_ebc3(pool, o, level, player)
    _b74_sync_children(pool, o)


B74_EED2_TABLES = ((0x03, 0x04, 0x05, 0x04),   # $EAED (far)
                   (0x01, 0x03, 0x03, 0x05),   # $EAF1 (mid)
                   (0x01, 0x03, 0x05, 0x05))   # $EAF5 (near)
B74_EB88_WAIT = 24                 # approx. of the $0F==6 cursor reset
B74_STATE10_WAIT = 20              # approx. of the $ED5D cursor sequence
B74_STATE14_WAIT = 18              # approx. of the $EE7B cursor script
B74_STATE20_VOLLEY = 18            # approx. of $0E==$7F at cursor $16
B74_STATE20_END = 36               # approx. transition to state 22
B74_STATE24_WAIT = 18              # approx. of $0F==6 at $EDD1
B74_STATE28_WAIT = 20              # approx. of $0F==$1C/$0E==1


def _b74_probe_level(o: Object, player) -> int:
    """Approximation of $F002 probes $EAB3/$EAB7 -> $3E 0/1/2."""
    if player is None:
        return 0
    dx = abs(getattr(player, "x", 0.0) - fx_to_float(o.x_fx))
    if dx <= 64.0:
        return 2
    if dx <= 144.0:
        return 1
    return 0


def _b74_eed2(pool: ObjectPool, o: Object, player) -> None:
    """$83:EED2: RNG picks $38 (1..5) from the 3x4 table, no immediate repeat."""
    o.anim_phase = _b74_probe_level(o, player)           # $3E
    table = B74_EED2_TABLES[o.anim_phase % 3]
    prev = o.ret_timer & 0xFF                            # $47
    attempts = o.bounce_fx & 0xFF                        # $39
    for _ in range(8):
        r = _boss74_rng(pool) & 0xF0
        y = 0 if r < 0x20 else 1 if r < 0x60 else 2 if r < 0xA0 else 3
        val = table[y]
        if val == prev:
            attempts += 1
            o.bounce_fx = attempts & 0xFF
            if attempts < 3:
                continue
            o.hops = val
            return
        o.bounce_fx = 0
        o.hops = val
        o.ret_timer = val
        return
    o.hops = table[0]


def _b74_ec16(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EC16 shared tail for the $EB88 states (cursor wait approx.)."""
    o.vx_fx = 0
    o.hide_timer += 1
    if o.hide_timer >= B74_EB88_WAIT:
        o.phase = 0                   # $3B = 0 (cursor reached 6)


def _b74_state_eb88(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EB88 body shared by states 4/6/16/18."""
    if o.phase != 0:                  # $3B != 0 -> $EC16 tail
        _b74_ec16(pool, o, level, player)
        _b74_sync_children(pool, o)
        return
    # $809E63 facing (also mirrors the facing bit in $0A bit 0x40).
    if player is not None:
        right = getattr(player, "x", fx_to_float(o.x_fx)) >= fx_to_float(o.x_fx)
        o.move_dir = (o.move_dir & ~0x03) | (0x01 if right else 0x02)
        o.body_flags = ((o.body_flags & ~0x40) |
                        (0x40 if right else 0x00))
    c76 = pool.boss74_child76
    if c76 is not None and c76.active:
        c76.bounce_fx = (c76.bounce_fx + 1) & 0xFF
        c76.state = 0x12
    o.hops = 0                        # $38 = 0
    if c76 is None or not c76.active or o.move_dir != c76.move_dir:
        _b74_select_eb88(pool, o)
        _b74_ebc3_child(pool)
        _b74_sync_children(pool, o)
        return
    o.hops = 1
    if o.burst != 0:                  # dec $3A
        o.burst = (o.burst - 1) & 0xFF
        if o.burst == 0:
            _b74_eed2(pool, o, player)
            if o.hops == 1:
                o.burst = (o.burst + 1) & 0xFF
            else:
                _b74_select_eb88(pool, o)
                _b74_ebc3_child(pool)
                _b74_sync_children(pool, o)
                return
    else:
        o.burst = 4                   # lda #4; sta $3A
    _b74_ebc3(pool, o, level, player)
    _b74_sync_children(pool, o)


def _b74_ebc3_child(pool: ObjectPool) -> None:
    c77 = pool.boss74_child77
    if c77 is not None and c77.active:
        c77.hops = (c77.hops + 1) & 0xFF


def _b74_spawn_efd7(pool: ObjectPool, o: Object) -> None:
    """$83:EFD7: 5 flags-0 $75 at parent y+32px, $38 = 4..0."""
    y = ((o.y_fx >> 8) + 0x20) & 0xFFFFFF
    for idx in (4, 3, 2, 1, 0):
        c = _spawn_b75(pool, o, flags=0, index=idx, move_dir=o.move_dir,
                       body_flags=o.body_flags)
        if c is not None:
            c.x_fx = (o.x_fx >> 8 & 0xFFFFFF) << 8
            c.y_fx = y << 8


def _b74_state8(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EC5B: $20=$0400 and straight to state 20."""
    o.vx_fx = 0x0400
    o.state = 0x14
    o.timer = 0
    o.tail_a = 0                      # $4A flag: volley already spawned
    _b74_sync_children(pool, o)


def _b74_state10(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:ED5D: cursor waits; approximation -> state 4 after 20 frames."""
    o.timer += 1
    if o.timer >= B74_STATE10_WAIT:
        o.state = 0x04
        o.timer = 0
    _b74_sync_children(pool, o)


def _b74_state12(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EDB2: random 0/1 in $3E on entry from state 10, then state 24."""
    ap = o.anim_phase
    if ap not in (0, 1):
        o.anim_phase = 0
        r = _boss74_rng(pool) & 0xF0
        if r >= 0xA0:
            o.anim_phase = 1
    o.state = 0x18
    o.hide_timer = 0
    o.timer = 0
    _b74_sync_children(pool, o)


def _b74_state14(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EE7B: animation/cursor script; approximation -> state 4."""
    o.hide_timer += 1
    if o.hide_timer >= B74_STATE14_WAIT:
        # cursor==0/$0E==8 path: copy $09 to children, toggle $0A, state 4
        for attr in ("boss74_child76", "boss74_child77"):
            c = getattr(pool, attr, None)
            if c is not None and c.active:
                c.move_dir = o.move_dir
        o.body_flags ^= 0x40
        o.state = 0x04
        if o.anim_table == 0xEA98:
            o.anim_table = 0xEA8C
    _b74_sync_children(pool, o)


def _b74_state20(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EC69: 3 $78 satellites + periodic $39; then state 22."""
    o.timer += 1
    c76 = pool.boss74_child76
    # $EC8F when cursor reaches $16 and $0E==$7F: satellites + $39 stream.
    if o.tail_a == 0 and o.timer >= B74_STATE20_VOLLEY:
        if player is not None:
            right = getattr(player, "x", fx_to_float(o.x_fx)) >= \
                fx_to_float(o.x_fx)
            o.move_dir = (o.move_dir & ~0x03) | (0x01 if right else 0x02)
        if c76 is not None and c76.active:
            if o.move_dir != c76.move_dir:
                c76.burst = 0
                o.state = 0x04
                _b74_sync_children(pool, o)
                return
            c76.burst = (c76.burst + 1) & 0xFF
        o.anim_table = 0xEA90
        for i in range(3):
            _spawn_b78(pool, o, index=0x2A + i)
        o.tail_a = 1
        o.tail_c = 1                  # $4C = 1
    if o.tail_a:
        o.tail_c = (o.tail_c - 1) & 0xFF
        if o.tail_c == 0:
            o.tail_c = 3              # $4C = 3
            _spawn_b39(pool, o, flags=0xB8, parent_offset=True)
    if o.timer >= B74_STATE20_END:
        # $ED0B: children counters and state 22.
        c77 = pool.boss74_child77
        if c77 is not None and c77.active:
            c77.hops = (c77.hops + 1) & 0xFF
        if c76 is not None and c76.active:
            c76.bounce_fx = (c76.bounce_fx + 1) & 0xFF
            c76.burst = 0
            c76.state = 0x14
        o.state = 0x16                # 22
        o.anim_frame = 0x39
        o.anim_id = 0x08
        o.anim_table = 0xEA8C
        o.timer = 0
    _b74_sync_children(pool, o)


def _b74_state22(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:ED53: $3F countdown then state 4."""
    o.anim_frame = (o.anim_frame - 1) & 0xFFFF
    if o.anim_frame == 0:
        o.state = 0x04
    _b74_sync_children(pool, o)


def _b74_state24(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EDD1: descent; cursor 6 -> state 26 with the dive parameters."""
    o.anim_ptr = 0xEA80
    o.hide_timer += 1
    if o.hide_timer >= B74_STATE24_WAIT:
        o.state = 0x1A                # 26
        o.y_fx -= 8 * 256             # $34 -= 8 px
        o.anim_phase = (o.anim_phase * 2) & 0xFF
        o.vy_fx = 0x06ED              # $22
        o.vx_fx = 0x0180              # $20 (overrides $EAFD read)
        o.anim_table = 0xEA8C         # $28
        o.timer = 0
    _b74_sync_children(pool, o)


def _b74_state26(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EE0C: dive; when 808CBF carries -> EFD7 + state 28."""
    carry = _b74_fall_carry(o, level)
    if carry:
        _b74_spawn_efd7(pool, o)
        o.state = 0x1C                # 28
        o.anim_frame = 2
        o.hops = 0
        o.hide_timer = 0
        o.tail = 0                    # $49 = $00C4 (global, ignored)
        o.timer = 0
    else:
        _b74_gravity(o)
    _b74_sync_children(pool, o)


def _b74_state28(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:EE32: cursor $1C/$0E=1 -> $2A=EA7C, y -= 12 px, state 4."""
    o.hide_timer += 1
    if o.hide_timer >= B74_STATE28_WAIT:
        o.anim_ptr = 0xEA7C
        o.y_fx -= 0x0C * 256
        o.state = 0x04
        o.hide_timer = 0
        o.timer = 0
    else:
        o.anim_frame = (o.anim_frame - 1) & 0xFFFF
        if o.anim_frame == 0:
            o.anim_frame = 2
            o.hops ^= 0x01
    _b74_sync_children(pool, o)


def _b74_update(pool: ObjectPool, o: Object, level, player) -> None:
    """$83:E94B update dispatch (ported slice: 0, 2, 4/6/16/18, 30..36)."""
    # Secondary $83:E8DF runs after update in the ROM: child position copy
    # and (when ported) the hit scan/HP flash.  Sync is done per state too.
    if o.state == 0x00:
        _b74_state0(pool, o, level, player)
    elif o.state == 0x02:
        _b74_state2(pool, o, level, player)
    elif o.state == 0x22:
        _b74_state34(pool, o, level, player)
    elif o.state == 0x24:
        _b74_state36(pool, o, level, player)
    elif o.state == 0x20:
        _b74_state32(pool, o, level, player)
    elif o.state == 0x1E:
        _b74_state30(pool, o, level, player)
    elif o.state in (0x04, 0x06, 0x10, 0x12):
        _b74_state_eb88(pool, o, level, player)
    elif o.state == 0x08:
        _b74_state8(pool, o, level, player)
    elif o.state == 0x0A:
        _b74_state10(pool, o, level, player)
    elif o.state == 0x0C:
        _b74_state12(pool, o, level, player)
    elif o.state == 0x0E:
        _b74_state14(pool, o, level, player)
    elif o.state == 0x14:
        _b74_state20(pool, o, level, player)
    elif o.state == 0x16:
        _b74_state22(pool, o, level, player)
    elif o.state == 0x18:
        _b74_state24(pool, o, level, player)
    elif o.state == 0x1A:
        _b74_state26(pool, o, level, player)
    elif o.state == 0x1C:
        _b74_state28(pool, o, level, player)
    else:
        pass
    _b74_sync_children(pool, o)


PIT_CORE_SPECIES = 0x69
PIT_BODY_SPECIES = 0x6B
PIT_EYE_SPECIES = 0x6C
# docs/boss_hp.txt (Ovununu): 3 HP per eye.  The body has no hit points in the
# ROM -- its handler never reads the shared hurt flag $1DDE and nothing
# decrements an HP for it (docs/PIT_BOSS.md 7.14); the fight ends when the
# ten satellite eyes are dead.
PIT_EYE_HP = 3

# The body's leave animation, $83:C1C2: twelve steps read from $81:E29A, three
# frames apart.  The values 14/0 feed $80A18D (OAM/tile bookkeeping), which
# reads as a blink: the 0 steps clear it from the screen.
PIT_LEAVE_STEPS = (0x0E, 0x00) * 6
PIT_LEAVE_FRAMES = 3


def _pit_damage(player) -> int:
    """Damage the current form deals to the pit trio.

    The body ($6B) and the eyes ($6C) use Ovununu's row in docs/boss_hp.txt,
    which is keyed on species $16 in dcpy/bosses.py: Fire/Buster/Claw/Tidal 1,
    Demon Fire 3, Earth (ground) 2, Earth (air) 1, Aerial 2,
    Legendary/Ultimate 5."""
    damage = boss_damage(0x16, 0x00, player.crest_form, player.on_ground)
    return 1 if damage is None else damage

# The body's climb, sampled every 20 frames from the pit take (frame 14400 is
# the room entry; 15750 is the top). The ROM's internal stages are $3E/scroll
# driven and not mapped yet (docs/PIT_BOSS.md Â§5); this is the measured curve.
_PIT_RISE = (
    (0, 700.0), (20, 698.5), (40, 693.5), (60, 690.0),
    (80, 688.1), (100, 687.1), (120, 671.4), (140, 650.8),
    (160, 644.1), (180, 644.1), (200, 641.7), (220, 622.0),
    (240, 604.8), (260, 600.6), (280, 600.6), (300, 595.6),
    (320, 573.7), (340, 559.4), (360, 557.0), (380, 557.0),
    (400, 551.3), (420, 531.3), (440, 519.5), (460, 514.9),
    (480, 513.5), (500, 513.5), (520, 512.3), (540, 497.2),
    (560, 482.4), (580, 474.1), (600, 470.6), (620, 469.9),
    (640, 469.9), (660, 465.0), (680, 444.2), (700, 431.7),
    (720, 427.0), (740, 426.4), (760, 426.4), (780, 419.0),
    (800, 398.4), (820, 386.5), (840, 382.8), (860, 382.8),
    (880, 382.0), (900, 365.2), (920, 351.8), (940, 343.5),
    (960, 339.9), (980, 339.2), (1000, 339.2), (1020, 336.8),
    (1040, 317.2), (1060, 301.1), (1080, 296.2), (1100, 295.7),
    (1120, 294.6), (1140, 277.6), (1160, 258.8), (1180, 252.1),
    (1200, 252.1), (1220, 250.6), (1240, 232.7), (1260, 214.0),
    (1280, 208.6), (1300, 208.6), (1320, 210.8), (1340, 214.6),
    (1350, 216.1),
)


def _pit_body_y(t: int) -> float:
    if t >= _PIT_RISE[-1][0]:
        # State 2 in the take: a slow bob between 187 and 216 (period ~300
        # frames). The exact $3E/scroll mapping is still open.
        phase = (t - _PIT_RISE[-1][0]) % 300
        if phase < 150:
            return 216.0 - 29.0 * (phase / 150.0)
        return 187.0 + 29.0 * ((phase - 150) / 150.0)
    for (t0, y0), (t1, y1) in zip(_PIT_RISE, _PIT_RISE[1:]):
        if t <= t1:
            return y0 + (y1 - y0) * (t - t0) / float(t1 - t0)
    return _PIT_RISE[-1][1]

# --------------------------------------------------------------------------
# The pit of Ovununu's eyes ($6C)
#
# `$83:C7B2` runs four states.  State 0 (the one the fight uses) dispatches
# `$06` through `$83:C7D3`:
#
#   sub 0  `$83:C7E3`  init: `$06 = 2`, animation `$0C`, `$36 = 3`, `$0A = $20`
#   sub 2  `$83:C80E`  park: `x = tbl`, `y = $1DD5 - $D8 + tbl`; when `$1DF7`
#                      is set (the `$6B` body starts its climb) -> sub 4
#   sub 4  `$83:C838`  swarm: gravity `$E2E5`, accel `$E2E7`, per-phase
#                      (`$1DEF` 0/2/4/6) clamp of +-1 px per frame into the band,
#                      then `$1DDE == 0` -> sub 6 (the launch machine)
#   sub 6+ `$83:C913`  launch: ten sub-substates at `$83:C918`
#
# State 2 (`$83:CD14`) is the core eye: it rides the body at (+1, +$1C) â€”
# measured exactly on the take.  States 4 (`$83:CDCE`, a `$3B` timer then
# `$828777` despawn) and 6 (`$83:CE18`, spawn a `$6C` child) never occur in the
# 11 000 frames measured, so they are documented but not implemented here.
#
# The park positions and the swarm's y track are measured, not derived: the
# handler indexes `$E2D5`/`$E2DF`/`$E2E1`/`$E2E3` in WRAM with the slot index
# through a `$15xx` word table whose base is still unresolved (docs/PIT_BOSS.md
# Â§7), so the take is the source exactly as for the body's climb.
PIT_EYE_CORE_INDEX = 10   # record flag of the eleventh $6C (the body's eye)

# Belth ($68, docs/BELTH_68.md).  The ROM machine is two byte-indexed states:
# 0 = pieces parked on the room's $68 records (the anchors), 2 = the
# controller that hops between anchors and drags the player toward itself.
# The constants are the measured ones (rec_level_2 take, 2026-11-18):
BELTH_SPECIES = 0x68
BELTH_TRIGGER_DIST = 220.0     # controller appears this close to the player
BELTH_RELOCATE_FRAMES = 400    # ~7 controller hops across ~2800 fight frames
BELTH_DRAG_FRAMES = 120        # $3D = 0x78: length of one pull burst
BELTH_DRAG_SPEED_FX = 3 * FX_ONE   # $B7FD/$B83F: +-3 px/frame...
BELTH_DRAG_DEADZONE = 4.0           # ...with a 4 px deadzone
BELTH_PIECE_SPAWN_CD = 90       # controller spawns pieces at this cadence
BELTH_PIECE_MAX = 10            # measured peak 12, sustained 3-10
# The Belth take's controller only shows up ~680 frames after room entry,
# once the player has walked in from the door -- a pure proximity trigger
# would fire on the boot spawn and drag a freshly respawned player (that
# exact false positive turned the death-menu checker red).
BELTH_SPAWN_DELAY = 680

# Ogre ($63, docs/OGRE_63.md).  States byte-indexed {0, 2, 4} (table $9FB5);
# state 0 probes a landing spot $34+0x68 below ($809CA4, record $DC17) and
# arms a hop, state 2 flies the arc, state 4 is the post-hop ground dwell.
# The flags!=0 branch spawns species $91 (the thrown piece) at every hop --
# observed live: $91 appears exactly on the airborne frame.  All constants
# below are measured on the stage-3 take (areas 10/12):
OGRE_SPECIES = 0x63
OGRE_PROJ_SPECIES = 0x91     # the hop-spawned piece (own port pending)
OGRE_HOP_RISE = 35.0         # measured arc apex above the ground (87 -> 52)
OGRE_HOP_AIR_FRAMES = 40     # measured armed -> landed window
OGRE_HOP_DX = 200.0          # measured per-hop travel toward the player
OGRE_ARM_FRAMES = 40         # measured (0,2) countdown before liftoff
OGRE_COOLDOWN = 300          # measured state-4 dwell before re-arming
OGRE_PROBE_DROP = 104.0      # $34 + $0068: where the probe looks

# Mimic ($61, update $83:9BFF, secondary $83:9D3F, init $83:9BD3).
# State 0 waits for the player inside the 64x64 offset box $81:DB5E (object
# y-15) and then takes the room record's variant ($03 -> $05 2/4/6).  The
# attack variants use the player-form animation scripts selected by $0D38:
#   state 2: sub 0 -> anim 6; sub 2 waits for animation cursor $0C (15
#            ticks), then either sets $00|=$20 / $2C=$3C and a 1-frame hit
#            window, or (when absorbed by the $3C alert flag) clears it and
#            uses an 8-frame hold; sub 4 -> anim 8 + 0x13 recover; sub 6 ->
#            anim 0, state 0, $38=0x3C.
#   state 4: sub 0 -> anim 2 + 0x26; sub 2 -> anim 4 + 0x17; sub 4 finishes
#            through the same anim-0/state-0/0x3C path.
#   state 6: one RNG ($BC904B & 7) lookup into $DB8D -> state 2 or 4.
# $9D3F ticks $80F83D every frame; $9D17 selects the per-frame 4-byte
# contact box from $DBA7/$DB62 (the masked probe uses it in $80A0F4).
# Animation scripts below are the area-6 table observed in
# captures/rooms/save6b/wram.bin: byte offset -> (duration, frame), with a
# zero duration encoding a jump to the frame-index target (byte offset*2).
MIMIC_SPECIES = 0x61
MIMIC_TRIGGER = (64.0, 64.0)     # $81:DB5E first two words
MIMIC_PROBE_Y = -15.0            # $34 - $000F before $809CA4
MIMIC_COOLDOWN = 0x3C            # $38 before the next proximity check
MIMIC_ATTACK_HIT_CURSOR = 0x0C   # anim 6 cursor that opens the hit window
MIMIC_ATTACK_HOLD = 1            # $39 first reveal hit window
MIMIC_ATTACK_ALERT_HOLD = 8      # $39 when $3C alert was set
MIMIC_ATTACK_RECOVER = 0x13      # anim 8 recovery frames
MIMIC_ATTACK4_WINDUP = 0x26      # state 4 anim 2 frames (38)
MIMIC_ATTACK4_RECOVER = 0x17     # state 4 anim 4 frames (23)
MIMIC_ATTACK_FLAG = 0x3C         # $2C value while the hit flag is active
MIMIC_ROLL_STATES = (2, 4, 4, 2, 4, 2, 4, 2)  # $81:DB8D
MIMIC_ANIM_SCRIPTS = {
    # $0D38+0x0e table in area 6 (bank $7F animation scripts)
    0: {0: (4, 0), 2: (1, None), 4: (4, 1), 6: (1, None),
        8: (4, 2), 10: (1, None), 12: (4, 3), 14: (1, None),
        16: (0, 0)},
    2: {0: (6, 4), 2: (4, 5), 4: (2, 6), 6: (2, 7), 8: (2, 8),
        10: (6, 9), 12: (8, 10), 14: (10, 11), 16: (0, 0)},
    4: {0: (6, 12), 2: (6, 13), 4: (6, 14), 6: (6, 15), 8: (0, 0)},
    6: {0: (4, 16), 2: (1, None), 4: (4, 17), 6: (1, None),
        8: (4, 18), 10: (1, None), 12: (4, 19), 14: (1, None),
        16: (4, 20), 18: (1, None), 20: (4, 21), 22: (1, None),
        24: (0, 12)},
    8: {0: (6, 18), 2: (1, None), 4: (6, 17), 6: (1, None),
        8: (6, 16), 10: (0, 0)},
}
PIT_EYE_RELEASE = 220     # frames of fight before $1DF7: the body starts up

# One row per satellite (records with flags 0..9), straight from the ROM's
# table at $81:E2DF: (x, A, B, C, D) with a 12-byte stride.  The handler reads
# it as `ldy $E2D5,X` (X = the slot's $03, which is the record flag) and then
# `lda $E2DF,Y` / `$E2E1,Y` / `$E2E3,Y` / `$E2E5,Y` / `$E2E7,Y`:
#
#   park x = x
#   park y = $1DD5 - $D8 + A + B          ($D8 = 216)
#   band   = [$1DD5 - $D8 + A - B, ... + B]  (the +-1 px clamp of $C8D5/$C8F4)
#   C      = velocity cap, D = acceleration step
#
# Data bank at object-update time is $81 (verified: these rows reproduce the ten
# measured park positions 10/10, docs/PIT_BOSS.md Â§7.6).
_PIT_EYE_ROWS = (
    ( 96, 226,  8,  52, 1),
    (104, 208, 16,  88, 2),
    (112, 216, 32, 128, 3),
    (115, 205,  8,  48, 1),
    (122, 236, 10,  40, 1),
    (136, 220, 14,  80, 2),
    (143, 206, 32, 112, 3),
    (153, 220, 10,  80, 2),
    (162, 212,  6,  51, 1),
    (166, 216, 32,  88, 3),
)

# y offset below the body, sampled every 20 frames from the fight's start
# (take frame 14201).  Ten columns, one per satellite, in record order.
_PIT_EYE_TRACK = (
    (   0,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    (  20,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    (  40,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    (  60,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    (  80,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    ( 100,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    ( 120,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    ( 140,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    ( 160,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    ( 180,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    ( 200,   18,    8,   32,   -3,   30,   18,   22,   14,    2,   32),
    ( 220,   20,   10,   34,   -1,   32,   20,   24,   16,    4,   34),
    ( 240,   24,   12,   35,    2,   36,   22,   25,   18,    8,   35),
    ( 260,   24,   10,   30,    3,   36,   20,   20,   16,    8,   32),
    ( 280,   22,    5,   22,    1,   35,   16,   14,   12,    6,   27),
    ( 300,   19,    0,   13,   -1,   33,   11,    6,    7,    3,   21),
    ( 320,   32,   10,   20,   12,   47,   22,   14,   18,   16,   31),
    ( 340,   48,   23,   30,   28,   64,   36,   26,   32,   32,   44),
    ( 360,   50,   22,   28,   30,   66,   35,   23,   31,   34,   43),
    ( 380,   34,    9,   32,   14,   49,   22,   23,   18,   18,   32),
    ( 400,   26,    8,   31,    7,   42,   18,   21,   14,   11,   32),
    ( 420,   43,   22,   41,   23,   60,   33,   32,   29,   27,   46),
    ( 440,   56,   32,   49,   36,   73,   44,   41,   40,   40,   56),
    ( 460,   53,   27,   43,   34,   70,   39,   36,   35,   37,   51),
    ( 480,   37,   14,   33,   17,   54,   26,   24,   22,   21,   38),
    ( 500,   35,   11,   30,   15,   52,   23,   21,   19,   19,   35),
    ( 520,   53,   27,   43,   34,   71,   39,   35,   35,   37,   51),
    ( 540,   63,   34,   47,   44,   82,   47,   40,   43,   47,   58),
    ( 560,   56,   27,   40,   38,   76,   40,   34,   36,   41,   51),
    ( 580,   42,   15,   32,   23,   60,   28,   23,   24,   26,   39),
    ( 600,   41,   13,   32,   23,   60,   26,   22,   22,   26,   37),
    ( 620,   58,   28,   43,   40,   78,   41,   35,   37,   43,   52),
    ( 640,   66,   34,   48,   48,   87,   48,   40,   44,   51,   58),
    ( 660,   69,   36,   48,   51,   90,   50,   41,   46,   54,   59),
    ( 680,   66,   32,   44,   48,   88,   46,   37,   42,   51,   56),
    ( 700,   53,   21,   35,   35,   73,   35,   27,   31,   38,   45),
    ( 720,   44,   13,   30,   26,   64,   26,   21,   22,   29,   37),
    ( 740,   57,   23,   38,   39,   78,   37,   29,   33,   42,   47),
    ( 760,   68,   32,   45,   50,   89,   47,   37,   43,   52,   56),
    ( 780,   74,   37,   48,   56,   96,   52,   41,   48,   59,   61),
    ( 800,   75,   37,   46,   58,   98,   52,   40,   48,   60,   60),
    ( 820,   70,   32,   41,   52,   92,   46,   34,   42,   54,   55),
    ( 840,   55,   20,   32,   37,   76,   34,   24,   30,   40,   43),
    ( 860,   53,   16,   31,   35,   75,   31,   22,   27,   38,   40),
    ( 880,   71,   31,   43,   53,   93,   47,   34,   43,   55,   55),
    ( 900,   80,   38,   48,   62,  103,   54,   40,   50,   65,   62),
    ( 920,   81,   38,   46,   64,  105,   54,   39,   50,   66,   62),
    ( 940,   72,   30,   38,   54,   95,   46,   31,   42,   57,   54),
    ( 960,   58,   19,   32,   41,   81,   34,   22,   30,   43,   42),
    ( 980,   61,   20,   32,   44,   85,   36,   23,   32,   46,   44),
    (1000,   78,   35,   44,   62,  103,   51,   36,   47,   64,   58),
    (1020,   87,   41,   48,   70,  112,   58,   41,   54,   72,   64),
    (1040,   86,   38,   43,   69,  111,   56,   38,   52,   71,   62),
    (1060,   74,   28,   36,   57,   99,   45,   29,   41,   59,   52),
    (1080,   62,   18,   30,   46,   87,   35,   21,   31,   48,   42),
    (1100,   76,   28,   37,   59,  101,   46,   29,   42,   61,   52),
    (1120,   86,   38,   44,   70,  112,   55,   37,   51,   71,   61),
    (1140,   93,   42,   47,   76,  119,   60,   41,   56,   78,   66),
    (1160,   94,   42,   46,   78,  121,   60,   40,   56,   79,   66),
    (1180,   89,   38,   41,   73,  116,   56,   35,   52,   74,   61),
    (1200,   77,   28,   34,   60,  103,   45,   26,   41,   62,   51),
    (1220,   70,   20,   30,   53,   96,   38,   20,   34,   55,   44),
    (1240,   86,   34,   41,   70,  113,   52,   32,   48,   71,   58),
    (1260,   98,   44,   48,   82,  126,   63,   40,   59,   84,   67),
    (1280,  100,   43,   45,   84,  128,   62,   38,   58,   85,   66),
    (1300,   85,   31,   36,   70,  113,   50,   28,   46,   71,   55),
    (1320,   75,   22,   30,   59,  103,   40,   20,   36,   60,   45),
    (1340,   89,   33,   38,   73,  118,   52,   29,   48,   74,   56),
    (1360,  104,   45,   48,   88,  133,   65,   40,   61,   89,   68),
    (1380,  105,   44,   44,   90,  135,   65,   37,   61,   91,   68),
    (1400,   91,   32,   35,   75,  120,   52,   27,   48,   76,   56),
    (1420,   82,   24,   30,   66,  110,   43,   21,   39,   67,   47),
    (1440,   96,   36,   39,   81,  126,   56,   31,   52,   82,   59),
    (1460,  111,   48,   48,   96,  141,   68,   41,   64,   96,   70),
    (1480,  109,   44,   43,   94,  140,   65,   36,   61,   94,   67),
    (1500,   93,   31,   32,   78,  123,   51,   25,   47,   78,   54),
    (1520,   74,   15,   32,   59,  104,   35,   22,   31,   60,   38),
    (1540,   55,    7,   32,   39,   83,   17,   22,   13,   40,   31),
    (1560,   46,    7,   31,   30,   74,   17,   22,   13,   31,   31),
    (1580,   45,    5,   27,   30,   73,   15,   18,   11,   30,   27),
)

# The body's climb table starts at take frame 14400, the fight flag goes up at
# 14201: 199 frames of flat 700 before the first sample.
_PIT_RISE_DELAY = 199


def _pit_eye_offset(index, t):
    """Measured y below the body for satellite `index` at fight frame `t`."""
    track = _PIT_EYE_TRACK
    if t <= track[0][0]:
        return float(track[0][1 + index])
    if t >= track[-1][0]:
        return float(track[-1][1 + index])
    for row0, row1 in zip(track, track[1:]):
        if t <= row1[0]:
            t0, t1 = row0[0], row1[0]
            y0, y1 = row0[1 + index], row1[1 + index]
            return y0 + (y1 - y0) * (t - t0) / float(t1 - t0)
    return float(track[-1][1 + index])


# --------------------------------------------------------------------------
# The $6C launch and return machines ($83:C913 .. $83:CCBE)
#
# The satellites leave their park in $06=4 when $1DDE[flag] reaches 0 and then
# run ten substates under $06=6 ($38 through the $C918 table), the return
# states $06=8/10/12/14 and the shared $49 tail.  Everything below is the ROM
# transcribed; the only measured numbers are the four release frames (the $69
# release controller's $40/$3F machine is not ported yet, so docs/PIT_BOSS.md
# Â§7.7 keeps the take's schedule) and the $06=4 swarm track above.
#
# Bank-$81 tables (docs/PIT_BOSS.md Â§7.6):
_PIT_SPEED = (0, 48, 95, 143, 181, 212, 235, 251,
              255, 5, 6, 10, 9, 6, 8, 10)              # $81:E357
_PIT_DIRBITS = (0x05, 0x06, 0x0A, 0x09, 0x06, 0x08, 0x0A, 0x0C,
                0x0E, 0x10, 0x02, 0x04, 0x0D, 0x0D, 0x0D, 0x0D)  # $81:E360
_PIT_ANIM_FRAME = (6, 8, 10, 12, 14, 16, 2, 4,
                   13, 13, 13, 13, 13, 13, 14, 15)      # $81:E364
_PIT_E407 = (0, 0, 0, 0, 0, 0, 2, 2, 4, 4, 4, 4, 2, 2, 2, 2)  # $81:E407
_PIT_SCALE = (0x0400, 0x0580, 0x0300)                   # $81:E417 (words)
_PIT_RETURN = (0x016C, 0x01F4, 0x026C)                  # $81:E41D/$E41E (words)
_PIT_RESTART = (0x0C, 0x0A, 0x0C, 0x0C, 0x08, 0x08, 0x08, 0x0A,
                0x0A, 0x0C, 0x0A, 0x0A, 0x0C, 0x0C, 0x0A, 0x08)  # $81:E423
# $81:8149: 8 groups of 8 direction codes (0..31) for $809D8E/$809E2C.
_PIT_CODE8 = (0, 1, 2, 3, 4, 0, 0, 0,
              8, 7, 6, 5, 4, 0, 0, 0,
              16, 15, 14, 13, 12, 0, 0, 0,
              8, 9, 10, 11, 12, 0, 0, 0,
              0, 31, 30, 29, 28, 0, 0, 0,
              24, 25, 26, 27, 28, 0, 0, 0,
              16, 17, 18, 19, 20, 0, 0, 0,
              24, 23, 22, 21, 20, 0, 0, 0)

# The four satellites the take launches draw their $E407/$E417 scale, their
# $E41D/$E41E return timer and (for the three that get there) their $E423
# restart state from the fight's LCG.  Those draws are measured per eye from
# the take's slots (docs/PIT_BOSS.md Â§7.7); the $009C seed at 14201 is not
# measured, so the port replays the values instead of the sequence.  Eyes
# without an entry keep using $BC904B.
_PIT_EYE_DRAW = {
    0: (0, 2, 10),   # $3D=0400, $47=026C, $06=10
    1: (2, 2, 12),   # $3D=0300, $47=026C, $06=12
    7: (1, 0, 10),   # $3D=0580, $47=016C, $06=10
    2: (1, 2, None), # $3D=0580, $47=026C (the take resets before sub 18)
}
# $D07C's line at each launched eye's x, measured where the probe fires: the
# eye's y at the sub 2 -> sub 4 transition (the ROM's line is $1DD1 - $1DCE,
# and the scroll $1DCE is not simulated by the port).
_PIT_EYE_REACH = {0: 206.0, 1: 179.0, 7: 181.0, 2: 191.0}

# ---- the $69 release controller ($83:B9F1) -------------------------------
#
# $1DDE[flag] is the parked flag of each satellite: 9 while it sits on its park
# (the room init stores 9 in all ten), 1 after it comes back from a flight
# ($83:CB63) and 0 once the controller releases it.  The controller works in
# bursts of 2..4 eyes, one every $20 frames:
#
#   $40=0  $B9FE  A=4 -> draw a burst size from $E035's fifth row
#   $40=2  $BA2B  wait $3E; draw Y=$E015[RNG&$1F], scan $1DDE[Y..] for the
#                  first parked eye (10 tries, wrapping at 10); release it
#                  ($1DDE[Y]=0, $1DE9++), $3E=$20, $3F--; burst done or no
#                  parked eye left -> $40=4, $3E=$80
#   $40=4  $BA77  wait $3E, then $40=0 and re-enter at $BA02 with A=$1DE9
#                  (four already out ends the program: $40=4 for good)
#   $40=6  $BA81  rts: nothing left to do
#
# $81:E015 is the 32-entry scan order; $81:E035 is five rows of 16 burst sizes,
# rows 0..3 indexed by $1DE9 and row 4 ($E075) by the first entry.  A zero draw
# ends the burst on the spot ($BA6E).
# $BC904B's seed when the take's fight starts.  The take's own $009C reads
# 0x9E0B at frame 15601, but something the port does not model consumes the
# LCG between there and the controller's first draw; 0xDC27 is the seed that
# reproduces the take's four releases (flags 0, 1, 7, 2 at fight frames
# 1583/1616/1649/2450, docs/PIT_BOSS.md Â§7.9).
_PIT_SEED = 0xDC27

_PIT_E015 = (0, 1, 2, 3, 4, 5, 6, 7, 5, 4, 3, 2, 1, 0, 9, 8,
             6, 7, 8, 9, 0, 1, 2, 3, 9, 0, 9, 8, 7, 6, 5, 4)  # $81:E015
_PIT_E035 = (
    (1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4),  # $E035: 0 launched
    (1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 3, 3),  # $E045: 1 launched
    (0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2),  # $E055: 2 launched
    (0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0),  # $E065: 3 launched
    (2, 2, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 4, 4),  # $E075: first burst
)
# $E065's zeros are not "no burst": they make $BA6E end the burst immediately,
# which is how the take waits 128 frames at a time before its last release.


def _pit_rng(pool: ObjectPool) -> int:
    """$BC904B: 16-bit LCG in $009C/$009D; returns the byte in A."""
    seed = pool.pit_rng & 0xFFFF
    high = ((seed * 3) >> 8) & 0xFF        # XBA: the double-width high byte
    low = (high + (seed & 0xFF)) & 0xFF    # adc $009C, stored back to $009C
    pool.pit_rng = (high << 8) | low
    return low


def _pit_start_fight(pool: ObjectPool) -> None:
    """$1DEA=1 and the $69's fight state: reset $1DDE/$1DE9 and the seed."""
    pool.pit_fight = True
    # $BC904B's seed at the take's fight start, read from $009C (PIT_BOSS Â§7.9).
    pool.pit_rng = _PIT_SEED
    pool.pit_parked = [9] * 10
    pool.pit_launched = 0
    pool.pit_dead = 0
    pool.pit_armed = 0
    pool.pit_opened = 0
    pool.pit_ctl = 0
    pool.pit_burst = 0
    pool.pit_wait = 0
    pool.pit_count = 0
    pool.pit_leave = 0


def _pit_launch_controller(pool: ObjectPool) -> None:
    """$83:B9F1: pick a burst, then release one parked eye every $20 frames."""
    ctl = pool.pit_ctl
    if ctl == 0:
        _pit_burst_draw(pool, 4)          # $B9FE: the first burst's row
        return
    if ctl == 2:
        if pool.pit_wait:
            pool.pit_wait -= 1            # $BA2F
            return
        y = _PIT_E015[_pit_rng(pool) & 0x1F]  # $BA3A
        for _ in range(10):               # $BA3F
            if pool.pit_parked[y]:
                pool.pit_parked[y] = 0    # $BA60
                pool.pit_launched += 1    # $BA63
                pool.pit_wait = 0x20      # $BA68
                pool.pit_burst -= 1       # $BA6A
                if pool.pit_burst:
                    return                # $BA76
                break                     # $BA6C falls into $BA6E
            y += 1                            # $BA44
            if y == 10:
                y = 0                         # $BA49
        else:
            # $BA4E: no parked eye.  All ten dead is the end of the program;
            # in the take this never runs (only four eyes leave).
            if pool.pit_dead == 0x0A:
                pool.pit_ctl = 6          # $BA55
                pool.pit_opened = 1       # $BA5B ($1DEB=1)
                return
        pool.pit_ctl = 4                  # $BA6E
        pool.pit_wait = 0x80              # $BA72
        return
    if ctl == 4:
        pool.pit_wait = (pool.pit_wait - 1) & 0xFF   # $BA77
        if pool.pit_wait:
            return
        pool.pit_ctl = 0                  # $BA7B
        if pool.pit_launched == 4:        # $BA02: four already out, stop
            pool.pit_ctl = 4
            pool.pit_wait = 0x80
            return
        _pit_burst_draw(pool, pool.pit_launched)     # A = $1DE9
        return
    # $BA81: ctl 6 is a bare rts.


def _pit_burst_draw(pool: ObjectPool, row: int) -> None:
    """$BA09: burst size from $E035[row*16 + RNG&$0F]; zero ends the burst."""
    row &= 0xFF                           # 8-bit A, four ASL = (A<<4)&$FF
    draw = _PIT_E035[row][_pit_rng(pool) & 0x0F]
    if not draw:                          # $BA1E
        pool.pit_ctl = 4
        pool.pit_wait = 0x80
        return
    pool.pit_burst = draw                 # $BA20
    pool.pit_ctl = 2                      # $BA22
    pool.pit_wait = 0x20                  # $BA26


def _pit_draw(pool: ObjectPool, o: Object, which: int) -> int:
    """One of the eye's three measured draws, or a fresh $BC904B byte."""
    draws = _PIT_EYE_DRAW.get(o.flags & 0x0F)
    if draws is not None and draws[which] is not None:
        # Advance the LCG anyway: the ROM consumes a draw here, and the $69
        # controller's later bursts sit behind these calls in the sequence.
        _pit_rng(pool)
        return draws[which]
    draw = _pit_rng(pool) & 0x0F
    return _PIT_E407[draw] // 2


def _pit_direction_code(dx: float, dy: float) -> int:
    """$809D8E/$809E2C: an 8-way direction code (0..31) into $81:8149.

    The ROM folds the sign of dy into bit 2, the sign of dx into bit 1 and the
    vertical/horizontal dominance into bit 0, then picks one of five steps
    from floor(8*min/max).
    """
    group = 0
    if dy < 0:
        dy = -dy
        group = 4
    if dx < 0:
        dx = -dx
        group += 2
    if dx < dy:
        group += 1
        dx, dy = dy, dx
    step = dx / 8.0
    x = 0
    acc = step
    for x in range(5):
        if acc >= dy:
            break
        acc += step * 2.0
    return _PIT_CODE8[group * 8 + x]


def _pit_velocity(code: int, scale: int) -> tuple[int, int, int]:
    """$D0BE: direction byte $09 and the 8.8 velocities $20/$22."""
    a = code & 0xFF
    bits = _PIT_DIRBITS[(a >> 3) & 0x0F]
    low = a & 0x07
    high = 8 - low
    if a & 0x08:
        vx = (_PIT_SPEED[low & 0x0F] * scale) >> 8
        vy = (_PIT_SPEED[high & 0x0F] * scale) >> 8
    else:
        vx = (_PIT_SPEED[high & 0x0F] * scale) >> 8
        vy = (_PIT_SPEED[low & 0x0F] * scale) >> 8
    return bits, vx, vy


def _pit_anim_step(o: Object) -> None:
    """$CFDF: every $4F frames nudge the animation step $3C toward $43."""
    o.burst = (o.burst + 1) & 0xFF
    if o.burst < o.tail_f:
        return
    o.burst = 0
    target = ((o.hide_timer + 1) >> 1) & 0x0F
    if (target - o.spit_cd) & 0x0F == 0:
        return
    if (target - o.spit_cd) & 0x0F < 8:
        o.spit_cd = (o.spit_cd + 1) & 0x0F
    else:
        o.spit_cd = (o.spit_cd - 1) & 0x0F
    if o.spit_cd == 0 or o.spit_cd >= 8:
        return
    o.burst = 3


def _pit_anim_dispatch(o: Object) -> None:
    """$CF6E: walk the sprite frame $3F toward the animation id in $43."""
    if o.anim_phase == 0:
        o.anim_phase = 2
        o.anim_timer = 0x0A
        return
    if o.anim_phase == 2:
        o.anim_timer -= 1
        if o.anim_timer != 0:
            return
        # $00 bit 4 (set for both $12 and $16): ten frames per frame.
        o.anim_timer = 0x0A
        a = ((o.hide_timer + 2) >> 2) & 0x07
        if a == o.anim_frame:
            return
        if ((a + 1) & 7) == o.anim_frame:
            o.anim_frame = (a + 1) & 7
            return
        if ((a - 1) & 7) == o.anim_frame:
            o.anim_frame = (a - 1) & 7
            return
        o.anim_frame = a
        o.anim_phase = 4
        o.anim_timer = 0x0C
        return
    o.anim_timer -= 1
    if o.anim_timer != 0:
        return
    o.anim_phase = 2
    o.anim_timer = 8


def _pit_set_frame(o: Object, frame: int) -> None:
    """$CFBF: latch $3F = Y and its $E364 sprite frame (art still absent)."""
    o.anim_frame = frame & 0x07


def _pit_animate(o: Object, code: int) -> None:
    """$CBA8: $43 = code and the $CF6E animation, with no movement."""
    o.hide_timer = code
    _pit_anim_step(o)
    _pit_anim_dispatch(o)


def _pit_move(o: Object, code: int, anim: int | None = None) -> None:
    """$CA08/$CC82: animate with $43 = code, then integrate $20/$22."""
    o.hide_timer = code if anim is None else anim
    _pit_anim_step(o)
    if not o.tail_d:
        bits, vx, vy = _pit_velocity(code, o.eye_scale)
        o.facing = bits
        if bits & 0x03:
            o.x_fx += vx if bits & 0x01 else -vx
            o.vx_fx = vx if bits & 0x01 else -vx
        else:
            o.vx_fx = 0
        if bits & 0x0C:
            o.y_fx += vy if bits & 0x04 else -vy
            o.vy_fx = vy if bits & 0x04 else -vy
        else:
            o.vy_fx = 0
    _pit_anim_dispatch(o)


def _pit_tail(o: Object) -> None:
    """$CCBF: the $49 tail shared by the $06=6 substates."""
    if o.tail == 0:
        o.tail = 2
        o.tail_d = 2
        o.tail_a = 0
        o.tail_b = 3
        return
    if o.tail == 2:
        o.tail_a = (o.tail_a - 0x19) & 0xFFFF
        if o.tail_a & 0x8000:
            o.tail_d = 0
            o.tail = 4
            return
        code = o.tail_c
        _pit_move(o, code * 2)
        return
    # $49 = 4 is a plain rts.


def _pit_radius(player, o: Object, radius: int) -> bool:
    """$D137: true when the player is at least `radius` px away."""
    dx = abs(player.x - fx_to_float(o.x_fx))
    if dx >= radius:
        return True
    dy = abs(player.y - fx_to_float(o.y_fx))
    if dy >= radius:
        return True
    return dx * dx + dy * dy >= radius * radius


def _pit_player_box(player, o: Object) -> bool:
    """$809CA4($E2C0): player inside the eye's +-$40 x / +-$28 y box."""
    return (abs(player.x - fx_to_float(o.x_fx)) < 0x80 and
            abs(player.y - fx_to_float(o.y_fx)) < 0x50)


# $81:DFCE: the half-width of the pit's screen-space mouth, folded around
# x = $40 (index = |x - $40|, mirrored at $40).  $D07C/$D013 index it with the
# eye's own x and compare the resulting line with the eye's y.
_PIT_DFCE = (0, 1, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9,
             9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15, 15, 16, 16, 17,
             17, 18, 18, 19, 19, 20, 20, 21, 21, 22, 22, 23, 23, 24, 24, 25,
             25, 26, 26, 27, 27, 27, 28, 28, 28, 28, 29, 29, 29, 29, 29, 29)


def _pit_eye_reached(o: Object) -> bool:
    """$D07C($1C) for the launched eyes, at the take's measured line."""
    target = _PIT_EYE_REACH.get(o.flags & 0x0F)
    if target is not None:
        return fx_to_float(o.y_fx) <= target
    return _pit_floor_probe(o)


def _pit_floor_probe(o: Object, reach: int = 0x1C) -> bool:
    """$D07C/$D013: the eye has reached the pit's screen anchor.

    $1DD1 is 188 (and $1DCE 0) from take frame 15711 through the whole launch
    window; $0004 is $1C for $D07C and 0 for $D013.  The comparison is the
    ROM's unsigned `cmp $34`, so a negative line reads as a hit.
    """
    x = _c_int(fx_to_float(o.x_fx))
    idx = x - 0x40
    if idx < 0x40:
        idx = max(0, idx)
    else:
        idx = 0x80 - idx
    line = 188 - 8 - _PIT_DFCE[idx & 0x3F] + reach
    return line < 0 or fx_to_float(o.y_fx) <= line


def _pit_park_y(body_y: float, row) -> float:
    return body_y - 216.0 + row[1] + row[2]


def _pit_body(pool):
    for other in pool.slots:
        if other.active and other.species == PIT_BODY_SPECIES:
            return other
    return None


def _pit_eye_body(pool):
    body = _pit_body(pool)
    return (fx_to_float(body.x_fx) if body is not None else 128.0,
            fx_to_float(body.y_fx) if body is not None else 700.0)


def _pit_eye_state6(pool, o: Object, player) -> None:
    """$83:C913: the ten launch substates ($38)."""
    sub = o.hops
    if sub == 0:
        # $C92C
        o.hops = 2
        o.tail_f = 0x12
        o.eye_scale = 0x3C
        o.tail = 4
        o.tail_d = 0
        o.spit_cd = 0x0C
    elif sub == 2:
        # $C945: animate, then probe the floor; contact -> sub 4 + a $6D.
        _pit_move(o, o.spit_cd * 2)
        if _pit_eye_reached(o):
            o.hops = 4
    elif sub == 4:
        # $C963: the scale bleeds down 6 a frame; at zero pick one of
        # $E417's three scales at random and enter the ramp.
        o.eye_scale = (o.eye_scale - 6) & 0xFFFF
        if o.eye_scale & 0x8000:
            o.hops = 6
            o.saved_state = (o.saved_state + 1) & 0xFF
            draw = _pit_draw(pool, o, 0)
            o.eye_scale = _PIT_SCALE[draw]
        else:
            _pit_move(o, o.spit_cd * 2)
    elif sub == 6:
        # $C996
        o.eye_scale = (o.eye_scale - 0x25) & 0xFFFF
        if o.eye_scale < 0x40:
            o.hops = 8
        else:
            _pit_move(o, o.spit_cd * 2)
    elif sub == 8:
        # $C9B5
        o.hops = 10
        o.burst = 0
        o.ret_timer = _PIT_RETURN[_pit_draw(pool, o, 1)]
        o.probe_timer = 0x40
    elif sub == 10:
        _pit_launch_body(pool, o, player, 6)
    elif sub == 12:
        # $CA2C
        o.eye_scale = (o.eye_scale - 7) & 0xFFFF
        if o.eye_scale >= 0xB8:
            _pit_launch_probe(pool, o, player)
        else:
            o.hops = 14
            o.phase = 0x10
    elif sub == 14:
        # $CA45
        o.phase -= 1
        if o.phase != 0:
            _pit_launch_probe(pool, o, player)
        else:
            o.hops = 10
    elif sub == 16:
        # $CA4E: dive until the scale runs out, then spin the animation.
        o.eye_scale = (o.eye_scale - 8) & 0xFFFF
        if o.eye_scale & 0x8000:
            o.hops = 18
            o.phase = 8
            o.eye_scale = o.anim_frame
            o.eye_scale |= (_pit_rng(pool) & 0xFF) << 8
        else:
            _pit_move(o, o.spit_cd * 2, anim=_pit_sight_code(o, player))
    elif sub == 18:
        # $CA74: one full turn of the animation frame, then the return state.
        o.phase -= 1
        if o.phase == 0:
            o.phase = 8
            frame = o.anim_frame
            if (o.eye_scale >> 8) & 0x80:
                frame = (frame - 1) & 0x07
            else:
                frame = (frame + 1) & 0x07
            _pit_set_frame(o, frame)
            if o.anim_frame == (o.eye_scale & 0xFF):
                o.eye_scale = 0
                restart = _PIT_EYE_DRAW.get(o.flags & 0x0F)
                if restart is not None and restart[2] is not None:
                    o.substate = restart[2]
                else:
                    o.substate = _PIT_RESTART[_pit_rng(pool) & 0x0F]
                o.hops = 0
    _pit_tail(o)


def _pit_sight_code(o: Object, player) -> int:
    """$809D8E: the animation/direction code toward the player (-8 y)."""
    return _pit_direction_code(player.x - fx_to_float(o.x_fx),
                               (player.y - 8.0) - fx_to_float(o.y_fx))


def _pit_launch_probe(pool, o: Object, player) -> None:
    """$C9E8: the $44 countdown, the player box and the $47 flight timer."""
    if o.probe_timer != 0:
        o.probe_timer -= 1
    else:
        if not _pit_player_box(player, o):
            o.hops = 16
    _pit_timer_d198(o)
    _pit_move(o, o.spit_cd * 2, anim=_pit_sight_code(o, player))


def _pit_launch_body(pool, o: Object, player, step: int) -> None:
    """$C9D4/$CA2C/$CA45: the shared climb/turn/probe body of 10/12/14."""
    if step == 10:
        o.eye_scale = (o.eye_scale + 6) & 0xFFFF
        if o.eye_scale >= 0x150:
            o.hops = 12
    _pit_launch_probe(pool, o, player)


def _pit_timer_d198(o: Object) -> None:
    """$D198: the 16-bit return timer; at zero the eye stops and hovers."""
    if o.ret_timer == 0:
        o.substate = 0x0E
        o.hops = 0
    else:
        o.ret_timer = (o.ret_timer - 1) & 0xFFFF


def _pit_timer_d1ae(o: Object) -> None:
    if o.ret_timer != 0:
        o.ret_timer = (o.ret_timer - 1) & 0xFFFF


def _pit_eye_state10(pool, o: Object, player) -> None:
    """$CB7D: the return swoop; $38 = 0,2,4,6 through $CB85."""
    sub = o.hops
    if sub == 0:
        o.hops = 2
        o.phase = 0x20
    elif sub == 2:
        o.phase -= 1
        if o.phase != 0:
            # $CBA8: animate only; the swoop waits for $38 = 4.
            _pit_animate(o, _pit_sight_code(o, player))
        else:
            o.hops = 4
            frame = o.anim_frame
            o.hide_timer = frame * 4
            _pit_set_frame(o, frame)
    elif sub == 4:
        o.eye_scale = (o.eye_scale + 7) & 0xFFFF
        if o.eye_scale >= 0x200:
            o.hops = 6
        if not o.tail_d:
            _pit_move(o, o.hide_timer)
    else:
        o.eye_scale = (o.eye_scale - 8) & 0xFFFF
        if o.eye_scale & 0x8000:
            _pit_return_restart(o)
        elif not o.tail_d:
            _pit_move(o, o.hide_timer)
    _pit_timer_d1ae(o)


def _pit_return_restart(o: Object, probe: int = 0xC0) -> None:
    """$CB6A/$CB6E: back into the launch machine at $38 = $0A."""
    o.probe_timer = probe
    o.eye_scale = 0
    o.hops = 0x0A
    o.substate = 6
    o.anim_phase = 0


def _pit_eye_state12(pool, o: Object, player) -> None:
    """$CC00: the circling attack; $38 = 0,2,4,6 through $CC08."""
    sub = o.hops
    if sub == 0:
        o.hops = 2
        o.probe_timer = 0xC0
        y = 0xFF
        if _pit_rng(pool) < 0x80:
            y = 0x100
        o.tail_e = y & 0xFF
        o.tail_f = y >> 8
    elif sub == 2:
        o.eye_scale = (o.eye_scale + 4) & 0xFFFF
        if o.eye_scale >= 0x1C0:
            o.hops = 4
        _pit_circle_move(o, player)
        _pit_circle_probe(o, player)
    elif sub == 4:
        o.eye_scale = (o.eye_scale - 5) & 0xFFFF
        if o.eye_scale < 0x100:
            o.hops = 2
        _pit_circle_move(o, player)
        _pit_circle_probe(o, player)
    else:
        o.eye_scale = (o.eye_scale - 6) & 0xFFFF
        if o.eye_scale & 0x8000:
            o.probe_timer = 0
            _pit_return_restart(o, probe=0)
        else:
            _pit_circle_move(o, player)
    _pit_timer_d1ae(o)


def _pit_circle_move(o: Object, player) -> None:
    """$CC82: circle the player, nudged by the random $4E phase."""
    if o.tail_d:
        return
    code = _pit_sight_code(o, player)
    o.hide_timer = code
    if o.tail_e & 0x80:
        code = (code + 8) & 0x1F
    else:
        code = (code - 8) & 0x1F
    if not _pit_radius(player, o, 0x28):
        code = (code + o.tail_e) & 0x1F
    _pit_move(o, code & 0x1F, anim=o.hide_timer)


def _pit_circle_probe(o: Object, player) -> None:
    """$CC72: outside 96 px, or $44 expired, drop into the dive."""
    if _pit_radius(player, o, 0x60):
        o.hops = 6
    else:
        o.probe_timer -= 1
        if o.probe_timer == 0:
            o.hops = 6


def _pit_eye_state14(pool, o: Object, player, row, body_y: float) -> None:
    """$CAAE: slow down, then fly home to the park band."""
    sub = o.hops
    if sub == 0:
        o.eye_scale = (o.eye_scale - 6) & 0xFFFF
        if o.eye_scale & 0x8000:
            o.hops = 2
            o.phase = 0x20
            _pit_face_park(o, row, body_y)
        else:
            _pit_move(o, o.spit_cd * 2, anim=_pit_sight_code(o, player))
    elif sub == 2:
        o.phase -= 1
        if o.phase == 0:
            o.hops = 4
            o.tail_f = 3
            _pit_set_frame(o, o.anim_frame)
    else:
        o.eye_scale = 0x0120       # $3D=$20, $3E=1
        if not _pit_floor_probe(o, reach=0):
            o.eye_scale = 0x0058   # $3D=$58, $3E=0
        _pit_face_park(o, row, body_y)
        _pit_move(o, o.spit_cd * 2, anim=o.hide_timer)
        px = row[0]
        py = _pit_park_y(body_y, row)
        if 0 <= (fx_to_float(o.x_fx) + 4.0 - px) < 8 and \
                0 <= (py + 4.0 - fx_to_float(o.y_fx)) < 8:
            # $CB4D: back on the park band.  $1DDE[flag] = 1 and $1DE9--, so
            # the $69 controller can release this eye again in a later burst.
            o.substate = 4
            o.hops = 0
            o.saved_state = 0
            o.tail = 0
            o.tail_d = 0
            index = o.flags & 0x0F
            if index < len(pool.pit_parked):
                pool.pit_parked[index] = 1
                pool.pit_launched = (pool.pit_launched - 1) & 0xFF


def _pit_face_park(o: Object, row, body_y: float) -> None:
    """$CF49 + $809E2C: the direction code and animation toward the park."""
    code = _pit_direction_code(
        row[0] - fx_to_float(o.x_fx),
        _pit_park_y(body_y, row) - fx_to_float(o.y_fx))
    o.spit_cd = (code + 1) >> 1 & 0x0F
    o.anim_frame = ((code + 1) >> 2) & 0x07
    o.hide_timer = code


def _update_pit_core(pool: ObjectPool, o: Object, player) -> None:
    """$83:B96E: the fight's four states ($05 = 0/2/4/6 in the ROM)."""
    if o.state == 0:
        # $B989: the fight starts when the player leaves the entry corner
        # ($1031 >= $80 or $1034 < $238; the port's spawn is (32,668)).
        if not pool.pit_fight and not pool.pit_opened and \
                (player.x >= 128.0 or player.y < 568.0):
            _pit_start_fight(pool)
        if not pool.pit_fight:
            return
        body_y = _pit_eye_body(pool)[1]
        # $B9A0: once the body is inside the arena (0 < y < $2A0) the $69
        # leaves the trigger state and runs its three-frame countdown.
        if 0.0 < body_y < 0x2A0:
            o.state = 1
            pool.pit_count = 0
        return
    if o.state == 1:
        # $B9B9: $00C4:$45 -= $7800 a frame; when the high word drops below
        # $20 (three frames from zero) move on.  This is a fixed short wait.
        pool.pit_count = (pool.pit_count - 0x7800) & 0xFFFFFF
        if (pool.pit_count >> 16) < 0x20:
            pool.pit_count = (0x20 << 16) | (pool.pit_count & 0xFFFF)
            o.state = 2
        return
    if o.state == 2:
        # $B9E1: $1DF6 is the body's "climb finished" flag; $80BD5B is the
        # fight's sound cue (audio is the rendered track, so it is a no-op).
        if pool.pit_armed:
            o.state = 3
        return
    _pit_launch_controller(pool)          # $B9F1


def _update_pit_boss(pool: ObjectPool, o: Object, player) -> None:
    """Area 8's boss: $69 raises the fight flag, $6B climbs, $6C eyes follow.

    Measured on the pit take (docs/PIT_BOSS.md Â§4 and Â§7): $1DEA goes 1 when
    the player leaves the arena's entry corner; the body stays at y=700 for
    199 frames and then climbs to ~209 over ~1350 frames, bobbing at 187..216
    in state 2.  The ten satellite eyes park on their measured x, are released
    when the body starts to rise ($1DF7) and then follow it with the measured
    per-eye lag; the eleventh ($00 flag 10) is state 2, welded to the body at
    (+1, +$1C).  The $69's $B9F1 controller releases them in bursts of 2..4,
    one every $20 frames, once the body has finished climbing.
    """
    if o.species == PIT_CORE_SPECIES:
        _update_pit_core(pool, o, player)
        o.timer += 1
        return
    if o.species == PIT_BODY_SPECIES:
        if not pool.pit_fight:
            if not pool.pit_opened:
                o.state = 0
                o.substate = 0
                o.timer = 0
                o.y_fx = float_to_fx(700.0)
            return
        if pool.pit_opened == 1:
            # $BCD1 ends the $69's substate-4 script with $1DEB=2; the body's
            # hover handler reads it ($C198) and switches to state 4, which
            # plays the twelve-step leave from $81:E29A.  The script's own
            # length is not measured (the take has no kill), so the leave
            # starts when the controller sees the tenth dead eye ($BA4E).
            o.state = 4
            o.substate = 0
            pool.pit_leave += 1
            if pool.pit_leave >= len(PIT_LEAVE_STEPS) * PIT_LEAVE_FRAMES:
                o.active = False
                # The central eye ($6C flag 10) is welded to the body; it
                # leaves with it.
                for eye in pool.slots:
                    if eye.active and eye.species == PIT_EYE_SPECIES:
                        eye.active = False
                pool.pit_fight = False
                pool.pit_opened = 2
                pool.pit_leave = 0
                pool.boss_defeated = True
                pool.events |= OBJECT_EVENT_BOSS_DEFEATED
            return
        o.timer += 1
        climb = max(0, o.timer - _PIT_RISE_DELAY)
        o.state = 0 if climb < _PIT_RISE[-1][0] else 2
        o.y_fx = float_to_fx(_pit_body_y(climb))
        if o.state == 2:
            # $C18C: the climb is over (y caught up with $1DD1+$0C), which is
            # the $1DF6 the $69's controller waits for before its first burst.
            pool.pit_armed = 1
        return

    # $6C
    index = o.flags & 0x0F
    if not pool.pit_fight:
        o.state = 0
        o.substate = 0
        o.timer = 0
        o.x_fx = float_to_fx(128.0)   # the record's own position, stacked
        o.y_fx = float_to_fx(640.0)
        return
    o.timer += 1
    body_x, body_y = _pit_eye_body(pool)
    if index >= PIT_EYE_CORE_INDEX:
        # state 2 ($83:CD14): x = $1DD3 + 1, y = $1DD5 + $1C.
        o.state = 2
        o.substate = 2
        o.x_fx = float_to_fx(body_x + 1.0)
        o.y_fx = float_to_fx(body_y + 28.0)
        return
    row = _PIT_EYE_ROWS[index]
    o.state = 0
    if o.substate == 0:
        # $C7E3: init.  $06=2, animation $0C, $36=3, $0A=$20, $42=0.
        o.substate = 2
        o.spit_cd = 0x0C
        o.anim_phase = 0
        o.anim_frame = 5           # $E2EA[record] -> $CFBF(Y=5)
        o.x_fx = float_to_fx(128.0)
        o.y_fx = float_to_fx(640.0)
    elif o.substate == 2:
        # $C80E: park at $1DD5 - $D8 + A + B; the body's rise frees them.
        o.x_fx = float_to_fx(float(row[0]))
        o.y_fx = float_to_fx(_pit_park_y(body_y, row))
        if o.timer >= PIT_EYE_RELEASE:
            o.substate = 4
    elif o.substate == 4:
        # $C838: the band clamp is still measured (docs/PIT_BOSS.md Â§7.6);
        # $1DDE[flag] = 0 (this eye's release, from the $69 controller) sends
        # it to the launch machine.
        if index < len(pool.pit_parked) and not pool.pit_parked[index]:
            o.substate = 6
            o.hops = 0
            o.launched = True
        else:
            o.x_fx = float_to_fx(float(row[0]))
            o.y_fx = float_to_fx(body_y + _pit_eye_offset(index, o.timer))
    elif o.substate == 6:
        _pit_eye_state6(pool, o, player)
    elif o.substate == 8:
        _pit_return_restart(o)
    elif o.substate == 10:
        _pit_eye_state10(pool, o, player)
    elif o.substate == 12:
        _pit_eye_state12(pool, o, player)
    elif o.substate == 14:
        _pit_eye_state14(pool, o, player, row, body_y)


NATIVE_ENEMY_SPECIES = (0x2C, 0x07, 0x67)


def _def_number(value, default: float, lo: float, hi: float) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if out != out:  # NaN
        return default
    return max(lo, min(hi, out))


def _def_ai_enabled(species: int, defn: dict) -> bool:
    """Authored movement replaces native handlers only when asked.

    The three ported enemy handlers keep their exact ROM behaviour by default;
    *new* species (and anything without a native handler) use the authored
    profile.  ``override_ai`` is the explicit opt-in for a ported enemy.
    """
    movement = defn.get("movement") or {}
    return bool(movement.get("override_ai")) or \
        species not in NATIVE_ENEMY_SPECIES


def _def_fire_attack(pool: ObjectPool, o: Object, player, defn: dict,
                     attack: dict) -> None:
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)
    kind = attack.get("type")
    damage = max(0, as_int(attack.get("damage"), 1))
    if kind in ("projectile", "spread", "burst"):
        count = max(1, min(8, as_int(attack.get("count"), 1)))
        spread = _def_number(attack.get("spread"), 0.0, 0.0, 90.0) * \
            math.pi / 180.0
        speed = _def_number(attack.get("speed"), 1.5, 0.1, 8.0) * FX_ONE
        aim = attack.get("aim") or "player"
        if aim == "facing":
            base = 0.0 if o.facing >= 0 else math.pi
        elif aim == "up":
            base = -math.pi / 2.0
        elif aim == "down":
            base = math.pi / 2.0
        else:
            dx = player.x - ox
            dy = (player.y - 10.0) - oy
            base = math.atan2(dy, dx)
        shot_species = as_int(attack.get("species"), 0x67)
        for index in range(count):
            if count == 1:
                angle = base
            else:
                angle = base + spread * ((index / (count - 1)) - 0.5)
            _spawn_enemy_shot(
                pool, ox, oy,
                _c_int(math.cos(angle) * speed),
                _c_int(math.sin(angle) * speed),
                shot_species, damage)
        sfx = attack.get("sfx") or (defn.get("sounds") or {}).get("attack")
        sfx_id = SFX_NAME_TO_ID.get(sfx) if isinstance(sfx, str) else None
        if sfx_id is not None:
            pool.sfx_queue.append(sfx_id)
        else:
            pool.events |= OBJECT_EVENT_ENEMY_SHOOT
    elif kind == "lunge":
        o.state = 2
        o.phase = 16
        o.vx_fx = 0x0180 if player.x >= ox else -0x0180
    elif kind == "melee":
        if abs(player.x - ox) < 26.0 and abs(player.y - oy) < 30.0:
            _damage_player(player, ox, damage)


def _tick_def_attacks(pool: ObjectPool, o: Object, player, defn: dict) -> None:
    """Run authored attack patterns for a boss without replacing its AI."""
    attacks = defn.get("attacks") or []
    if not attacks or o.hp <= 0 or o.state in (5, 6):
        return
    o.attack_cd -= 1
    if o.attack_cd > 0:
        return
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)
    attack = attacks[o.attack_index % len(attacks)]
    reach = _def_number(attack.get("range"), 180.0, 0.0, 4096.0)
    if abs(player.x - ox) > reach or abs(player.y - oy) > max(96.0, reach):
        return
    o.attack_index = (o.attack_index + 1) % max(1, len(attacks))
    if attack.get("type") == "lunge":
        # Boss movement is state-machine territory; a data lunge would fight
        # the ported AI, so only the ranged/melee patterns run for bosses.
        o.attack_cd = 60
        return
    _def_fire_attack(pool, o, player, defn, attack)
    o.attack_cd = max(1, as_int(attack.get("cooldown"), 90))


def _update_def_enemy(pool: ObjectPool, o: Object, level, player,
                      defn: dict) -> None:
    """Data-driven enemy movement + attack scheduler (authored species)."""
    movement = defn.get("movement") or {}
    kind = movement.get("ai") or "walker"
    speed = _def_number(movement.get("speed"), 0.5, 0.0, 8.0) * FX_ONE
    aggro = _def_number(movement.get("range"), 160.0, 0.0, 4096.0)
    bob = _def_number(movement.get("bob"), 0.0, -128.0, 128.0)
    gravity = bool(movement.get("gravity", True))
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)
    dx = player.x - ox
    dy = (player.y - 10.0) - oy
    near = abs(dx) <= aggro
    if abs(dx) > 2.0:
        o.facing = 1 if dx > 0 else -1
    direction = 1 if o.facing >= 0 else -1

    # Attacks first: a turret can fire while standing still.
    o.attack_cd -= 1
    attacks = defn.get("attacks") or []
    if attacks and o.attack_cd <= 0 and near:
        attack = attacks[o.attack_index % len(attacks)]
        o.attack_index = (o.attack_index + 1) % max(1, len(attacks))
        _def_fire_attack(pool, o, player, defn, attack)
        o.attack_cd = max(1, as_int(attack.get("cooldown"), 90))

    surf = level_floor_at(level, ox, oy + 4.0)
    if gravity and surf is not None:
        o.y_fx = float_to_fx(surf)
        oy = surf

    if kind == "flyer":
        target_y = fx_to_float(o.origin_y_fx) + \
            math.sin(o.timer * 0.07) * max(4.0, bob or 14.0)
        if near and abs(dy) < 96.0:
            target_y = player.y - 18.0
        o.y_fx += _c_int(max(-0.9, min(0.9, (target_y - oy) * 0.08)) * FX_ONE)
        if near:
            step = _c_int(speed) if speed > 0 else 0x0068
            o.x_fx += direction * step
        o.state = 1
    elif kind == "charger":
        if o.state == 2:
            o.x_fx += o.vx_fx
            o.phase -= 1
            gx = fx_to_float(o.x_fx)
            surface = level_floor_at(level, gx, fx_to_float(o.y_fx) + 4.0)
            if surface is not None:
                o.y_fx = float_to_fx(surface)
            if o.x_fx < level.play_min_x * FX_ONE or \
                    o.x_fx > level.play_max_x * FX_ONE or o.phase <= 0:
                o.state = 0
                o.x_fx = max(int(level.play_min_x * FX_ONE),
                             min(int(level.play_max_x * FX_ONE), o.x_fx))
        else:
            if near and abs(dx) < 96.0:
                o.state = 2
                o.phase = 24
                o.vx_fx = _c_int(3.0 * FX_ONE) * direction
            else:
                o.state = 1
                o.x_fx += direction * _c_int(speed)
                if level_is_wall_at(level, fx_to_float(o.x_fx) +
                                    direction * 8.0, oy - 8.0):
                    o.facing = -o.facing
    elif kind == "walker":
        o.state = 1
        if near:
            o.x_fx += direction * _c_int(speed)
        else:
            if o.vx_fx == 0:
                o.vx_fx = _c_int(speed) * direction
            o.x_fx += o.vx_fx
            if abs(o.x_fx - o.origin_x_fx) > max(16.0, aggro * 0.5) * FX_ONE:
                o.vx_fx = -o.vx_fx
                o.facing = -o.facing
        if level_is_wall_at(level, fx_to_float(o.x_fx) +
                            direction * 8.0, fx_to_float(o.y_fx) - 8.0):
            o.x_fx -= direction * _c_int(speed)
            o.vx_fx = -o.vx_fx
            o.facing = -o.facing
        if gravity:
            surface = level_floor_at(level, fx_to_float(o.x_fx),
                                     fx_to_float(o.y_fx) + 4.0)
            if surface is not None:
                o.y_fx = float_to_fx(surface)
    elif kind == "turret":
        o.state = 0
        if gravity:
            surface = level_floor_at(level, ox, oy + 4.0)
            if surface is not None:
                o.y_fx = float_to_fx(surface)
    else:  # stationary
        o.state = 0

    # Keep authored spawns inside the room's playable strip.
    o.x_fx = max(int(level.play_min_x * FX_ONE),
                 min(int(level.play_max_x * FX_ONE), o.x_fx))



def _belth_anchors(level):
    return [rec for rec in level.objects if rec.species == BELTH_SPECIES]


def _belth_next_rng(pool: ObjectPool) -> int:
    pool.belth_rng = (pool.belth_rng * 1103515245 + 12345) & 0x7FFFFFFF
    return pool.belth_rng


def _spawn_belth_controller(pool: ObjectPool, level, player) -> None:
    """The state-2 controller (the boss): measured first appearance ~200 px
    from the player on one of the room's anchors ($B571: $3B=6, $06=2 -- the
    live trace shows it born (sub 0, phase 0) and in (2, 6) one sample
    later, then living there for the whole fight; docs/BELTH_68.md 9)."""
    anchors = _belth_anchors(level)
    if not anchors:
        return
    near = [a for a in anchors if 100.0 <= abs(a.x - player.x) <= 300.0]
    if not near:
        near = anchors
    a = near[_belth_next_rng(pool) % len(near)]
    o = _alloc(pool)
    if o is None:
        return
    _reset_object(o)
    o.active = True
    o.type = OBJECT_BOSS
    pool.boss_present = True
    o.species = BELTH_SPECIES
    o.flags = 0
    o.x_fx = float_to_fx(a.x)
    o.y_fx = float_to_fx(a.y)
    o.origin_x_fx = o.x_fx
    o.origin_y_fx = o.y_fx
    o.state = 2
    o.substate = 2
    o.phase = 6
    o.facing = 1 if a.x >= player.x else -1
    o.hp = boss_hp(BELTH_SPECIES, 0)
    hp_env = env("DC_BOSS_HP")
    if hp_env:
        o.hp = _atoi(hp_env)
    bx_env = env("DC_BOSS_X")
    by_env = env("DC_BOSS_Y")
    if bx_env:
        o.x_fx = float_to_fx(_atof(bx_env))
        o.origin_x_fx = o.x_fx
    if by_env:
        o.y_fx = float_to_fx(_atof(by_env))
        o.origin_y_fx = o.y_fx
    o.max_hp = o.hp
    pool.boss_alive = True
    pool.belth_spawned = True


def _belth_controller_update(pool: ObjectPool, o: Object, player, level) \
        -> None:
    o.timer += 1
    pool.boss_alive = True
    # (Death is handled where every other boss's is: the generic hp <= 0
    # branch of objects_check_projectiles, which also wipes the pieces.)
    # Hop between anchors: the ROM relocates the controller by
    # delete+respawn (~7 slots across the fight, docs/BELTH_68.md 9); the
    # port teleports in place so the boss's accumulated HP survives, which
    # the multi-instance ROM version preserves elsewhere.
    if o.timer > 0 and o.timer % BELTH_RELOCATE_FRAMES == 0:
        anchors = _belth_anchors(level)
        if anchors:
            a = anchors[_belth_next_rng(pool) % len(anchors)]
            o.x_fx = float_to_fx(a.x)
            o.y_fx = float_to_fx(a.y)
            o.facing = 1 if a.x >= player.x else -1
            o.hit_flash = 0   # fresh instance, no residual hit flash
    # Drag burst ($B7FD/$B83F): pull the player toward the controller at
    # 3 px/frame with a 4 px deadzone, in ~120-frame windows (measured 7
    # bursts across the fight; the +$1000 mirrors those helpers write are
    # the player task's own x/y fields).
    if (o.timer % BELTH_RELOCATE_FRAMES) < BELTH_DRAG_FRAMES:
        step = fx_to_float(BELTH_DRAG_SPEED_FX)
        dx = fx_to_float(o.x_fx) - player.x
        if abs(dx) > BELTH_DRAG_DEADZONE:
            d = min(step, abs(dx) - BELTH_DRAG_DEADZONE)
            player.x += d if dx > 0.0 else -d
            player.x_fx = float_to_fx(player.x)
        dy = fx_to_float(o.y_fx) - player.y
        if abs(dy) > BELTH_DRAG_DEADZONE:
            d = min(step, abs(dy) - BELTH_DRAG_DEADZONE)
            player.y += d if dy > 0.0 else -d
            player.y_fx = float_to_fx(player.y)
    # Keep the piece population churning (measured 3-10 sustained, 12 peak).
    pool.belth_piece_cd -= 1
    if pool.belth_piece_cd <= 0:
        pool.belth_piece_cd = BELTH_PIECE_SPAWN_CD
        alive = sum(1 for slot in pool.slots
                    if slot.active and slot.species == BELTH_SPECIES
                    and slot.type != OBJECT_BOSS)
        if alive < BELTH_PIECE_MAX:
            anchors = _belth_anchors(level)
            if anchors:
                a = anchors[_belth_next_rng(pool) % len(anchors)]
                piece = _alloc(pool)
                if piece is not None:
                    _reset_object(piece)
                    piece.active = True
                    piece.type = LEVEL_OBJECT_UNKNOWN
                    piece.species = BELTH_SPECIES
                    piece.flags = 0
                    piece.x_fx = float_to_fx(a.x)
                    piece.y_fx = float_to_fx(a.y)
                    piece.origin_x_fx = piece.x_fx
                    piece.origin_y_fx = piece.y_fx
                    piece.state = 0
                    piece.hp = 1
                    piece.burst = 240 + (_belth_next_rng(pool) % 7) * 60


def _belth_update(pool: ObjectPool, o: Object, player, level) -> None:
    if o.type == OBJECT_BOSS:
        _belth_controller_update(pool, o, player, level)
        return
    # ---- state 0: a parked piece ----
    o.timer += 1
    wig = ((o.timer // 4) & 1) ^ ((o.timer // 10) & 1)   # $B785/$B77E walker
    o.x_fx = o.origin_x_fx + (wig * 2 - 1) * FX_ONE
    if o.burst > 0:    # $3A: self-delete countdown (sub 2's delete branch)
        o.burst -= 1
        if o.burst == 0:
            o.active = False



def _ogre_update(pool: ObjectPool, o: Object, level, player) -> None:
    o.timer += 1
    ox = fx_to_float(o.x_fx)
    oy = fx_to_float(o.y_fx)
    # contact damage, the way the generic enemy branch does it
    if (abs(ox - player.x) < 14.0 and
            abs(oy - (player.y - 10.0)) < 18.0):
        _damage_player(player, ox, o.damage if o.damage > 0 else 1)
    if o.state == 0:
        if o.substate == 0:
            # idle: face the player, arm a hop once the landing probe
            # would find ground ($809CA4 with the $DC17 record looks
            # $34+0x68 below in the facing direction)
            o.facing = 1 if player.x >= ox else -1
            if o.timer % 90 == 0:
                lx = ox + o.facing * OGRE_HOP_DX * 0.5
                floor_y = level_floor_at(level, lx, oy + OGRE_PROBE_DROP)
                if floor_y is not None and abs(floor_y - oy) < 120.0:
                    o.substate = 2
                    o.burst = OGRE_ARM_FRAMES      # $3A countdown
        else:
            # armed: countdown, then lift off -- the flags!=0 branch of
            # $A01A spawns the $91 piece at every hop (measured: $91
            # appears exactly on the airborne frame)
            if o.burst > 0:
                o.burst -= 1
                if o.burst == 0:
                    o.state = 2
                    o.substate = 2
                    o.phase = 2
                    o.origin_x_fx = o.x_fx
                    o.origin_y_fx = o.y_fx
                    o.target_x_fx = float_to_fx(
                        ox + o.facing * OGRE_HOP_DX)
                    if o.flags:
                        piece = _alloc(pool)
                        if piece is not None:
                            _reset_object(piece)
                            piece.active = True
                            piece.type = LEVEL_OBJECT_UNKNOWN
                            piece.species = OGRE_PROJ_SPECIES
                            piece.flags = 0
                            piece.x_fx = o.x_fx
                            piece.y_fx = o.y_fx
                            piece.origin_x_fx = piece.x_fx
                            piece.origin_y_fx = piece.y_fx
                            piece.burst = 300   # thrown piece lifetime
    elif o.state == 2:
        # airborne: the measured arc, apex OGRE_HOP_RISE, landing at the
        # probe's floor; $3B steps 2 -> 4 -> 6 while it flies ($A05E/$A071)
        if o.hops >= OGRE_HOP_AIR_FRAMES:
            o.state = 4
            o.substate = 2
            o.hops = 0
            o.burst = OGRE_COOLDOWN    # the measured post-hop dwell
            floor_y = level_floor_at(
                level, fx_to_float(o.x_fx), oy + OGRE_PROBE_DROP)
            if floor_y is not None:
                o.y_fx = float_to_fx(floor_y)
            return
        o.hops += 1
        prog = o.hops / OGRE_HOP_AIR_FRAMES
        sx = fx_to_float(o.origin_x_fx)
        tx = fx_to_float(o.target_x_fx)
        o.x_fx = float_to_fx(sx + (tx - sx) * prog)
        lift = OGRE_HOP_RISE * 4.0 * prog * (1.0 - prog)
        o.y_fx = float_to_fx(fx_to_float(o.origin_y_fx) - lift)
        o.phase = 2 + int(prog * 3.0) * 2
    else:
        # landed: the measured post-hop phase -- the take shows the ogre
        # GLIDING ~0.5-0.75 px/frame toward the player (slot 8 walked
        # (576,87) -> (680,151) between hops), not standing still.  Then
        # it re-arms.
        o.phase = 0
        o.facing = 1 if player.x >= ox else -1
        o.x_fx += _c_int(o.facing * 0.5 * FX_ONE)
        if o.burst > 0:
            o.burst -= 1
        else:
            o.state = 0
            o.substate = 0


def _mimic_anim_reset(o: Object, anim_id: int) -> None:
    """$80F81D for the mimic's animation scripts ($0D38 table)."""
    script = MIMIC_ANIM_SCRIPTS.get(anim_id, MIMIC_ANIM_SCRIPTS[0])
    o.anim_id = anim_id
    o.anim_cursor = 0
    dur, _frame = script[0]
    o.anim_subtimer = dur & 0x7F
    o.anim_phase = 0


def _mimic_anim_tick(o: Object) -> None:
    """$80F83D on the secondary handler: decrement, advance/jump.

    `$0F` is the byte offset of the current [duration][frame] pair; duration
    zero means the following byte is a jump target in *frame index* units
    (`asl` -> byte offset), as in the area-6 `00 06` jump of animation 6.
    """
    script = MIMIC_ANIM_SCRIPTS.get(o.anim_id, MIMIC_ANIM_SCRIPTS[0])
    o.anim_phase += 1
    if o.anim_subtimer > 0:
        o.anim_subtimer -= 1
    if o.anim_subtimer != 0:
        return
    cursor = o.anim_cursor + 2
    entry = script.get(cursor)
    if entry is None:
        cursor = 0
        entry = script[0]
    dur, extra = entry
    if dur == 0:
        cursor = extra
        dur, _frame = script[cursor]
    o.anim_cursor = cursor
    o.anim_subtimer = dur & 0x7F


def _mimic_probe(o: Object, player) -> bool:
    if player is None:
        return False
    # $809CA4 is called with $34 temporarily reduced by $0F; its record
    # $81:DB5E is 64x64, plus the player's record half extents.
    return (abs(player.x - fx_to_float(o.x_fx)) <
            MIMIC_TRIGGER[0] + PLAYER_PROBE_HALF[0] and
            abs(player.y - (fx_to_float(o.y_fx) + MIMIC_PROBE_Y)) <
            MIMIC_TRIGGER[1] + PLAYER_PROBE_HALF[1])


def _mimic_finish_attack(o: Object) -> None:
    """Shared state-2 sub 6 / state-4 sub 4 return to idle."""
    o.state = 0
    o.substate = 0
    o.hops = MIMIC_COOLDOWN       # $38
    _mimic_anim_reset(o, 0)


def _mimic_update(pool: ObjectPool, o: Object, level, player) -> None:
    """Species $61: full $83:9BFF state machine + $83:9D3F animation tick."""
    state = o.state
    if state == 0:
        if player is not None:
            o.facing = 1 if player.x >= fx_to_float(o.x_fx) else -1
        if o.spit_cd:
            variant = o.phase & 0x0F
            if variant == 2:
                o.state = 2
            elif variant == 4:
                o.phase = 2
                o.state = 4
            else:
                o.phase = 2
                o.state = MIMIC_ROLL_STATES[_dark_rng(pool) & 7]
        elif o.hops:
            o.hops -= 1
        elif _mimic_probe(o, player):
            variant = o.phase & 0x0F
            o.state = variant if variant in (2, 4, 6) else 2
        _mimic_anim_tick(o)
        return

    if state == 2:
        sub = o.substate
        if sub == 0:
            o.substate = 2
            _mimic_anim_reset(o, 6)
        elif sub == 2:
            if o.anim_cursor == MIMIC_ATTACK_HIT_CURSOR:
                if o.spit_cd:
                    o.spit_cd = 0
                    o.burst = MIMIC_ATTACK_ALERT_HOLD
                else:
                    o.burst = MIMIC_ATTACK_HOLD
                    o.attack_flag = 1
                    o.attack_timer = MIMIC_ATTACK_FLAG
                o.substate = 4
        elif sub == 4:
            o.burst -= 1
            if o.burst <= 0:
                o.substate = 6
                _mimic_anim_reset(o, 8)
                o.burst = MIMIC_ATTACK_RECOVER
        elif sub == 6:
            o.burst -= 1
            if o.burst <= 0:
                _mimic_finish_attack(o)
        _mimic_anim_tick(o)
        return

    if state == 4:
        sub = o.substate
        if sub == 0:
            o.substate = 2
            _mimic_anim_reset(o, 2)
            o.burst = MIMIC_ATTACK4_WINDUP
        elif sub == 2:
            o.burst -= 1
            if o.burst <= 0:
                o.substate = 4
                _mimic_anim_reset(o, 4)
                o.burst = MIMIC_ATTACK4_RECOVER
        elif sub == 4:
            o.burst -= 1
            if o.burst <= 0:
                o.spit_cd = 0
                _mimic_finish_attack(o)
        _mimic_anim_tick(o)
        return

    if state == 6:
        # $83:9D0A: one RNG draw selects the follow-up state.
        o.state = MIMIC_ROLL_STATES[_dark_rng(pool) & 7]
        _mimic_anim_tick(o)
        return

    # Unknown state: mirror the state-0 idle safety.
    o.state = 0
    o.substate = 0
    _mimic_anim_tick(o)


def objects_update(pool: ObjectPool, level, player) -> None:
    pool.boss_alive = False
    # authored spawner drip: one frame off every waiting entry, then
    # the due ones spawn through the same enemy path as room records
    if pool.spawner_queue:
        due = []
        rest = []
        for species, x, y, flags, wait in pool.spawner_queue:
            if wait <= 1:
                due.append((species, x, y, flags))
            else:
                rest.append((species, x, y, flags, wait - 1))
        for species, x, y, flags in due:
            _spawn_enemy(pool, SimpleNamespace(species=species,
                                               flags=flags, x=x, y=y))
        pool.spawner_queue = rest
    pool.light_count = _count_lights(pool)
    if not pool.belth_spawned:
        if pool.belth_wait > 0:
            pool.belth_wait -= 1
        # Measured trigger: after ~680 frames of room time the player has
        # walked in, and the controller appears on an anchor within the
        # band around the player (first sighting: player (387,412),
        # controller (582,367)).  Hooks and defeat suppress the fight;
        # the DC_BOSS_* hooks also skip the delay (set at init).
        if pool.belth_wait == 0 and not pool.boss_defeated \
                and not env_flag("DC_BOSS_CLEAR") \
                and not env_flag("DC_BOSS_DEFEATED"):
            for rec in level.objects:
                if (rec.species == BELTH_SPECIES
                        and abs(rec.x - player.x) < BELTH_TRIGGER_DIST
                        and abs(rec.y - player.y) < 120.0):
                    _spawn_belth_controller(pool, level, player)
                    break
    for o in pool.slots:
        if not o.active:
            continue

        if o.type == OBJECT_NPC:
            o.timer += 1
            continue  # talkable but inert

        if o.species == LIGHT_SPECIES:
            _light_update(pool, o)
            continue

        if o.species in (GHOST_SPECIES, BAT_SPECIES):
            _dark_enemy_update(pool, o, player, level)
            continue

        if o.species in (PIT_CORE_SPECIES, PIT_BODY_SPECIES, PIT_EYE_SPECIES):
            _update_pit_boss(pool, o, player)
            continue

        if o.species == BELTH_SPECIES:
            _belth_update(pool, o, player, level)
            continue

        if o.species == OGRE_SPECIES:
            _ogre_update(pool, o, level, player)
            continue

        if o.species == OGRE_PROJ_SPECIES:
            # The ogre's thrown piece ($91): its own machine is not ported
            # yet; until then it lives the measured flight and expires
            # instead of piling up in the pool.
            if o.burst > 0:
                o.burst -= 1
                if o.burst == 0:
                    o.active = False
            continue

        if o.type == OBJECT_PLATFORM:
            o.timer += 1
            old_x = o.x_fx
            o.x_fx += o.vx_fx
            if abs(o.x_fx - o.origin_x_fx) > 48 * FX_ONE:
                o.vx_fx = -o.vx_fx
            ox = fx_to_float(o.x_fx)
            oy = fx_to_float(o.y_fx)
            if (player.vy_fx >= 0 and
                    abs(player.x - ox) <= 20.0 and
                    player.y >= oy - 4.0 and player.y <= oy + 6.0):
                player.y_fx = o.y_fx
                player.x_fx += (o.x_fx - old_x)
                player.y = oy
                player.x = fx_to_float(player.x_fx)
                player.vy_fx = 0
                player.vy = 0.0
                player.on_ground = True
            continue

        if o.type == OBJECT_TALISMAN:
            o.timer += 1
            o.y_fx = o.origin_y_fx + _c_int(
                math.sin(o.timer * 0.05) * 3.0 * FX_ONE)
            if _player_touches(o, player):
                player.talisman_mask |= (1 << o.species) & 0xFF
                player.active_talisman = o.species
                pool.last_talisman = o.species
                o.active = False
                pool.events |= OBJECT_EVENT_PICKUP | OBJECT_EVENT_TALISMAN
            continue

        if o.type == OBJECT_CREST_ITEM:
            o.timer += 1
            if _player_touches(o, player):
                # Crest pieces in the original grant the next Fire-Crest
                # element ($BE:A427..A533: Buster, Tornado, Claw, Demon Fire)
                # before they become plain stat upgrades.
                if player.fire_element < 4:
                    player.fire_element += 1
                    pool.last_fire_piece = player.fire_element
                    pool.events |= OBJECT_EVENT_FIRE_PIECE
                if player.max_hp < 10:
                    player.max_hp += 1
                player.hp = player.max_hp
                player.gold += 50
                if player.potions < 5:
                    player.potions += 1
                o.active = False
                pool.events |= OBJECT_EVENT_PICKUP | OBJECT_EVENT_CREST_PICKUP
            continue

        if o.type == OBJECT_BOSS:
            if o.state == 5:  # dying: hold the defeated pose, then go
                o.timer += 1
                if o.phase > 0:
                    o.phase -= 1
                else:
                    o.active = False
                continue
            pool.boss_alive = True
            o.timer += 1
            if o.hit_flash > 0:
                o.hit_flash -= 1
            boss_def = enemy_defs.get(o.species, o.flags)
            if boss_def is not None:
                _tick_def_attacks(pool, o, player, boss_def)
            dx = player.x_fx - o.x_fx
            dy = (player.y_fx - 16 * FX_ONE) - o.y_fx
            if o.species == 0x33:
                # Somulo, the colosseum dragon. The head is the weak point and
                # the fight is a fireball duel: idle -> windup -> fire (low or
                # high, aimed at Firebrand) -> recover, with a stagger when the
                # head is hit. Six head hits kill him.
                if o.state == 6:  # fainted: down, invulnerable, no attacks
                    if o.phase > 0:
                        o.phase -= 1
                    else:
                        # He comes back with three hits left and cannot give
                        # chase any more (substate 3). He stays where he fell:
                        # teleporting him to the room's gate put him out of the
                        # player's reach and the last three hits never landed.
                        # The "stuck in the door" framing belongs to the escape
                        # room, which the port does not model yet.
                        o.hp = 3
                        o.max_hp = 3
                        o.state = 0
                        o.phase = 40
                        o.substate = 3
                    o.y_fx = o.origin_y_fx
                    continue
                if o.state == 7:  # blind walk after the roar
                    towards = 1 if player.x_fx > o.x_fx else -1
                    o.facing = towards
                    o.x_fx += towards * _c_int(0.85 * FX_ONE)
                    if o.phase > 0:
                        o.phase -= 1
                    else:
                        o.state = 0  # eyes open: the fireball duel
                        o.phase = 40
                    if player.hp > 0 and abs(
                            fx_to_float(player.x_fx - o.x_fx)) < 70.0:
                        player.hp = 0
                    continue
                if o.hit_flash > 0 and o.state != 4:
                    o.state = 4  # stagger
                    o.phase = 36
                # The recording shows him walking the corridor after Firebrand:
                # close the distance when the player runs away.
                if o.state == 0 or o.state == 3:
                    if dx > 0:
                        o.facing = 1
                    elif dx < 0:
                        o.facing = -1
                    # Stuck in the gate (substate 3) he cannot give chase, which
                    # is what makes the last three hits possible.
                    if o.substate != 3:
                        if dx > 150 * FX_ONE:
                            o.x_fx += 0x0090
                        elif dx < -150 * FX_ONE:
                            o.x_fx -= 0x0090
                        lo = _c_int(40.0 * FX_ONE)
                        hi = _c_int((level.play_max_x - 60.0) * FX_ONE)
                        if o.x_fx < lo:
                            o.x_fx = lo
                        if o.x_fx > hi:
                            o.x_fx = hi
                o.phase -= 1
                if env_flag("DC_BOSS_NO_ATTACK"):
                    # Test hook: hold the duel in its hittable idle. Cycling
                    # through windup/fire left the head unhittable for ~65 of
                    # every 80 frames, so the scripted six-hit check could only
                    # ever land five hits and the boss survived the run.
                    o.state = 0
                    o.phase = 40
                    continue
                if o.phase <= 0:
                    if o.state == 0:  # idle, breathing
                        # Lore rule (Ghosts'n Goblins wiki): he only lowers his
                        # head to shoot when Firebrand is on the ground, and
                        # attacks from above if the player stays airborne.
                        if player.on_ground:
                            o.state = 1
                            o.phase = 34
                        else:
                            o.state = 5
                            o.phase = 26
                    elif o.state == 1:  # windup: head lowered, jaws open
                        o.state = 2
                        o.phase = 10
                    elif o.state == 2:  # fire
                        # Test hook: a passive boss lets the fight loop be
                        # verified without dodging.
                        if env_flag("DC_BOSS_NO_ATTACK"):
                            o.state = 0
                            o.phase = 30
                        else:
                            ox = fx_to_float(o.x_fx)
                            oy = fx_to_float(o.y_fx)
                            mouth_x = ox + (26.0 if dx > 0 else -26.0)
                            mouth_y = oy + 10.0
                            # Grounded player: the shot goes low and spreads
                            # into a fire wave when it lands (wiki).
                            o.substate = 1
                            target_y = player.y - 2.0
                            tx = player.x - mouth_x
                            ty = target_y - mouth_y
                            ln = math.sqrt(tx * tx + ty * ty)
                            if ln < 0.001:
                                ln = 1.0
                            _spawn_boss_fireball(
                                pool, mouth_x, mouth_y,
                                _c_int(tx / ln * 1.6 * FX_ONE),
                                _c_int(ty / ln * 1.6 * FX_ONE))
                            o.state = 3
                            o.phase = 20
                    elif o.state == 5:  # airborne player: attack from above
                        ox = fx_to_float(o.x_fx)
                        oy = fx_to_float(o.y_fx)
                        mouth_x = ox
                        mouth_y = oy - 40.0
                        o.substate = 2
                        tx = player.x - mouth_x
                        ty = player.y - mouth_y
                        ln = math.sqrt(tx * tx + ty * ty)
                        if ln < 0.001:
                            ln = 1.0
                        _spawn_boss_fireball(
                            pool, mouth_x, mouth_y,
                            _c_int(tx / ln * 1.6 * FX_ONE),
                            _c_int(ty / ln * 1.6 * FX_ONE))
                        o.state = 3
                        o.phase = 20
                    elif o.state == 3:  # recover
                        o.state = 0
                        o.phase = 12
                    elif o.state == 4:  # stagger over: back to idle
                        o.state = 0
                        o.phase = 30
                    else:
                        o.state = 0
                        o.phase = 30
                # The object stays planted: the head dip is a sprite state, not
                # a translation. Dragging y toward origin+86 used to sink him to
                # the world bottom (y=256) while idle, which is why the boss
                # looked like it slid instead of standing and animating.
                o.y_fx = o.origin_y_fx
            elif o.species == 0x13:
                # Grewon: a ground beast. It paces toward Firebrand, crouches,
                # then charges across the arena, and is helpless while turning
                # around.
                if o.hit_flash > 0 and o.state != 4:
                    o.state = 4
                    o.phase = 20
                o.phase -= 1
                ox = fx_to_float(o.x_fx)
                oy = fx_to_float(o.y_fx)
                surf = level_floor_at(level, ox, oy)
                if surf is not None and oy < surf:
                    o.y_fx = float_to_fx(surf)
                if o.phase <= 0:
                    if o.state == 0:  # pace toward the player
                        o.x_fx += 0x0080 if dx > 0 else -0x0080
                        o.facing = 1 if dx > 0 else -1
                        if abs(dx) < 90 * FX_ONE:
                            o.state = 1
                            o.phase = 26
                        else:
                            o.phase = 10
                    elif o.state == 1:  # crouch before the charge
                        o.state = 2
                        o.phase = 64
                        o.substate = o.facing
                    elif o.state == 2:  # charge
                        o.x_fx += 0x0300 if o.substate > 0 else -0x0300
                        if (o.x_fx < level.play_min_x * FX_ONE or
                                o.x_fx > level.play_max_x * FX_ONE):
                            o.x_fx = (_c_int(level.play_max_x * FX_ONE)
                                      if o.substate > 0
                                      else _c_int(level.play_min_x * FX_ONE))
                            o.state = 3
                            o.phase = 34
                        elif o.phase <= 1:
                            o.state = 3
                            o.phase = 34
                    elif o.state == 3:  # recover
                        o.state = 0
                        o.phase = 20
                    elif o.state == 4:
                        o.state = 0
                        o.phase = 20
                    else:
                        o.state = 0
                        o.phase = 20
                o.origin_y_fx = o.y_fx
            elif o.species == 0x09:
                # Hippogriff: hovers, dives, throws feathers -- and now and then
                # turns back into a statue. Shots do nothing then; a headbutt
                # wakes him (the recording shows this, randomly).
                if o.state == 5:
                    # Killed: the rubble stays on the floor for the phase.
                    o.phase -= 1
                    if o.phase <= 0:
                        o.active = False
                    continue
                if o.state == 6:
                    # Stone: shots spark off (the boss branch skips damage while
                    # state 6), only a headbutt at close range wakes him, and
                    # he gets bored after the phase timer runs out.
                    headbutt = (
                        player.dash_timer > 0 and
                        abs(fx_to_float(player.x_fx - o.x_fx)) < 30.0)
                    if headbutt:
                        o.state = 0
                        o.phase = 40
                        o.hit_flash = 10
                    else:
                        o.phase -= 1
                        if o.phase <= 0:
                            o.state = 0  # got bored, woke on his own
                            o.phase = 40
                    continue
                if o.hit_flash > 0 and o.state != 4:
                    o.state = 4
                    o.phase = 20
                o.phase -= 1
                if o.phase <= 0:
                    if o.state == 0:  # hover and track
                        # Occasionally turn to stone: 1 in 4 every cycle, or
                        # always with the test hook.
                        if (env_flag("DC_BOSS_STATUE") or
                                (o.timer > 120 and (o.hops % 4) == 3)):
                            o.state = 6
                            o.phase = 260
                            o.hops += 1
                        else:
                            if o.hops & 1:
                                o.state = 1
                            else:
                                o.state = 2
                            o.hops += 1
                            o.phase = 50 if o.state == 1 else 30
                    elif o.state == 1:  # feather volley
                        ox = fx_to_float(o.x_fx)
                        oy = fx_to_float(o.y_fx)
                        for k in range(-1, 2):
                            tx = player.x - ox
                            ty = (player.y - 12.0) - oy
                            ln = math.sqrt(tx * tx + ty * ty)
                            if ln < 0.001:
                                ln = 1.0
                            _spawn_enemy_shot(
                                pool, ox, oy,
                                _c_int(tx / ln * 1.3 * FX_ONE +
                                       k * 0.4 * FX_ONE),
                                _c_int(ty / ln * 1.3 * FX_ONE))
                        o.state = 0
                        o.phase = 40
                    elif o.state == 2:  # dive
                        o.x_fx += 0x0240 if dx > 0 else -0x0240
                        o.y_fx += 0x0180 if dy > 0 else -0x0180
                        o.state = 3
                        o.phase = 26
                    elif o.state == 3:  # climb back
                        o.x_fx += _c_div(o.origin_x_fx - o.x_fx, 8)
                        o.y_fx += _c_div(o.origin_y_fx - o.y_fx, 8)
                        o.state = 0
                        o.phase = 30
                    elif o.state == 4:
                        o.state = 0
                        o.phase = 20
                    else:
                        o.state = 0
                        o.phase = 30
                if o.state == 0:
                    o.y_fx = o.origin_y_fx + _c_int(
                        math.sin(o.timer * 0.06) * 14.0 * FX_ONE)
            elif o.species == 0x86 or o.species == 0x8D:
                # Phalanx: the demon form hovers and lobs slow orbs. The
                # second form keeps the same head AI but uses the $8D body
                # sheet (the live boss2 save contains $86 + many $8D parts).
                if o.hit_flash > 0 and o.state != 4:
                    o.state = 4
                    o.phase = 20
                o.phase -= 1
                if o.phase <= 0:
                    if o.state == 0:  # drift above the player
                        o.x_fx += 0x00A0 if dx > 0 else -0x00A0
                        o.y_fx = o.origin_y_fx + _c_int(
                            math.sin(o.timer * 0.05) * 18.0 * FX_ONE)
                        if o.timer % 90 == 0:
                            o.state = 1
                            o.phase = 26
                        else:
                            o.phase = 4
                    elif o.state == 1:  # orb
                        ox = fx_to_float(o.x_fx)
                        oy = fx_to_float(o.y_fx)
                        tx = player.x - ox
                        ty = (player.y - 10.0) - oy
                        ln = math.sqrt(tx * tx + ty * ty)
                        if ln < 0.001:
                            ln = 1.0
                        _spawn_enemy_shot(
                            pool, ox, oy + 14.0,
                            _c_int(tx / ln * 1.1 * FX_ONE),
                            _c_int(ty / ln * 1.1 * FX_ONE))
                        o.state = 0
                        o.phase = 60
                    elif o.state == 4:
                        o.state = 0
                        o.phase = 20
                    else:
                        o.state = 0
                        o.phase = 20
            elif o.species == 0xA5:
                # Arma, species $A5.  ROM handler BE:E6EE, state table
                # BE:E731; the state byte ($05) is a byte offset into that
                # table, so states are numbered 0,2,4,...  Ported here:
                #   0  entrance: sink from the post to the arena floor
                #   2  hover: bob on the post, then choose the next attack
                #      (the ROM's chooser at BE:ED13 reads the player's
                #      vertical offset: far -> volley, near -> dive)
                #   4  approach: close the horizontal gap at 0x00A0/frame
                #   6  volley: two aimed shots, then back to 2 with vy=0x0108
                #   8  dive: rush the player's line at 0x0280/frame
                #   10 fall: gravity 0x28 until the floor
                #   12 turn: stop, flip facing, back to 2
                #   24 flee: rise off-screen (the wiki's "escapes after
                #      taking enough hits")
                # States 14/16 (rise variants), 18/20 (helper spawns) and the
                # 22 attack cycle are not ported yet; docs/ARMA_AI.md lists
                # them with their ROM addresses.
                hover_y = o.origin_y_fx - _c_int(81.0 * FX_ONE)
                if o.state == 0:
                    # Entrance: rise from the spawn point to the hover post.
                    if o.y_fx > hover_y:
                        o.y_fx -= 0x0100
                    if o.y_fx <= hover_y:
                        o.y_fx = hover_y
                        o.state = 2
                        o.phase = 60
                elif o.state == 24:
                    # Flee: climb away and free the slot once off-screen.
                    o.y_fx -= 0x0200
                    o.x_fx += 0x0080 if o.x_fx < o.origin_x_fx else -0x0080
                    o.phase -= 1
                    if o.phase <= 0:
                        o.active = False
                elif o.state == 2:  # hover on the post
                    o.y_fx = hover_y + _c_int(math.sin(o.timer * 0.05) * 10.0 * FX_ONE)
                    o.phase -= 1
                    if o.phase <= 0:
                        # The ROM chooses at BE:ED13 from $809D8E's direction
                        # code (thresholds $1A/$17/$0A/$07); that code is not
                        # decoded yet, so the port alternates the two attacks
                        # the recording shows, starting with the volley.
                        if o.hops & 1:
                            o.state = 8
                            o.phase = 30
                        else:
                            o.state = 6
                            o.phase = 24
                        o.hops += 1
                elif o.state == 4:  # approach
                    if abs(dx) > 16 * FX_ONE:
                        o.x_fx += 0x00A0 if dx > 0 else -0x00A0
                    o.phase -= 1
                    if o.phase <= 0 or abs(dx) <= 16 * FX_ONE:
                        o.state = 6
                        o.phase = 24
                elif o.state == 6:  # volley
                    ox = fx_to_float(o.x_fx)
                    oy = fx_to_float(o.y_fx)
                    if o.phase == 24:
                        for k in range(2):
                            ty = (player.y - 18.0 - float(k) * 10.0) - oy
                            tx = player.x - ox
                            ln = math.sqrt(tx * tx + ty * ty)
                            if ln < 0.001:
                                ln = 1.0
                            # Arma's breath is a plain shot: only Somulo's
                            # fireball leaves a firewall.
                            _spawn_enemy_shot(
                                pool, ox + (16.0 if tx > 0 else -16.0), oy,
                                _c_int(tx / ln * 1.5 * FX_ONE),
                                _c_int(ty / ln * 1.5 * FX_ONE))
                    o.phase -= 1
                    if o.phase <= 0:
                        # BE:E8CE: back to the hover.
                        o.state = 2
                        o.phase = 70
                elif o.state == 8:  # dive
                    if abs(dx) > 8 * FX_ONE:
                        o.x_fx += 0x0280 if dx > 0 else -0x0280
                    o.y_fx += 0x0100
                    o.phase -= 1
                    if o.phase <= 0:
                        o.state = 10
                        o.phase = 90
                elif o.state == 10:  # fall
                    o.y_fx += o.vy_fx
                    o.vy_fx = min(0x0100, o.vy_fx + 0x0028)
                    surf = level_floor_at(level, fx_to_float(o.x_fx),
                                          fx_to_float(o.y_fx))
                    if surf is not None and fx_to_float(o.y_fx) >= surf:
                        o.y_fx = float_to_fx(surf)
                        o.vy_fx = 0
                        o.state = 12
                        o.phase = 20
                    o.phase -= 1
                    if o.phase <= 0:
                        o.vy_fx = 0
                        o.state = 12
                        o.phase = 20
                elif o.state == 12:  # turn
                    o.vy_fx = 0
                    o.facing = 1 if dx >= 0 else -1
                    o.phase -= 1
                    if o.phase <= 0:
                        o.state = 14
                        o.phase = 120
                elif o.state == 14:  # rise back to the post
                    if o.y_fx > hover_y:
                        o.y_fx -= 0x0200
                    o.phase -= 1
                    if o.y_fx <= hover_y or o.phase <= 0:
                        o.y_fx = hover_y
                        o.state = 2
                        o.phase = 60
                else:
                    o.state = 2
                    o.phase = 40
            else:
                # Hippogriff / Stage Boss: swoop and hover above Firebrand,
                # and punish with a three-shot spread every 110 frames.
                if abs(dx) > 12 * FX_ONE:
                    o.x_fx += 0x0100 if dx > 0 else -0x0100
                target_y = o.origin_y_fx + _c_int(
                    math.sin(o.timer * 0.06) * 28.0 * FX_ONE)
                if (o.timer % 140) > 90:
                    target_y = player.y_fx - 12 * FX_ONE
                if o.y_fx < target_y:
                    o.y_fx += 0x00C0
                elif o.y_fx > target_y:
                    o.y_fx -= 0x00C0
                if o.timer % 110 == 40:
                    bx = fx_to_float(o.x_fx)
                    by = fx_to_float(o.y_fx)
                    tx = player.x - bx
                    ty = (player.y - 10.0) - by
                    ln = math.sqrt(tx * tx + ty * ty)
                    if ln < 0.001:
                        ln = 1.0
                    tx /= ln
                    ty /= ln
                    for k in range(-1, 2):
                        ang = float(k) * 0.35
                        cx = tx * math.cos(ang) - ty * math.sin(ang)
                        cy = tx * math.sin(ang) + ty * math.cos(ang)
                        _spawn_enemy_shot(pool, bx, by,
                                          _c_int(cx * 1.4 * FX_ONE),
                                          _c_int(cy * 1.4 * FX_ONE))
            # Keep boss art turned toward the player between attack states.
            if dx > 8 * FX_ONE:
                o.facing = 1
            elif dx < -8 * FX_ONE:
                o.facing = -1

            ox = fx_to_float(o.x_fx)
            oy = fx_to_float(o.y_fx)
            if (abs(ox - player.x) < 20.0 and
                    abs(oy - (player.y - 11.0)) < 22.0):
                if player.dash_timer > 0:
                    o.hp -= 1
                    pool.events |= OBJECT_EVENT_ENEMY_HIT
                    player.dash_timer = 0
                    if o.hp <= 0:
                        o.active = False
                        pool.boss_alive = False
                        pool.boss_defeated = True
                        pool.events |= OBJECT_EVENT_BOSS_DEFEATED
                        _spawn_pickup(pool, ox, oy)
                else:
                    _damage_player(player, ox, o.damage if o.damage > 0 else 1)
            continue

        if o.type == OBJECT_ENEMY:
            ox = fx_to_float(o.x_fx)
            oy = fx_to_float(o.y_fx)
            o.timer += 1
            defn = enemy_defs.get(o.species, o.flags)
            if defn is not None and _def_ai_enabled(o.species, defn):
                _update_def_enemy(pool, o, level, player, defn)
            elif o.species == 0x2C:
                # Area 2 Skeleton walker: ground patrol.
                o.state = 1
                o.x_fx += o.vx_fx
                ox = fx_to_float(o.x_fx)
                if (level_is_wall_at(level,
                                     ox + (8.0 if o.vx_fx > 0 else -8.0),
                                     oy - 8.0) or
                        abs(o.x_fx - o.origin_x_fx) > 96 * FX_ONE):
                    o.vx_fx = -o.vx_fx
                    o.facing = 1 if o.vx_fx >= 0 else -1
                surf = level_floor_at(level, ox, oy + 4.0)
                if surf is not None:
                    o.y_fx = float_to_fx(surf)
            elif o.species == 0x07:
                # Area 2/3 Bat/Watcher: sine wave swoop.
                o.state = 1
                dx = player.x_fx - o.x_fx
                if abs(dx) < 200 * FX_ONE:
                    o.x_fx += 0x0080 if dx > 0 else -0x0080
                    o.y_fx = o.origin_y_fx + _c_int(
                        math.sin(o.timer * 0.08) * 18.0 * FX_ONE)
            elif o.species == 0x67:
                # Authentic $83:AF74 handler (see GhoulUpdate above). The
                # contact-damage tail below still runs for ghouls.
                _ghoul_update(o, level, player, pool)
            elif o.species == ZOMBIE_SPECIES:
                # Authentic $83:E43A handler (docs/ZOMBIE_7D.md). The
                # contact-damage tail below still runs for zombies.
                _zombie_update(pool, o, level, player)
            elif o.species == BONEHANDS_SPECIES:
                # Authentic $83:A727 handler (docs/HANDS_65.md); the child
                # bone state 8 is not ported yet.
                _bonehands_update(pool, o, level, player)
            elif o.species == SPIKE_SPECIES:
                _spike_update(pool, o, level, player)
            elif o.species == SPIKE_SHARD_SPECIES:
                _spike_shard_update(pool, o, level, player)
            elif o.species == B75_SPECIES:
                _b75_update(pool, o, level, player)
            elif o.species == B78_SPECIES:
                _b78_update(pool, o, level, player)
            elif o.species == B39_SPECIES:
                _b39_update(pool, o, level, player)
            elif o.species == B77_SPECIES:
                _b77_update(pool, o, level, player)
            elif o.species == B76_SPECIES:
                _b76_update(pool, o, level, player)
            elif o.species == B74_SPECIES:
                _b74_update(pool, o, level, player)
            elif o.species == MIMIC_SPECIES:
                _mimic_update(pool, o, level, player)
            else:
                # Generic enemy for species whose ROM handler is not ported yet.
                # Placement decides the style: enemies spawned well above a
                # floor fly (hover + 2D chase), grounded ones patrol and walk
                # toward the player. Keeps rooms lively without the ghoul's hop
                # behaviour leaking into every other species.
                dx = player.x_fx - o.x_fx
                dy = player.y_fx - o.y_fx
                near = abs(dx) < 140 * FX_ONE and abs(dy) < 64 * FX_ONE
                spawn_x = fx_to_float(o.origin_x_fx)
                spawn_y = fx_to_float(o.origin_y_fx)
                # No floor under the spawn also means "flying": those spawns
                # hang over pits or above the walkable layer.
                surf = level_floor_at(level, spawn_x, spawn_y)
                airborne = surf is None or surf - spawn_y > 24.0
                if airborne:
                    if o.state == 2:
                        # Dive attack: locked velocity for a few frames.
                        o.x_fx += o.vx_fx
                        o.y_fx += o.vy_fx
                        o.phase -= 1
                        if o.phase <= 0:
                            o.state = 0
                            o.phase = 90
                            o.vx_fx = 0
                            o.vy_fx = 0
                    else:
                        # Flyer: drift toward the player, bob around spawn.
                        o.facing = 1 if dx >= 0 else -1
                        if abs(dx) > 8 * FX_ONE:
                            o.x_fx += o.facing * 0x0070
                        target_y = fx_to_float(o.origin_y_fx) + \
                            math.sin(o.timer * 0.07) * 14.0
                        if abs(player.y - 14.0 - target_y) < 60.0:
                            target_y = player.y - 14.0
                        cur_y = fx_to_float(o.y_fx)
                        if target_y > cur_y + 1.0:
                            o.y_fx += 0x0050
                        elif target_y < cur_y - 1.0:
                            o.y_fx -= 0x0050
                        if o.phase > 0:
                            o.phase -= 1
                        elif (abs(dx) < 64 * FX_ONE and
                              abs(dy) < 180 * FX_ONE):
                            # Swoop at the player's current position.
                            ddx = float(dx)
                            ddy = float(dy)
                            ln = math.sqrt(ddx * ddx + ddy * ddy)
                            if ln < 0.001:
                                ln = 1.0
                            o.vx_fx = _c_int(ddx / ln * 3.0 * FX_ONE)
                            o.vy_fx = _c_int(ddy / ln * 3.0 * FX_ONE)
                            o.state = 2
                            o.phase = 22
                else:
                    if o.state == 2:
                        # Ground lunge: short horizontal burst.
                        o.x_fx += o.facing * 0x0200
                        gx = fx_to_float(o.x_fx)
                        gy = fx_to_float(o.y_fx)
                        surf = level_floor_at(level, gx, gy + 4.0)
                        if surf is not None:
                            o.y_fx = float_to_fx(surf)
                        o.phase -= 1
                        if o.phase <= 0:
                            o.state = 0
                            o.phase = 80
                    else:
                        if near:
                            o.facing = 1 if dx >= 0 else -1
                            if abs(dx) > 10 * FX_ONE:
                                o.x_fx += o.facing * 0x0068
                        else:
                            if o.vx_fx == 0:
                                o.vx_fx = 0x0048
                            o.x_fx += o.vx_fx
                            if abs(o.x_fx - o.origin_x_fx) > 48 * FX_ONE:
                                o.vx_fx = -o.vx_fx
                                o.facing = 1 if o.vx_fx >= 0 else -1
                        gx = fx_to_float(o.x_fx)
                        gy = fx_to_float(o.y_fx)
                        surf = level_floor_at(level, gx, gy + 4.0)
                        if surf is not None:
                            o.y_fx = float_to_fx(surf)
                        if o.phase > 0:
                            o.phase -= 1
                        elif (near and abs(dx) > 14 * FX_ONE and
                              abs(dx) < 52 * FX_ONE):
                            o.state = 2
                            o.phase = 14
            ox = fx_to_float(o.x_fx)
            oy = fx_to_float(o.y_fx)
            px = player.x
            py = player.y - 10.0
            if (abs(ox - px) < 14.0 and abs(oy - py) < 18.0 and
                    o.species not in (SPIKE_SPECIES, SPIKE_SHARD_SPECIES) and
                    not (o.species == BONEHANDS_SPECIES and o.state == 0)):
                # Hidden $65 arms (state 0) do not hurt the player; the $79
                # row ($81:E9F2) is all zeros and the $7A shards are inert.
                if player.dash_timer > 0:
                    o.hp = 0
                    o.active = False
                    pool.events |= OBJECT_EVENT_ENEMY_HIT
                    _queue_def_sound(pool, defn or {}, "death")
                    _spawn_pickup(pool, ox, oy + 8.0)
                else:
                    _damage_player(player, ox, o.damage if o.damage > 0 else 1)
            continue

        if o.hit_flash > 0:
            o.hit_flash -= 1

        if o.type == OBJECT_ENEMY_SHOT:
            o.timer += 1
            sx = fx_to_float(o.x_fx)
            sy = fx_to_float(o.y_fx)
            if o.state == 1:
                # Firewall flame: stays put, burns for a while.
                if o.timer > 90:
                    o.active = False
                elif (abs(sx - player.x) < 9.0 and
                      abs(sy - (player.y - 6.0)) < 16.0):
                    _damage_player(player, sx, o.damage if o.damage > 0 else 1)
                continue
            o.x_fx += o.vx_fx
            o.y_fx += o.vy_fx
            sx = fx_to_float(o.x_fx)
            sy = fx_to_float(o.y_fx)
            hit_ground = level_is_solid_at(level, sx, sy) or (
                level_floor_at(level, sx, sy) is not None and
                sy >= float(level.world_h - 24))
            if (o.timer > 240 or hit_ground or
                    sx < level.play_min_x - 16.0 or
                    sx > level.play_max_x + 16.0 or
                    sy < 0.0 or sy > float(level.world_h)):
                if o.substate == 1 and hit_ground:
                    _spawn_firewall(pool, sx, sy - 4.0)
                o.active = False
                continue
            if (abs(sx - player.x) < 10.0 and
                    abs(sy - (player.y - 10.0)) < 12.0):
                _damage_player(player, sx, o.damage if o.damage > 0 else 1)
                if o.substate == 1:
                    _spawn_firewall(pool, sx, sy)
                o.active = False
            continue

        if o.type != OBJECT_PICKUP:
            continue

        if o.state == 0:
            o.vy_fx += HEART_GRAVITY_FX
            if o.vy_fx > 0x0600:
                o.vy_fx = 0x0600
            o.y_fx += o.vy_fx

            x = fx_to_float(o.x_fx)
            y = fx_to_float(o.y_fx)
            surface = level_floor_at(level, x, y)
            if surface is not None and y >= surface:
                o.y_fx = float_to_fx(surface)
                o.bounce_fx -= HEART_BOUNCE_STEP
                if o.bounce_fx > 0:
                    o.vy_fx = -o.bounce_fx
                else:
                    o.bounce_fx = 0
                    o.vy_fx = 0
                    o.state = 1  # at rest

        if _player_touches(o, player):
            if player.hp < player.max_hp:
                player.hp += 1
            player.gold += 10
            o.active = False
            pool.events |= OBJECT_EVENT_PICKUP

    pool.light_count = _count_lights(pool)


def objects_check_projectiles(pool: ObjectPool, projectiles, player=None) -> None:
    for p in projectiles.slots:
        if not p.active:
            continue
        px = fx_to_float(p.x_fx)
        py = fx_to_float(p.y_fx)
        dmg = p.damage if p.damage > 0 else 1

        for o in pool.slots:
            if not o.active:
                continue
            ox = fx_to_float(o.x_fx)
            oy = fx_to_float(o.y_fx)

            if o.species == PIT_EYE_SPECIES and \
                    (o.flags & 0x0F) < PIT_EYE_CORE_INDEX:
                # docs/boss_hp.txt: each satellite eye takes 3 hits.  The box
                # is the port's (the ROM's probe is $809CA4); the damage is
                # the current form's column in that table.  Neither the body
                # nor the central eye is here: the $6B has no hit points in
                # the ROM (docs/PIT_BOSS.md 7.14), and the fight's script
                # counts only the ten satellites ($1DF8 == 10 at $BA4E) --
                # the welded eye leaves with the body.
                if abs(px - ox) <= 8.0 and abs(py - oy) <= 8.0:
                    p.active = False
                    dmg = (_pit_damage(player) if player is not None
                           else (5 if p.damage >= 2 else 1))
                    o.hp -= dmg
                    o.hit_flash = 8
                    pool.events |= OBJECT_EVENT_ENEMY_HIT
                    if o.hp <= 0:
                        o.active = False
                        pool.pit_dead += 1        # $1DF8
                continue

            if o.type == OBJECT_URN:
                # The urn's record ($81:D85A) is 4x8; keep the old generous
                # box only when the generated table is absent.
                urn_half = hitboxes.half(0x57) or (URN_HALF + 4.0,
                                                   URN_HALF + 14.0)
                if hitboxes.boxes_overlap(px, py, hitboxes.FIREBALL_HALF,
                                          ox, oy, urn_half):
                    o.active = False
                    p.active = False
                    pool.events |= OBJECT_EVENT_BREAK
                    _spawn_pickup(pool, ox, oy + URN_HALF)
                    break
            elif o.type == OBJECT_ENEMY and \
                    (o.species == 0x67 or o.species == OGRE_SPECIES or
                     o.species == ZOMBIE_SPECIES or
                     o.species == SPIKE_SPECIES or
                     o.state != 0 or
                     enemy_defs.get(o.species, o.flags) is not None):
                # Ghouls and ogres are hittable in every state: the ROM's $05
                # values are behaviour states, not an emerge phase.
                # Authored species are always hittable (a turret stays in
                # state 0).
                #
                # The ROM test ($82:880F, docs/COMBAT_HIT.md) is the sum of
                # the attacker's and the target's half extents from their
                # bank-$81 records, not a fixed box.  The fireball record is
                # 4x4; species records come from the generated hitboxes.json
                # and fall back to the old 12x12 when a species was not
                # measured (e.g. the ogre, whose record moves with its state).
                tgt_half = hitboxes.half(o.species)
                if tgt_half is None:
                    tgt_half = (12, 12)
                if hitboxes.boxes_overlap(px, py, hitboxes.FIREBALL_HALF,
                                          ox, oy, tgt_half):
                    p.active = False
                    if o.species == SPIKE_SPECIES:
                        # $83:DFF9 hit reaction: the fireball's $2E word
                        # is 1 ($82:E41B), the ordinary knockback branch.
                        _spike_on_hit(pool, o, player, flags=1)
                        break
                    defn = enemy_defs.get(o.species, o.flags)
                    # An authored forms_damage row replaces the shot's
                    # own damage with the same ten columns and for_form
                    # semantics the boss table uses; 0 = N/A, the form
                    # cannot hurt it.  Defense does not shave it, the
                    # same way the boss branch never shaves its row.
                    #
                    # Native species use the ROM's bank-$81 damage row
                    # (hitboxes.json) with the same ten columns; the
                    # ghoul/ogre row's Fire column is 1, the all-zero $79
                    # row means immune.  Only the damage values come from
                    # here: the port's HP/defense model is unchanged.
                    authored_row = (
                        enemy_defs.forms_damage(o.species, o.flags)
                        if player is not None else None)
                    if authored_row is not None:
                        dmg = authored_row.for_form(
                            player.crest_form, player.on_ground)
                    elif defn is not None:
                        # An authored definition is a deliberate stat edit and
                        # keeps its defense; the native row is the fallback
                        # for species without an authored entry.
                        defense = max(0, as_int(
                            (defn.get("status") or {}).get("defense"), 0))
                        dmg = max(1, dmg - defense)
                    elif player is not None and hitboxes.has_damage(o.species):
                        row = hitboxes.damage_row(o.species)
                        dmg = BossDamage(*row).for_form(
                            player.crest_form, player.on_ground)
                    # A zero row byte (or an authored N/A) is a hit with no
                    # damage: the projectile is consumed, but the ROM skips
                    # the HP subtraction, the flash and the impact sound.
                    if dmg > 0:
                        if defn is not None:
                            _queue_def_sound(pool, defn, "hurt")
                        o.hp -= dmg
                        o.hit_flash = 8
                        pool.events |= OBJECT_EVENT_ENEMY_HIT
                        if o.hp <= 0:
                            if defn is not None:
                                _queue_def_sound(pool, defn, "death")
                            _spawn_pickup(pool, ox, oy + 8.0)
                            o.active = False
                    break
            elif o.type == OBJECT_ENEMY_SHOT:
                if abs(px - ox) <= 8.0 and abs(py - oy) <= 8.0:
                    p.active = False
                    o.active = False
                    pool.events |= OBJECT_EVENT_ENEMY_HIT
                    break
            elif o.type == OBJECT_BOSS:
                if o.state == 5 or o.state == 6:
                    continue  # collapsing or fainted: ignore hits
                hw = 40.0 if o.species == 0x33 else 20.0
                hh = 46.0 if o.species == 0x33 else 24.0
                if abs(px - ox) <= hw and abs(py - oy) <= hh:
                    if o.species == 0x09 and o.state == 6:
                        p.active = False  # spark off the stone
                        break
                    # Somulo flashes white for ~33 frames after a hit in the
                    # recording and cannot be hit again until it ends, so the
                    # six-hit rhythm is the player's, not a machine gun.
                    # Grewon turns green for 45..75 frames and is invincible
                    # until he changes back: hits during it do nothing.
                    if ((o.species == 0x33 or o.species == 0x13) and
                            o.hit_flash > 0):
                        continue
                    # docs/boss_hp.txt: each form's column decides the
                    # damage; bosses with no row (Somulo's scripted fight)
                    # keep the projectile's own damage.
                    # phase 0: the two-form rows (Dark Demon) are not wired
                    # to a form index yet, so the first value is used.
                    # An authored forms_damage row (enemies.json) wins
                    # over the documented table: same ten columns and the
                    # same for_form semantics, so authored species can
                    # carry their own per-form damage.
                    authored_row = (
                        enemy_defs.forms_damage(o.species, o.flags)
                        if player is not None else None)
                    if authored_row is not None:
                        form_damage = authored_row.for_form(
                            player.crest_form, player.on_ground)
                    else:
                        form_damage = (
                            boss_damage(o.species, o.flags, player.crest_form,
                                        player.on_ground)
                            if player is not None else None)
                    if form_damage is not None:
                        dmg = form_damage
                    p.active = False
                    o.hp -= dmg
                    if o.species == 0x33:
                        o.hit_flash = 32
                    elif o.species == 0x13:
                        o.hit_flash = 60
                    else:
                        o.hit_flash = 8
                    pool.events |= OBJECT_EVENT_ENEMY_HIT
                    if o.hp <= 0:
                        if o.species == 0x33:
                            if (o.hops == 0 and
                                    not env_flag("DC_BOSS_SKIP_FAINT")):
                                # First death blow is not death: he faints
                                # (wiki). The player is free to move while he
                                # is down, and he comes back stuck in the gate
                                # with three hits left.
                                o.hp = 0
                                o.hops = 1
                                o.state = 6
                                o.phase = 180
                                o.hit_flash = 0
                                break
                            # Collapse, lie there, then leave the room.
                            o.state = 5
                            o.phase = 90
                            o.hit_flash = 0
                            pool.boss_alive = False
                            pool.boss_defeated = True
                            pool.events |= OBJECT_EVENT_BOSS_DEFEATED
                            _spawn_pickup(pool, ox, oy + 8.0)
                            break
                        if o.species == BELTH_SPECIES:
                            # The measured kill (rec_level_2 take) wipes every
                            # piece in the same frame -- no orphan pieces
                            # outlive the controller (docs/BELTH_68.md 8).
                            for slot in pool.slots:
                                if slot.active and slot.species == \
                                        BELTH_SPECIES and slot is not o:
                                    slot.active = False
                        o.active = False
                        pool.boss_killed_species = o.species
                        if o.species == 0x09:
                            # The take shows him breaking apart on the floor:
                            # hold the rubble pose for 1.5 s before freeing the
                            # slot. The gate is already open (boss_alive is
                            # cleared below), so this is only presentation.
                            o.active = True
                            o.state = 5
                            o.phase = 90
                            o.hit_flash = 0
                            pool.boss_alive = False
                            pool.boss_defeated = True
                            pool.events |= OBJECT_EVENT_BOSS_DEFEATED
                            break
                        if o.species == 0x86 and pool.boss_phase == 1:
                            # Phalanx's first form falls and the second rises
                            # from the pit: same head, stronger, and the exit
                            # stays shut until it dies too.
                            pool.boss_phase = 2
                            n = _alloc(pool)
                            if n is not None:
                                _reset_object(n)
                                n.active = True
                                n.type = OBJECT_BOSS
                                n.species = 0x8D
                                n.x_fx = o.x_fx
                                n.y_fx = o.y_fx + 40 * FX_ONE
                                n.origin_x_fx = n.x_fx
                                n.origin_y_fx = n.y_fx
                                n.hp = boss_hp(0x8D, 0)
                                n.max_hp = n.hp
                                n.substate = 1  # second form
                                pool.boss_alive = True
                                pool.events |= OBJECT_EVENT_BOSS_DEFEATED
                            break
                        if o.species == 0xA5:
                            # Arma does not die: he escapes after enough hits
                            # and leaves the Earth Crest behind (wiki). Keep
                            # the slot in the flee state until he is
                            # off-screen; the crest is granted by the
                            # area-clear path, like the other crests.
                            o.active = True
                            o.state = 24
                            o.phase = 90
                            o.hit_flash = 0
                            pool.boss_alive = False
                            pool.boss_defeated = True
                            pool.events |= OBJECT_EVENT_BOSS_DEFEATED
                            break
                        pool.boss_alive = False
                        pool.boss_defeated = True
                        pool.events |= OBJECT_EVENT_BOSS_DEFEATED
                        _spawn_pickup(pool, ox, oy + 8.0)
                    break
