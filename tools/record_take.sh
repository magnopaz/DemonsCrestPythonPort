#!/usr/bin/env bash
# Record a replayable input take from the Demon's Crest recompilation.
#
# Starts the game with SNESREC_AUTORECORD=1, so the take begins at boot and
# Alt+R (or closing the window) ends it.  By default only input_log.jsonl is
# written; --frames also dumps one BMP per frame (~3.9 GB for a long take).
# After the game exits the script normalizes the log to replay.jsonl and prints
# the trace_stage command for it.
#
# Usage:
#   tools/record_take.sh [options] [-- extra game args]
#
# Options:
#   -n, --name NAME       label the take: <captures>/NAME/rec_<timestamp>
#   -d, --record-dir DIR  base recordings directory
#                         (default: $RECOMP_DIR/build-trace/captures)
#   -f, --frames          also write one BMP per frame (large)
#   -e, --exe PATH        recomp binary
#   -r, --rom PATH        ROM image
#   -u, --run-dir DIR     working directory for the game
#                         (default: the binary's directory)
#       --no-normalize    keep input_log.jsonl as the only log
#   -h, --help            this text
#
# Environment defaults:
#   RECOMP_DIR, RECOMP_BIN, ROM, SNESREC_RECORD_DIR
#
# Examples:
#   tools/record_take.sh --name stage1_trace
#   tools/record_take.sh -n boss_test -- --script scripts/routes/gameplay.script
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RECOMP_DIR="${RECOMP_DIR:-$ROOT/../DemonsCrestSNESRecomp}"
# Keep the apostrophe/parentheses out of a ${VAR:-default}: bash mis-parses it.
DEFAULT_ROM="$ROOT/../roms/Demon's Crest (USA).sfc"
ROM="${ROM:-$DEFAULT_ROM}"
BIN="${RECOMP_BIN:-$RECOMP_DIR/build-trace/DemonsCrestSNESRecomp}"
BASE="${SNESREC_RECORD_DIR:-$RECOMP_DIR/build-trace/captures}"
NAME=""
FRAMES=0
NORMALIZE=1
RUN_DIR=""
EXTRA=()

usage() {
  sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'
}

die() {
  echo "record: $*" >&2
  exit 1
}

while [ $# -gt 0 ]; do
  case "$1" in
    -n|--name)        [ $# -ge 2 ] || die "$1 needs a value"; NAME="$2"; shift 2 ;;
    -d|--record-dir)  [ $# -ge 2 ] || die "$1 needs a value"; BASE="$2"; shift 2 ;;
    -e|--exe)         [ $# -ge 2 ] || die "$1 needs a value"; BIN="$2"; shift 2 ;;
    -r|--rom)         [ $# -ge 2 ] || die "$1 needs a value"; ROM="$2"; shift 2 ;;
    -u|--run-dir)     [ $# -ge 2 ] || die "$1 needs a value"; RUN_DIR="$2"; shift 2 ;;
    -f|--frames)      FRAMES=1; shift ;;
    --no-normalize)   NORMALIZE=0; shift ;;
    -h|--help)        usage; exit 0 ;;
    --)               shift; EXTRA+=("$@"); break ;;
    -*)               die "unknown option: $1 (see --help)" ;;
    *)                EXTRA+=("$1"); shift ;;
  esac
done

if [ -n "$NAME" ]; then
  case "$NAME" in
    *[!A-Za-z0-9._-]*|.*) die "invalid --name '$NAME' (use letters, digits, . _ -)" ;;
  esac
  BASE="$BASE/$NAME"
fi

[ -x "$BIN" ] || die "missing recomp binary: $BIN (set RECOMP_BIN or build build-trace)"
[ -f "$ROM" ] || die "missing ROM: $ROM (set ROM)"
mkdir -p "$BASE"
BASE="$(cd "$BASE" && pwd)"

if [ -z "$RUN_DIR" ]; then
  RUN_DIR="$(cd "$(dirname "$BIN")" && pwd)"
