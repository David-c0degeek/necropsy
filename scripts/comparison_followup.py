"""List configuration and boss cells that need more valid comparison players.

A comparison is valid only when the existing ranking admission accepts it. That
is `freeze_dps_ranking.compute` (DPS or HPS mode) on the comparison's exact
published leaderboard row, so this detector and the freezer cannot drift apart. The
subject (kind `you`, or the same name on the same realm) never counts. Only
same-faction cohort entries whose faction the capture observed are comparisons;
the cross-faction ceiling never is, and an unobserved faction is unverified.
Each participant is resolved to its own report actor, so several selected
players in one fight are judged separately. Each cell keeps three separate counts: admitted,
refused (with the freezer's reason) and unverified, where no admission exists
yet. An unverified comparison is never counted as zero valid players.

At a boss with production ranking exclusions, the freezer runs with the exact
packaged exclusion list. A comparison is admitted only when its excluded damage
is exactly 0, so the ranked amount does not depend on that untested list; it is
marked exclusion-neutral (D025). Positive excluded damage, or an arithmetic
mismatch under the list, stays unverified. HPS rows are admitted by the
freezer's HPS mode (heal and absorbed on friendly recipients, no exclusions).

A cell needs follow-up when its admitted comparisons are fewer than the
packaged minimum (`live_cohort.min_same_faction`), whatever depth the archive
was captured at. Meeting the minimum never makes a cell complete.

Follow-up supplements (`--supplement`, D023) add comparisons to their source cell.
They are read strictly, must form one chain per cell in order, and their ledger
claims about the source and the chain are checked. Every candidate is
re-admitted here from the supplement's bytes; the capture's own verdict is never
counted. Without supplements the register is exactly as before.

Usage: uv run python scripts/comparison_followup.py ARCHIVE [ARCHIVE ...] --out FILE
    [--supplement SUPPLEMENT.zip ...]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from necropsy.analysis.class_catalog import CLASS_NAMES  # noqa: E402
from necropsy.analysis.roles import ranking_policy  # noqa: E402
from necropsy.raids import raid_for_zone  # noqa: E402
from necropsy.rules import load_rules  # noqa: E402
from necropsy.snapshot.archive import VerifiedArchive, load_entries_manifest  # noqa: E402
from necropsy.snapshot.supplement import read_supplement  # noqa: E402
from scripts import freeze_dps_ranking as dps  # noqa: E402

GAME = "classic_era"


def minimum() -> int:
    return int(load_rules(GAME, "benchmarks")["live_cohort"]["min_same_faction"])


def _exclusions(zone_id: int) -> dict[int, list[int]]:
    zone = load_rules(GAME, f"zones/{raid_for_zone(zone_id).slug}")
    return {
        int(e["id"]): [int(x["game_id"]) for x in e.get("ranking_exclusions") or ()]
        for e in zone["encounters"]
    }


def identity(name: str, realm: Any) -> tuple[str, Any]:
    """A comparison player's identity across archives: name and realm, never a rank."""
    return name.strip().casefold(), dps.realm_key(realm)


def source_identities(boss: dict[str, Any], board: dict[str, Any]) -> dict[tuple[str, Any], str]:
    """Identity -> `retained-in-source` or `attempted-in-source` for one boss record.

    Coverage entries carry no realm; it comes from the entry's saved leaderboard row.
    """
    realms = {
        (r["name"], r["report"]["code"], r["report"]["fightID"]): (r.get("server") or {}).get(
            "name"
        )
        for page in board["pages"]
        for r in page["characterRankings"]["rankings"]
        if isinstance(r.get("report"), dict)
    }
    known: dict[tuple[str, Any], str] = {}
    for e in boss.get("cohort") or ():
        where = (e["player"], e["report"], e["fight"])
        if where not in realms:
            raise ValueError(f"source entry {e['player']} has no saved leaderboard row")
        ident = identity(str(e["player"]), realms[where])
        if known.get(ident) != "retained-in-source":
            complete = e.get("status") == "complete"
            known[ident] = "retained-in-source" if complete else "attempted-in-source"
    return known


