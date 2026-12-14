"""Register the Naxx actor sources and freeze their independent fact cases.

For every Naxx ranking policy cell this script:

1. takes the cell's actor source from the policy evidence
   (tests/golden/raids/{dps,hps}-ranking-naxx-*.json): the subject's own
   arithmetic-matched row when there is one, else the first matched row;
2. writes the cell's coverage record (status IN_PROGRESS) with that source,
   pinned to its archive, entries and a production provenance fixture;
3. freezes the source's actor facts (and, for HPS, recipient facts) by a
   direction-only raw enumeration: outgoing events from the actor's source
   pages only, incoming events from its target pages only. Only the standard
   library reads the archive; nothing from necropsy computes a value.
   `scripts/check_raid_facts.py` then recomputes every case from the
   maximum-multiplicity union of both directions, an independent method.

Check mode (default) rebuilds everything and fails if the committed files
differ. `--write` writes them.

    uv run python tasks/naxx-completion/research/naxx-batch-20261214/build.py [--write]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[4]
RAIDS = ROOT / "tests/golden/raids"
COVERAGE = RAIDS / "coverage.json"
FACTS = RAIDS / "facts.json"
HEALING = RAIDS / "healing-facts.json"
PROVENANCE = RAIDS / "naxx-production-provenance.json"
MEASUREMENT = RAIDS / "naxx-v2-provenance.json"
INTAKES = [
    ROOT / "tasks/naxx-completion/research/production-intake-20261031/receipt.json",
    ROOT / "tasks/naxx-completion/research/production-intake-20261111/receipt.json",
]
ZONE = ROOT / "src/necropsy/rules/classic_era/zones/naxxramas.yaml"
CLASS_SLUGS = {
    2: "druid",
    3: "hunter",
    4: "mage",
    6: "paladin",
    7: "priest",
    8: "rogue",
    9: "shaman",
    10: "warlock",
    11: "warrior",
}
REVIEW_BASIS = (
    "Direction-only raw enumeration (outgoing from the actor's source pages, incoming "
    "from its target pages), standard library only; check_raid_facts.py recomputes it "
    "from the maximum-multiplicity union of both directions. No analyzer, normalizer "
    "or metric code produced these values."
)
HEALING_BASIS = (
    "Source-direction raw enumeration of the actor's heal and absorbed events, grouped "
    "by the fight's friendly player/pet roster and the boss NPCs named by "
    "boss_game_ids in naxxramas.yaml. No analyzer, normalizer or production healing "
    "helper produced these values."
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path, base: Path = ROOT) -> str:
    return path.resolve().relative_to(base.resolve()).as_posix()


class Archive:
    def __init__(self, path: Path) -> None:
        self.zip = zipfile.ZipFile(path)
        self.names = set(self.zip.namelist())

    def json(self, name: str) -> Any:
        return json.loads(self.zip.read(name))

    def pages(self, folder: str, direction: str, start: int, end: int) -> list[dict[str, Any]]:
        names = sorted(n for n in self.names if n.startswith(f"{folder}/{direction}_"))
        if not names or names != [
            f"{folder}/{direction}_{i:03d}.json" for i in range(1, len(names) + 1)
        ]:
            raise ValueError(f"{folder}: {direction} pages missing or non-contiguous")
        events: list[dict[str, Any]] = []
        for index, name in enumerate(names):
            page = self.json(name)
            events.extend(page["data"])
            last = page["nextPageTimestamp"] is None
            if last != (index == len(names) - 1):
                raise ValueError(f"{folder}: {direction} pages do not end exactly once")
        for e in events:
            if not start <= e["timestamp"] <= end:
                raise ValueError(f"{folder}: event outside the fight")
        return events

    def actor_folder(self, report: str, fight: int, actor: int) -> str:
        prefix = f"events/{report}/fight_{fight}/player_{actor}_"
        folders = {
            n.rsplit("/", 1)[0] for n in self.names if n.startswith(prefix) and "/source_" in n
        }
        if len(folders) != 1:
            raise ValueError(f"{prefix}: one actor folder expected")
        return folders.pop()


def amount(event: dict[str, Any]) -> int | float:
    value = event.get("amount")
    if (
        not isinstance(value, int | float)
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError("raw amount missing or invalid")
    return value


def actor_facts(a: Archive, report: str, fight: int, actor: int) -> dict[str, Any]:
    bundle = a.json(f"reports/{report}/bundle.json")["reportData"]["report"]
    [f] = [f for f in bundle["fights"] if f["id"] == fight]
    [me] = [x for x in bundle["masterData"]["actors"] if x["id"] == actor]
    folder = a.actor_folder(report, fight, actor)
    outgoing = [
        e
        for e in a.pages(folder, "source", f["startTime"], f["endTime"])
        if e.get("sourceID") == actor
    ]
    incoming = [
        e
        for e in a.pages(folder, "target", f["startTime"], f["endTime"])
        if e.get("targetID") == actor
    ]
    totals = {"damage": 0, "effective_healing": 0, "absorbed_amount": 0, "incoming_damage": 0}
    casts: dict[str, list[int]] = defaultdict(list)
    targets: dict[str, int | float] = defaultdict(int)
    for e in outgoing:
        ability = e.get("abilityGameID")
        if e["type"] == "damage":
            totals["damage"] += amount(e)
            targets[str(e.get("targetID"))] += amount(e)
        elif e["type"] == "heal":
            totals["effective_healing"] += amount(e)
        elif e["type"] == "absorbed":
            totals["absorbed_amount"] += amount(e)
        elif e["type"] == "cast":
            casts[str(ability)].append(e["timestamp"] - f["startTime"])
    for e in incoming:
        if e["type"] == "damage":
            totals["incoming_damage"] += amount(e)
    catalog = {x["id"]: x for x in bundle["masterData"]["actors"]}
    return {
        "encounter_id": f["encounterID"],
        "revision": bundle["revision"],
        "duration_ms": f["endTime"] - f["startTime"],
        "actor_class": me["subType"],
        "actor_game_id": me.get("gameID"),
        "totals": totals,
        "casts_ms": {k: sorted(v) for k, v in sorted(casts.items())},
        "damage_by_actor": dict(sorted(targets.items())),
        "target_game_ids": {
            k: catalog[int(k)].get("gameID")
            for k in sorted(targets)
            if k.lstrip("-").isdigit() and int(k) in catalog
        },
        "pet_ownership": {
            str(p["id"]): {
                "game_id": p.get("gameID"),
                "fight_owner": p.get("petOwner"),
                "master_owner": catalog.get(p["id"], {}).get("petOwner"),
            }
            for p in f.get("friendlyPets") or []
        },
    }


def healing_facts(
    a: Archive, report: str, fight: int, actor: int, boss_ids: list[int]
) -> dict[str, Any]:
    bundle = a.json(f"reports/{report}/bundle.json")["reportData"]["report"]
    [f] = [f for f in bundle["fights"] if f["id"] == fight]
    friends = {
        actor,
        *(f.get("friendlyPlayers") or []),
        *(p["id"] for p in f.get("friendlyPets") or []),
    }
    bosses = {n["id"] for n in f["enemyNPCs"] if n.get("gameID") in boss_ids}
    folder = a.actor_folder(report, fight, actor)
    totals: dict[str, int | float] = defaultdict(int)
    uncertain = set()
    for e in a.pages(folder, "source", f["startTime"], f["endTime"]):
        if e.get("sourceID") != actor or e["type"] not in ("heal", "absorbed"):
            continue
        kind = "healing" if e["type"] == "heal" else "absorption"
        target = e.get("targetID")
        group = "friendly" if target in friends else "boss" if target in bosses else "unclassified"
        totals[f"{group}_{kind}"] += amount(e)
        totals[f"raw_{kind}"] += amount(e)
        if group == "unclassified":
            uncertain.add(kind)
    result: dict[str, Any] = {}
    for kind in ("healing", "absorption"):
        for group in ("friendly", "boss", "unclassified", "raw"):
            key = f"{group}_{kind}"
            result[key] = (
                None if kind in uncertain and group in ("friendly", "boss") else totals[key]
            )
    result["friendly_healing_and_absorption"] = (
        None if uncertain else totals["friendly_healing"] + totals["friendly_absorption"]
    )
    result["duration_ms"] = f["endTime"] - f["startTime"]
    return result


def roster_has(a: Archive, row: dict[str, Any], boss_ids: list[int]) -> bool:
    bundle = a.json(f"reports/{row['report']}/bundle.json")["reportData"]["report"]
    [f] = [f for f in bundle["fights"] if f["id"] == row["fight"]]
    return set(boss_ids) <= {n.get("gameID") for n in f.get("enemyNPCs") or []}


def fixtures() -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Production provenance fixtures, and the fixture label of every known archive."""
    labels = {f["sha256"]: f["label"] for f in json.loads(MEASUREMENT.read_bytes())["fixtures"]}
    rows = []
    for intake in INTAKES:
        receipt = json.loads(intake.read_bytes())
        for item in receipt["archives"]:
            stamp = re.search(r"-(\d{8})T\d{6}\.zip$", item["archive"])
            assert stamp, item["archive"]
            label = f"naxx-production-{item['entry'].removeprefix('naxxramas-')}"
            labels[item["sha256"]] = label
            rows.append(
                {
                    "label": label,
                    "queue_entry": item["entry"],
                    "subject_id": item["subject"]["id"],
                    "partition": 1,
                    "archive": item["archive"],
                    "sha256": item["sha256"],
                    "entries_sha256": item["entries_sha256"],
                    "captured_date": f"{stamp[1][:4]}-{stamp[1][4:6]}-{stamp[1][6:]}",
                    "format": item["format"],
                    "queue_sha256": receipt["queue_sha256"],
                    "intake": rel(intake),
                    "note": (
                        "Production capture taken in by the intake named here. Reusable "
                        "actor evidence, not domain or cell acceptance."
                    ),
                }
            )
    return sorted(rows, key=lambda r: r["label"]), labels