fi

# Snapshot existing takes so the summary names the new one, even when two
# recordings start in the same second.
BEFORE="$(mktemp)"
trap 'rm -f "$BEFORE"' EXIT
find "$BASE" -mindepth 1 -maxdepth 1 -type d -name 'rec_*' -printf '%f\n' \
  2>/dev/null | sort >"$BEFORE" || true

ENV_ARGS=(SNESREC_AUTORECORD=1 "SNESREC_RECORD_DIR=$BASE")
if [ "$FRAMES" -eq 0 ]; then
  ENV_ARGS+=(SNESREC_INPUT_ONLY=1)
fi

echo "record: base   $BASE"
echo "record: binary $BIN"
echo "record: rom    $ROM"
if [ "$FRAMES" -eq 1 ]; then
  echo "record: frames ON (one BMP per frame; takes get large)"
else
  echo "record: frames off (input log only)"
fi
echo "record: Alt+R stops the take; closing the window also works"
echo

STATUS=0
(
  cd "$RUN_DIR"
  env "${ENV_ARGS[@]}" "$BIN" "$ROM" "${EXTRA[@]}"
) || STATUS=$?

AFTER="$(mktemp)"
trap 'rm -f "$BEFORE" "$AFTER"' EXIT
find "$BASE" -mindepth 1 -maxdepth 1 -type d -name 'rec_*' -printf '%f\n' \
  2>/dev/null | sort >"$AFTER" || true
NEW="$(comm -13 "$BEFORE" "$AFTER" | tail -n 1 || true)"
if [ -z "$NEW" ]; then
  # The game may have exited before the recorder started (bad ROM, window
  # closed instantly).  Fall back to the newest take, if any.
  NEW="$(find "$BASE" -mindepth 1 -maxdepth 1 -type d -name 'rec_*' \
           -printf '%T@ %f\n' 2>/dev/null | sort -n | tail -n 1 | cut -d' ' -f2- || true)"
fi

echo
if [ -z "$NEW" ]; then
  echo "record: no take was created under $BASE" >&2
  echo "record: the game exited with status $STATUS before recording started" >&2
  [ "$STATUS" -ne 0 ] || STATUS=1
  exit "$STATUS"
fi

TAKE="$BASE/$NEW"
LOG="$TAKE/input_log.jsonl"
echo "record: take   $TAKE"
if [ -f "$LOG" ]; then
  LINES="$(wc -l <"$LOG")"
  echo "record: log    $LOG ($LINES samples)"
  if [ "$LINES" -gt 0 ]; then
    echo "record: first  $(head -n 1 "$LOG")"
    echo "record: last   $(tail -n 1 "$LOG")"
  else
    echo "record: WARNING: empty log; the recorder may not have reached a frame" >&2
  fi
  if [ "$FRAMES" -eq 1 ] && [ -d "$TAKE/frames" ]; then
    echo "record: frames $(find "$TAKE/frames" -type f | wc -l) BMPs, $(du -sh "$TAKE/frames" | cut -f1)"
  fi
else
  echo "record: WARNING: no input_log.jsonl in the take" >&2
fi

if [ "$NORMALIZE" -eq 1 ] && [ -f "$LOG" ]; then
  PY="$ROOT/.venv/bin/python"
  [ -x "$PY" ] || PY="$(command -v python3 || true)"
  if [ -n "$PY" ]; then
    if "$PY" "$ROOT/tools/oracle/normalize_input_log.py" "$TAKE" \
         -o "$TAKE/replay.jsonl"; then
      echo "record: replay $TAKE/replay.jsonl"
    else
      echo "record: WARNING: could not normalize the log" >&2
    fi
  else
    echo "record: python3 not found; raw log is still replayable on a current binary" >&2
  fi
fi

echo
echo "replay:"
echo "  cd \"$ROOT\""
echo "  .venv/bin/python tools/oracle/trace_stage.py replay \"$TAKE\" --step 20 --objects"
exit "$STATUS"