def classify(cell: dict[str, Any], admitted: set[tuple[str, Any]], judged: bool) -> None:
    """Set the distinct admitted count and the follow-up verdict of one cell."""
    floor = minimum()
    cell["admitted_distinct_players"] = len(admitted)
    cell["minimum"] = floor
    cell["needs_followup"] = len(admitted) < floor
    if not cell["needs_followup"]:
        cell["followup"] = None
        cell["reason"] = None
    elif not judged:
        # Nothing was judged: an admission is missing, not a comparison shortage.
        cell["followup"] = "admission-missing"
        cell["reason"] = "unverified: no admission available yet"
    else:
        cell["followup"] = "more-comparisons"
        cell["reason"] = f"{len(admitted)} admitted comparisons, fewer than {floor}"


def judge(
    archive: Path,
    digest: str,
    who: dict[str, Any],
    *,
    actor: int,
    cls: str,
    category: str | None,
    metric: str,
    role: str,
    encounter: int,
    board: tuple[str, dict[str, Any]],
    applied: list[int],
    work: Path,
) -> tuple[str, dict[str, Any]]:
    """(`admitted`, `refused` or `unverified`, entry) for one comparison's actor.

    The freezer runs on the comparison's unique published row in `board` (member
    name, document) with the exact production exclusion list `applied`.
    """
    name, document = board
    rows = [
        (page["page"], i)
        for page in document["pages"]
        for i, r in enumerate(page["characterRankings"]["rankings"])
        if (
            r["report"]["code"],
            r["report"]["fightID"],
            r["name"],
            (r.get("server") or {}).get("name"),  # hidden rows have none
            r["class"],
            r["spec"],
        )
        == (who["report"], who["fight"], who["player"], who["realm"], cls, category)
    ]
    if len(rows) != 1:
        return "refused", who | {"reason": "no unique matching published row"}
    spec = {
        "archive": archive.resolve().as_posix(),
        "sha256": digest,
        "report": who["report"],
        "fight": who["fight"],
        "actor": actor,
        "player": who["player"],
        "realm": who["realm"],
        "class": cls,
        "category": category,
        "role": role,
        "encounter": encounter,
        "excluded_game_ids": applied,
        "leaderboard_member": name,
        "page": rows[0][0],
        "row": rows[0][1],
    }
    try:
        result = dps.compute(spec, work, metric=metric)
    except dps.ArithmeticMismatch as error:
        if not applied:
            return "refused", who | {"reason": str(error)}
        # The mismatch depends on an untested exclusion list: no verdict (D025).
        return "unverified", who | {
            "reason": "arithmetic mismatch under the untested production exclusions",
            "applied_exclusions": applied,
        }
    except (ValueError, KeyError, TypeError) as error:
        return "refused", who | {"reason": str(error)}
    if not applied:
        return "admitted", who
    excluded = result["totals"]["excluded"]
    if excluded == 0:
        # Exclusion-neutral: the ranked amount is the same with or without the list.
        return "admitted", who | {"exclusion_neutral": True, "applied_exclusions": applied}
    return "unverified", who | {
        "reason": "production exclusions exercised and untested",
        "excluded_damage": excluded,
        "applied_exclusions": applied,
    }