def build() -> dict[Path, Any]:
    zone = yaml.safe_load(ZONE.read_text(encoding="utf-8"))
    boss_ids = {e["id"]: e["boss_game_ids"] for e in zone["encounters"]}
    rows, labels = fixtures()
    provenance = {
        "site": "vanilla.warcraftlogs.com",
        "endpoint": "user",
        "visibility": "public",
        "fixtures": rows,
    }
    provenance_text = json.dumps(provenance, indent=2, ensure_ascii=False) + "\n"
    provenance_sha = hashlib.sha256(provenance_text.encode()).hexdigest()
    coverage = json.loads(COVERAGE.read_bytes())
    facts = json.loads(FACTS.read_bytes())
    healing = json.loads(HEALING.read_bytes())
    facts["cases"] = [c for c in facts["cases"] if not c["id"].startswith("naxx-")]
    healing["cases"] = [c for c in healing["cases"] if not c["id"].startswith("healing-naxx-")]
    records = {r["cell_id"]: r for r in coverage["records"]}
    opened: dict[str, Archive] = {}
    for policy in zone["ranking_metric_policies"]:
        scope = policy["scope"]
        if "evidence" not in policy:
            continue
        evidence = json.loads((ROOT / policy["evidence"]).read_bytes())
        archive_path = ROOT / evidence["archive"]["path"]
        a = opened.setdefault(str(archive_path), Archive(archive_path))
        matched = [r for r in evidence["rows"] if r["status"] == "arithmetic-match"]
        if scope["metric"] == "hps":
            # Recipient facts need every boss NPC in the fight's own roster.
            matched = [r for r in matched if roster_has(a, r, boss_ids[scope["encounter_id"]])]
        if not matched:
            continue
        row = next((r for r in matched if r["kind"] == "subject"), matched[0])
        digest = evidence["archive"]["sha256"]
        entries_path = archive_path.with_suffix(".entries")
        label = labels[digest]
        source_file = MEASUREMENT if label == "naxx-balance-v2-measurement" else PROVENANCE
        source_sha = sha256(MEASUREMENT) if source_file == MEASUREMENT else provenance_sha
        cell = "/".join(
            str(x)
            for x in (
                "naxxramas",
                scope["encounter_id"],
                scope["class_id"],
                scope["category"],
                scope["metric"],
                scope["faction"],
            )
        )
        record = records.get(cell, {"cell_id": cell, "status": "TODO", "references": {}})
        previous = record.get("real_actor_source")
        source = {
            "archive": {
                "path": rel(archive_path),
                "sha256": digest,
                "locator": "necropsy-snapshot.json",
            },
            "entries": {
                "path": rel(entries_path),
                "sha256": sha256(entries_path),
                "locator": "all members",
            },
            "provenance": {"path": rel(source_file), "sha256": source_sha, "locator": label},
            "report": row["report"],
            "fight": row["fight"],
            "actor": row["actor"],
            "partition": 1,
        }
        if record.get("status") != "COMPLETE":
            record["status"] = "IN_PROGRESS"
            if previous != source:
                record["real_actor_source"] = source
                record["note"] = (
                    "Actor source from the ranking policy evidence "
                    f"({row['kind']} {row['player']}, "
                    "arithmetic match). Independent facts are frozen; sourced content, receipt and "
                    "batch decide COMPLETE."
                )
        records[cell] = record
        case_id = "-".join(
            str(part).lower()
            for part in (
                "naxx",
                scope["encounter_id"],
                CLASS_SLUGS[scope["class_id"]],
                scope["category"],
                scope["metric"],
                scope["faction"],
            )
        )
        base = {
            "archive": rel(archive_path, RAIDS),
            "entries": rel(entries_path, RAIDS),
            "sha256": digest,
            "report": row["report"],
            "fight": row["fight"],
            "actor": row["actor"],
            "player": row["player"],
            "fixture": label,
        }
        facts["cases"].append(
            base
            | {
                "id": case_id,
                "review_basis": REVIEW_BASIS,
                "expected": actor_facts(a, row["report"], row["fight"], row["actor"]),
            }
        )
        if scope["metric"] == "hps":
            ids = boss_ids[scope["encounter_id"]]
            healing["cases"].append(
                base
                | {
                    "id": f"healing-{case_id}",
                    "actor_case": case_id,
                    "boss_game_ids": ids,
                    "review_basis": HEALING_BASIS,
                    "expected": healing_facts(a, row["report"], row["fight"], row["actor"], ids),
                }
            )
    # Older records pin a whole fact register by SHA-256. The cases they name are
    # unchanged here, so they follow the register's new bytes.
    pinned = {
        rel(path): hashlib.sha256(render(value).encode()).hexdigest()
        for path, value in ((FACTS, facts), (HEALING, healing))
    }
    for record in records.values():
        for refs in (record.get("references") or {}).values():
            for ref in refs:
                if ref.get("path") in pinned:
                    ref["sha256"] = pinned[ref["path"]]
    coverage["records"] = sorted(records.values(), key=lambda r: r["cell_id"])
    return {PROVENANCE: provenance_text, COVERAGE: coverage, FACTS: facts, HEALING: healing}


def render(value: Any) -> str:
    return (
        value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    built = build()
    stale = [
        p for p, v in built.items() if not p.is_file() or p.read_text(encoding="utf-8") != render(v)
    ]
    if args.write:
        for path, value in built.items():
            path.write_text(render(value), encoding="utf-8", newline="\n")
        print(f"wrote {len(built)} files")
        return 0
    print("stale: " + ", ".join(rel(p) for p in stale) if stale else "up to date")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
