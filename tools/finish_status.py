#!/usr/bin/env python3
"""The finish-line scoreboard: gates G1-G7 of docs/FINISH_PLAN.md §3.

One command prints how much of the 1.0 is done, with numbers read from the
assets and the tools (never estimates), and writes the same snapshot to
`docs/FINISH_STATUS.md`.

What is measured here:
  * rooms       - audit_campaign.audit_room over every room_area*.json
  * objects     - unknown-species records, species still without handler
  * bosses      - the manual table below (one row per fight/variant); update it
                  when a fight changes state (its evidence lives in docs/)
  * music       - tools/audio/music_tracks.json vs the rendered manifest, and
                  the same pending-mapping count check_audio_assets.py prints
  * story/menus - the manual checklist below

Usage:
  python3 tools/finish_status.py
  python3 tools/finish_status.py --assets assets/generated --no-write
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ROOT))

import audit_campaign as audit  # noqa: E402
from dcpy import consts as C  # noqa: E402

# Species with a handler in dcpy/object.py that the extractor still types
# "unknown" (they are spawned by a species special-case in objects_init).
PORTED_BUT_UNKNOWN = {0x05, 0x1D, 0x61, 0x63, 0x68, 0x69, 0x6B, 0x6C, 0x73}

# One row per fight/variant.  status: ok | partial | generic | unported |
# placeholder.  Keep this table honest: it is the G4 line of the scoreboard.
BOSS_FIGHTS = [
    ("Somulo", "$33", "0", "ok", "guião medido"),
    ("Belth", "$68", "9", "ok", "máquina da ROM; falta arte"),
    ("Poço de Ovununu", "$69/$6B/$6C", "8", "ok", "falta arte e lock; sub 4 = tabela medida"),
    ("Arma 1", "$A5 f0", "3", "partial", "estados 16-22 + chooser"),
    ("Arma 2", "$A5 f2", "23", "partial", "estados 16-22 + chooser"),
    ("Arma 3", "$A5 f4", "36,67", "partial", "estados 16-22 + chooser"),
    ("Hippogriff 1", "$09 f0", "1,73", "partial", "AI manual; variantes não se distinguem"),
    ("Hippogriff 2", "$09 f2", "20", "partial", "AI manual"),
    ("Hippogriff 3", "$09 f4", "37", "partial", "AI manual"),
    ("Phalanx 1", "$86", "42,75", "partial", "AI manual; $88 em falta"),
    ("Phalanx 2", "$8D", "42,75", "partial", "AI manual"),
    ("Scula", "$7B/$7C/$7F", "13", "unported", "take stage3-scula; $7B tem record ROM na 13"),
    ("Flame Lord ($28)", "$28", "14/50/51/68", "unported", "takes stage3/stage3again; $58 (86) a confirmar"),
    ("Holothurion", "$6F", "52", "generic", ""),
    ("Ovnunu $16", "$16", "54", "generic", ""),
    ("Crawler", "$82", "68", "generic", ""),
    ("Flame Lord $58", "$58", "86", "generic", "boss_table a confirmar"),
    ("Dark Demon", "$BC", "90", "generic", ""),
    ("Grewon", "$13", "30/41/71", "placeholder", "3 registos unknown"),
]

# (item, done, note) — G6.
STORY = [
    ("Intro/coliseu encenada", False, "captura initial_cutscene existe"),
    ("Ending bad", True, ""),
    ("Ending normal", False, "sem take"),
    ("Ending good", False, "sem take"),
    ("Ending true", False, "sem take (Dark Demon)"),
    ("Falas de morte do Phalanx", False, "texto na ROM; take de encenação em falta"),
    ("Créditos", False, ""),
    ("NPCs/lojas revistos", False, "varredura por fazer"),
    ("Password retail", False, "timebox 2 sessões; codec nativo ok"),
]


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--assets", type=Path, default=ROOT / "assets" / "generated")
    ap.add_argument("--no-write", action="store_true",
                    help="do not rewrite docs/FINISH_STATUS.md")
    return ap.parse_args()


def collect(assets: Path) -> dict:
    paths = {a: assets / f"room_area{a}.json" for a in range(113)}
    rooms = [audit.audit_room(a, p) for a, p in paths.items() if p.is_file()]
    kinds = collections.Counter(r["kind"] for r in rooms)

    unknown_by_species: collections.Counter[int] = collections.Counter()
    typed_species: set[int] = set()
    all_species: set[int] = set()
    for p in paths.values():
        if not p.is_file():
            continue
        for o in json.loads(p.read_text()).get("objects", []):
            sp = int(o.get("species", 0))
            all_species.add(sp)
            if o.get("type") == "unknown":
                unknown_by_species[sp] += 1
            else:
                typed_species.add(sp)
    remaining = [sp for sp in unknown_by_species if sp not in PORTED_BUT_UNKNOWN]
    remaining_records = sum(unknown_by_species[sp] for sp in remaining)

    # Audio: defined tracks (music_tracks.json) vs rendered manifest, plus the
    # mapping entries that fall back to the synth loop (same rule as
    # check_audio_assets.check_mapping).
    tracks_doc = json.loads((TOOLS / "audio" / "music_tracks.json").read_text())
    defined = [t["name"] for t in tracks_doc["tracks"]]
    manifest_path = assets / "audio" / "music_manifest.json"
    have: set[str] = set()
    if manifest_path.is_file():
        have = {t["name"] for t in json.loads(manifest_path.read_text())
                .get("tracks", [])}
    missing_tracks = [n for n in defined if n not in have]
    pending_mappings: list[str] = []
    for area, track in sorted(C.AREA_MUSIC.items()):
        if 0 < track < C.MUSIC_TRACK_COUNT:
            stem = C.MUSIC_TRACK_NAMES[track]
            if stem not in have:
                pending_mappings.append(f"area {area}")
    for level, track in sorted(C.AREA_LEVEL_MUSIC.items()):
        if 0 < track < C.MUSIC_TRACK_COUNT:
            stem = C.MUSIC_TRACK_NAMES[track]
            if stem not in have:
                pending_mappings.append(f"level {level}")

    boss = collections.Counter(r[3] for r in BOSS_FIGHTS)
    story_done = sum(1 for _, done, _ in STORY if done)

    return {
        "rooms": rooms,
        "kinds": dict(kinds),
        "rooms_total": len(rooms),
        "with_bg2": sum(1 for r in rooms if r["bg2"]),
        "with_issues": sum(1 for r in rooms if r["issues"]),
        "low_collision": sum(1 for r in rooms if r["collision_pct"] < 8),
        "objects": sum(r["objects"] for r in rooms),
        "objects_unknown": sum(r["objects_unknown"] for r in rooms),
        "objects_stray": sum(r["objects_stray_placeholders"] for r in rooms),
        "species": len(all_species),
        "species_unknown": len(unknown_by_species),
        "species_typed": len(typed_species),
        "remaining_species": len(remaining),
        "remaining_records": remaining_records,
        "tracks_defined": len(defined),
        "tracks_have": len([n for n in defined if n in have]),
        "missing_tracks": missing_tracks,
        "pending_mappings": pending_mappings,
        "boss": boss,
        "boss_total": len(BOSS_FIGHTS),
        "story": STORY,
        "story_done": story_done,
        "full_route": (TOOLS / "check_full_route.py").is_file(),
    }


def render_markdown(d: dict, today: str) -> str:
    b = d["boss"]
    lines = [
        "# Placar do 1.0 — medido por `tools/finish_status.py`",
        "",
        f"*Snapshot de {today}. Os portões são os de `docs/FINISH_PLAN.md` §3; "
        "re-correr `python3 tools/finish_status.py` depois de cada sessão.*",
        "",
        "## Portões",
        "",
        "| portão | estado | números |",
        "|---|---|---|",
        f"| G1 regressão verde | {'OK' if not d['pending_mappings'] else 'PENDENTE'} | "
        f"áudio: {d['tracks_have']}/{d['tracks_defined']} faixas com WAV, "
        f"{len(d['pending_mappings'])} mappings pending |",
        f"| G2 mundo | PENDENTE | {d['rooms_total']} salas: {d['kinds'].get('playable', 0)} playable, "
        f"{d['kinds'].get('partial', 0)} partial; {d['with_issues']} com problemas; "
        f"{d['rooms_total'] - d['with_bg2']} sem BG2; {d['low_collision']} com colisão <8%; "
        f"{d['objects_stray']} objectos fora do mundo |",
        f"| G3 sem placeholders | PENDENTE | {d['objects_unknown']}/{d['objects']} registos unknown; "
        f"{d['species_unknown']} espécies com unknown ({d['remaining_species']} sem handler, "
        f"{d['species_unknown'] - d['remaining_species']} já portadas mas ainda em unknown); "
        f"{d['species_typed']}/{d['species']} espécies tipadas |",
        f"| G4 bosses fiéis | {b.get('ok', 0)}/{d['boss_total']} ok | "
        f"{b.get('partial', 0)} parciais, {b.get('generic', 0)} AI genérica, "
        f"{b.get('unported', 0)} sem handler, {b.get('placeholder', 0)} placeholder |",
        f"| G5 áudio do ROM | {d['tracks_have']}/{d['tracks_defined']} WAV | "
        f"faltam {len(d['missing_tracks'])}: {', '.join(d['missing_tracks']) or '—'} |",
        f"| G6 história e menus | {d['story_done']}/{len(d['story'])} | "
        "ver a lista abaixo |",
        f"| G7 rota real sem hooks | {'OK' if d['full_route'] else 'PENDENTE'} | "
        f"`tools/check_full_route.py` {'existe' if d['full_route'] else 'não existe'} |",
        "",
        "## G4 — bosses e lutas",
        "",
        "| luta | espécie | salas | estado | nota |",
        "|---|---|---|---|---|",
    ]
    for name, sp, rooms, st, note in BOSS_FIGHTS:
        lines.append(f"| {name} | `{sp}` | {rooms} | {st} | {note} |")
    lines += [
        "",
        "## G6 — história e menus",
        "",
        "| item | feito | nota |",
        "|---|---|---|",
    ]
    for name, done, note in STORY:
        lines.append(f"| {name} | {'sim' if done else 'não'} | {note} |")
    lines += [
        "",
        "## G5 — faixas em falta",
        "",
        ", ".join(f"`{n}`" for n in d["missing_tracks"]) or "—",
        "",
        f"Mappings que ainda caem no sintetizador ({len(d['pending_mappings'])}): "
        + ", ".join(d["pending_mappings"]),
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    args = parse_args()
    d = collect(args.assets)
    today = date.today().isoformat()
    md = render_markdown(d, today)
    print(md)
    if not args.no_write:
        out = ROOT / "docs" / "FINISH_STATUS.md"
        out.write_text(md)
        print(f"fim: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