def cells(archive: Path) -> list[dict[str, Any]]:
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    with zipfile.ZipFile(archive) as z:
        marker = json.loads(z.read("necropsy-snapshot.json"))
        boards = {
            int(n.split("/")[1].split("_")[0]): (n, json.loads(z.read(n)))
            for n in z.namelist()
            if n.startswith("leaderboards/") and n.endswith(".json")
        }
    subject = marker["subject"]
    cls = CLASS_NAMES[subject["class_id"]]
    category = subject.get("ranking_category")
    metric = subject.get("ranking_metric", "dps")
    policy = ranking_policy(subject["class_id"], category, metric)
    exclusions = _exclusions(marker["zone"]["id"])
    by_boss: dict[int, dict[str, Any]] = {}
    for boss in marker["bosses"]:
        by_boss[int(boss["encounter_id"])] = {
            "configuration": {
                "class": cls,
                "category": category,
                "metric": metric,
                "faction": subject["faction"],
            },
            "encounter_id": int(boss["encounter_id"]),
            "boss": boss["boss"],
            "archive": {"path": archive.as_posix(), "sha256": digest},
            "archive_depth": marker["top_n"],
            "admitted": [],
            "refused": [],
            "unverified": [],
        }
    # Same-faction cohort membership as the capture observed it, per boss. The
    # cross-faction ceiling is recorded separately and is never a comparison.
    cohort_faction = {
        (int(boss["encounter_id"]), c["report"], c["fight"], c["player"]): (c.get("verdict") or {})
        for boss in marker["bosses"]
        for c in boss.get("cohort") or ()
        if c.get("kind") == "cohort"
    }
    with zipfile.ZipFile(archive) as z:
        actors = {
            code: json.loads(z.read(f"reports/{code}/bundle.json"))["reportData"]["report"][
                "masterData"
            ]["actors"]
            for code in {f["reportID"] for f in marker["fights"]}
        }
    scratch = tempfile.TemporaryDirectory(prefix="followup-")
    work = Path(scratch.name)
    for fight in marker["fights"]:
        players = {
            s["actor_id"]
            for s in marker["streams"]
            if s["role"] == "player"
            and (s["report"], s["fight"]) == (fight["reportID"], fight["fightID"])
        }
        for participant in fight["participants"]:
            if participant["kind"] == "you" or (participant["player"], participant["server"]) == (
                subject["name"],
                subject["server"],
            ):
                continue  # the subject is never a comparison
            encounter = int(participant["encounterID"])
            cell = by_boss.get(encounter)
            if cell is None:
                continue
            who = {
                "report": fight["reportID"],
                "fight": fight["fightID"],
                "player": participant["player"],
                "realm": participant["server"],
            }
            verdict = cohort_faction.get(
                (encounter, fight["reportID"], fight["fightID"], participant["player"])
            )
            if verdict is None:
                continue  # not a same-faction cohort entry, e.g. the cross-faction ceiling
            if verdict.get("status") != "observed" or verdict.get("faction") is None:
                cell["unverified"].append(who | {"reason": "comparison faction not observed"})
                continue
            if verdict["faction"] != subject["faction"]:
                continue  # an observed other-faction player is never a comparison
            # A fight may hold several selected players; resolve this one's actor.
            matches = [
                a["id"]
                for a in actors[fight["reportID"]]
                if a.get("type") == "Player"
                and (a.get("name"), dps.realm_key(a.get("server")), a.get("subType"))
                == (participant["player"], dps.realm_key(participant["server"]), cls)
            ]
            if len(matches) != 1 or matches[0] not in players:
                cell["refused"].append(who | {"reason": "no unique selected player stream"})
                continue
            # Production exclusion lists name damage targets; healing takes none.
            verdict, judged = judge(
                archive,
                digest,
                who,
                actor=matches[0],
                cls=cls,
                category=category,
                metric=metric,
                role=policy.role,
                encounter=encounter,
                board=boards[encounter],
                applied=(exclusions.get(encounter) or []) if metric == "dps" else [],
                work=work,
            )
            cell[verdict].append(judged)
    scratch.cleanup()
    out = []
    for cell in by_boss.values():
        distinct = {(a["player"], a["realm"]) for a in cell["admitted"]}
        classify(
            cell,
            distinct,
            not (cell["unverified"] and not cell["admitted"] and not cell["refused"]),
        )
        out.append(cell)
    return sorted(out, key=lambda c: (c["configuration"]["class"], c["encounter_id"]))


def _strict_supplement(path: Path) -> tuple[str, Any, dict[str, Any]]:
    """SHA-256, strictly read declaration and saved leaderboard of one supplement."""
    entries = path.with_suffix(".entries")
    with VerifiedArchive(path, entries=load_entries_manifest(entries)) as archive:
        declared = read_supplement(archive)
        [member] = [n for n in archive.names() if n.startswith("leaderboards/")]
        board = archive.read_json(member)
    return hashlib.sha256(path.read_bytes()).hexdigest(), declared, board


def apply_supplements(found: list[dict[str, Any]], paths: list[Path]) -> None:
    """Recount the cells that have follow-up supplements, from the supplements' bytes.

    Each supplement must strictly read and belong to a cell built from one of the
    given source archives. The supplements of one cell must form one chain, each
    naming exactly the earlier ones in order. Ledger claims about the source and
    the chain are checked against them. Every candidate is re-admitted here with
    the current freezer, never taken from the capture's record. A player already
    in the source or the chain may not be a candidate again.
    """
    chains: dict[tuple[str, Any], list[tuple[Path, str, Any, dict[str, Any]]]] = {}
    for path in paths:
        digest, declared, board = _strict_supplement(path)
        key = (declared.source.archive_sha256, declared.cell)
        chains.setdefault(key, []).append((path, digest, declared, board))
    work = Path(tempfile.mkdtemp(prefix="followup-chain-"))
    try:
        for (source_sha, cell_decl), members in chains.items():
            cls = CLASS_NAMES[cell_decl.class_id]
            matches = [
                c
                for c in found
                if c["archive"]["sha256"] == source_sha
                and c["encounter_id"] == cell_decl.encounter_id
                and c["configuration"]
                == {
                    "class": cls,
                    "category": cell_decl.category,
                    "metric": cell_decl.metric,
                    "faction": cell_decl.faction,
                }
            ]
            if len(matches) != 1:
                raise ValueError("a supplement has no source cell among the given archives")
            cell = matches[0]
            members.sort(key=lambda m: len(m[2].source.chain))
            for i, (path, _digest, declared, _board) in enumerate(members):
                if declared.source.chain != tuple(m[1] for m in members[:i]):
                    raise ValueError(f"{path.name} does not continue its cell's chain in order")
            source = Path(cell["archive"]["path"])
            with zipfile.ZipFile(source) as z:
                marker = json.loads(z.read("necropsy-snapshot.json"))
                [name] = [
                    n
                    for n in z.namelist()
                    if n.startswith(f"leaderboards/{cell_decl.encounter_id}_")
                ]
                source_board = json.loads(z.read(name))
            [boss] = [b for b in marker["bosses"] if b["encounter_id"] == cell_decl.encounter_id]
            known = source_identities(boss, source_board)
            admitted = {(a["player"], a["realm"]) for a in cell["admitted"]}
            distinct = {identity(*a) for a in admitted}
            policy = ranking_policy(cell_decl.class_id, cell_decl.category, cell_decl.metric)
            applied = (
                (_exclusions(cell_decl.zone_id).get(cell_decl.encounter_id) or [])
                if cell_decl.metric == "dps"
                else []
            )
            here: set[tuple[str, Any]] = set()
            judged = bool(cell["admitted"] or cell["refused"])
            cell["supplements"] = []
            for path, digest, declared, board in members:
                for row in declared.ledger:
                    ident = identity(row.name, row.server)
                    claim = row.status
                    if claim in ("retained-in-source", "attempted-in-source"):
                        ok = known.get(ident) == claim
                    elif claim == "attempted-in-chain":
                        ok = ident in here
                    elif claim in ("attempted-here", "captured-here"):
                        ok = ident not in known and ident not in here
                    else:
                        ok = True
                    if not ok:
                        raise ValueError(
                            f"{path.name}: ledger claim {claim} for {row.name} is false"
                        )
                record: dict[str, Any] = {
                    "path": path.as_posix(),
                    "sha256": digest,
                    "admitted": [],
                    "refused": [],
                    "unverified": [],
                }
                for c in declared.candidates:
                    who = {
                        "report": c.report,
                        "fight": c.fight,
                        "player": c.name,
                        "realm": c.server,
                    }
                    verdict, entry = judge(
                        path,
                        digest,
                        who,
                        actor=c.actor_id,
                        cls=cls,
                        category=cell_decl.category,
                        metric=cell_decl.metric,
                        role=policy.role,
                        encounter=cell_decl.encounter_id,
                        board=(c.leaderboard_member, board),
                        applied=applied,
                        work=work,
                    )
                    record[verdict].append(entry | {"ledger": [c.page, c.row]})
                    judged = judged or verdict != "unverified"
                    if verdict == "admitted":
                        distinct.add(identity(c.name, c.server))
                for row in declared.ledger:
                    if row.status in ("attempted-here", "captured-here"):
                        here.add(identity(row.name, row.server))
                cell["supplements"].append(record)
            classify(cell, distinct, judged)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--supplement", type=Path, action="append", default=[], help="follow-up supplement"
    )
    args = parser.parse_args(argv)
    found = [cell for archive in args.archives for cell in cells(archive)]
    apply_supplements(found, args.supplement)
    register = {
        "kind": "Comparison follow-up register; conditional on admitted evidence only",
        "minimum": minimum(),
        "cells": found,
        "needs_followup": sum(1 for c in found if c["needs_followup"]),
        "limits": [
            "Meeting the minimum does not make a cell complete.",
            "Unverified comparisons are not counted as zero valid players.",
            "Archive paths are as given on the command line.",
        ],
    }
    text = json.dumps(register, indent=1, ensure_ascii=False) + "\n"
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"{register['needs_followup']} of {len(found)} cells need follow-up")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
