"""Follow-up supplements: more comparison players for one cell, never a cohort (D023).

A supplement holds additional comparison candidates for exactly one cell (class,
ranking category and metric, faction, zone, partition and encounter), read from
the cell's saved leaderboard in unchanged order. It has no subject, cohort or
top_n, so `open_snapshot` refuses it and nothing renders it as a report. Its raw
evidence is proven by the same code as a v4 snapshot: `SupplementReader` is a
`V4Snapshot` whose fights come from the marker instead of a descriptor.

The marker pins the source archive, earlier supplements of the cell, the
follow-up register and the admission contract, and keeps separate counts:

- `budget.limit`: the most candidates whose deep acquisition may start;
- `budget.attempted`: candidates whose deep acquisition started, failed ones included;
- `budget.captured`: candidates with complete evidence in this archive;
- `budget.rows_examined` / `budget.rows_limit`: saved ranking rows read, in order.

`stop` says why capture ended. Admission recorded here is a capture-time
result; a consumer re-admits every candidate from these bytes. Ledger statuses
that refer to other archives (`retained-in-source`, `attempted-in-source`,
`attempted-in-chain`) are the capture's claims; the detector checks them
against those archives.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, ValidationError

from necropsy.analysis.evidence import Faction
from necropsy.analysis.roles import CLASS_NAMES, ranking_policy
from necropsy.raids import (
    DERIVED_TARGET_ZONES,
    DERIVED_VIEW_ZONES,
    ENCOUNTER_CONTEXT_PARTITIONS,
    ENCOUNTER_CONTEXT_ZONES,
    raid_for_zone,
)
from necropsy.rules import load_rules
from necropsy.snapshot.archive import EntryOrigin, VerifiedArchive
from necropsy.snapshot.model import SelectedFight, SnapshotDescriptor, SnapshotError
from necropsy.snapshot.v1 import _FACTIONS, GAME, MARKER, SUPPLEMENT_KIND, _Strict
from necropsy.snapshot.v1 import KIND as SNAPSHOT_KIND
from necropsy.snapshot.v1_writer import (
    LIVE_DESCRIPTION,
    WriteError,
    Written,
    build_members,
    safe_name,
    write_members,
)
from necropsy.snapshot.v2 import LiveProofsV2
from necropsy.snapshot.v4 import EncounterStreamV4, LiveSnapshotFileV4, LiveStreamV4, V4Snapshot
from necropsy.wcl.acquire import Acquisition, player_actor
from necropsy.wcl.cache import Cache, canonical_bytes
from necropsy.wcl.derive import CRITICAL_RULE, SOURCE_RULE

KIND = SUPPLEMENT_KIND
FORMAT_VERSION = 1
DESCRIPTION = (
    "Follow-up supplement: additional comparison candidates for one cell; no subject, "
    "no cohort. Capture-time admission only; re-admit every candidate from these bytes."
)

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_ELSEWHERE = ("retained-in-source", "attempted-in-source", "attempted-in-chain")
_HERE = ("attempted-here", "captured-here")


class SupplementError(SnapshotError):
    """A supplement is malformed, or its declarations disagree with its raw evidence."""


class Source(_Strict):
    archive_sha256: Sha256
    entries_sha256: Sha256
    register_sha256: Sha256
    chain: tuple[Sha256, ...] = ()
    """SHA-256 of every earlier supplement of the same cell, oldest first."""


class Contract(_Strict):
    freezer_sha256: Sha256
    page_validator_sha256: Sha256
    detector_sha256: Sha256
    min_same_faction: int = Field(gt=0)


class Cell(_Strict):
    zone_id: int = Field(gt=0)
    partition: int = Field(gt=0)
    class_id: int = Field(gt=0)
    category: str = Field(min_length=1)
    metric: Literal["dps", "hps"]
    faction: Literal["Alliance", "Horde"]
    encounter_id: int = Field(gt=0)


class LedgerRow(_Strict):
    """One examined row of the saved leaderboard (page number, 0-based index) and its fate."""

    page: int = Field(gt=0)
    row: int = Field(ge=0)
    name: str = Field(min_length=1)
    server: str | None
    status: Literal[
        "retained-in-source",
        "attempted-in-source",
        "attempted-in-chain",
        "attempted-here",
        "captured-here",
        "skipped",
    ]
    reason: str | None = None
    report: str | None = None
    fight: int | None = Field(default=None, gt=0)
    actor_id: int | None = Field(default=None, gt=0)


class Candidate(_Strict):
    name: str = Field(min_length=1)
    server: str = Field(min_length=1)
    report: str = Field(pattern=r"^[A-Za-z0-9]+$")
    fight: int = Field(gt=0)
    actor_id: int = Field(gt=0)
    admission: Literal["admitted", "refused"]
    reason: str | None
    leaderboard_member: str = Field(min_length=1)
    page: int = Field(gt=0)
    row: int = Field(ge=0)


class Budget(_Strict):
    limit: int = Field(gt=0)
    attempted: int = Field(ge=0)
    captured: int = Field(ge=0)
    rows_limit: int = Field(gt=0)
    rows_examined: int = Field(ge=0)


class Supplement(_Strict):
    """What a supplement declares besides its raw proofs."""

    source: Source
    contract: Contract
    cell: Cell
    ledger: tuple[LedgerRow, ...]
    budget: Budget
    candidates: tuple[Candidate, ...]
    stop: Literal["minimum-met", "limit", "rows-limit", "exhausted", "quota"]
    source_admitted: int = Field(ge=0)
    """Distinct admitted comparisons the source and chain held when capture began,
    as the capture counted them; a consumer recounts from bytes."""


class SupplementFile(LiveProofsV2, Supplement):
    kind: Literal["necropsy.live-supplement"]
    formatVersion: Literal[1]
    stream_format: Literal[2, 3, 4]
    """The live format the candidates' streams were captured in."""
    streams: tuple[LiveStreamV4, ...]
    encounter_streams: tuple[EncounterStreamV4, ...]


def _relationships(s: Supplement) -> None:
    """Every declared count, ledger row, candidate and stop must agree."""
    b, ledger = s.budget, s.ledger
    places = [(r.page, r.row) for r in ledger]
    if places != sorted(set(places)):
        raise SupplementError("ledger is not in unique saved ranking order")
    for r in ledger:
        if r.status == "skipped" and r.reason is None:
            raise SupplementError(f"ledger row {r.page}/{r.row} is skipped without a reason")
        if (r.status == "captured-here") != (r.actor_id is not None) or (
            r.status == "captured-here" and (r.report is None or r.fight is None)
        ):
            raise SupplementError(f"ledger row {r.page}/{r.row} names an actor it did not capture")
    here = [(r.name, r.server) for r in ledger if r.status in _HERE]
    elsewhere = {(r.name, r.server) for r in ledger if r.status in _ELSEWHERE}
    if len(set(here)) != len(here) or set(here) & elsewhere:
        raise SupplementError("ledger attempts a player twice")
    captured = [r for r in ledger if r.status == "captured-here"]
    if b.captured != len(captured) or b.captured != len(s.candidates):
        raise SupplementError("captured count disagrees with its candidates and ledger")
    if b.attempted != len(here) or not b.captured <= b.attempted <= b.limit:
        raise SupplementError("attempted count is outside its bounds")
    if b.rows_examined != len(ledger) or b.rows_examined > b.rows_limit:
        raise SupplementError("examined rows disagree with the ledger or its bound")
    players = {(c.name, c.server) for c in s.candidates}
    actors = {(c.report, c.fight, c.actor_id) for c in s.candidates}
    if len(players) != len(s.candidates) or len(actors) != len(s.candidates):
        raise SupplementError("a candidate is listed twice")
    if {(c.name, c.server, c.report, c.fight, c.actor_id, c.page, c.row) for c in s.candidates} != {
        (r.name, r.server, r.report, r.fight, r.actor_id, r.page, r.row) for r in captured
    }:
        raise SupplementError("candidates are not exactly the ledger's captured rows")
    for c in s.candidates:
        if (c.admission == "refused") != (c.reason is not None):
            raise SupplementError(f"candidate {c.name} has an inconsistent admission reason")
    admitted = sum(1 for c in s.candidates if c.admission == "admitted")
    if (s.stop == "minimum-met") != (s.source_admitted + admitted >= s.contract.min_same_faction):
        raise SupplementError("stop disagrees with the admitted count and minimum")
    if s.stop == "limit" and b.attempted != b.limit:
        raise SupplementError("stop limit without a spent attempt budget")
    if s.stop == "rows-limit" and b.rows_examined != b.rows_limit:
        raise SupplementError("stop rows-limit without spent ranking rows")
    chain = s.source.chain
    if s.source.archive_sha256 in chain or len(set(chain)) != len(chain):
        raise SupplementError("source chain repeats an archive")


class SupplementReader(V4Snapshot):
    """Every raw proof of a v4 snapshot, over a supplement's candidates only.

    The selected fights come from the marker; class and faction come from the
    cell. On top of the inherited proofs it requires the participants, the
    complete boss entries and the ledger's captured rows to be the same
    candidates one for one, and the ledger to be the saved leaderboard's rows in
    order.
    """

    def __init__(self, archive: VerifiedArchive) -> None:
        self._marker: SupplementFile | None = None
        super().__init__(archive)
        self._check_candidates()
        self._check_ranking_rows()
        if self.issues():
            raise SupplementError(f"unrecognised supplement content: {self.issues()[0]}")

    def supplement(self) -> Supplement:
        m = self._proofs()
        return Supplement(**{name: getattr(m, name) for name in Supplement.model_fields})

    def descriptor(self) -> SnapshotDescriptor:
        raise SupplementError("a supplement is not a snapshot; it has no subject or cohort")

    def _file(self) -> LiveSnapshotFileV4:
        raise SupplementError("a supplement has no subject or cohort")

    def _proofs(self) -> SupplementFile:
        if self._marker is None:
            marker = self._archive.read_json(MARKER) if MARKER in self._archive else None
            if not isinstance(marker, dict) or marker.get("kind") != KIND:
                raise SupplementError("not a supplement")
            try:
                self._marker = SupplementFile.model_validate_json(self._archive.read_bytes(MARKER))
            except ValidationError as error:
                raise SupplementError(f"{MARKER} is not a valid supplement: {error}") from None
        return self._marker

    def _selection(self) -> tuple[tuple[SelectedFight, ...], tuple[dict[str, Any], ...]]:
        m = self._proofs()
        _relationships(m)
        self._check_cell(m)
        self._check_reports(m)
        return self._selected_fights(m), ()

    def _cross_faction(self) -> bool:
        return False

    def _subject_name(self) -> str:
        raise SupplementError("a supplement holds no subject")

    def _class_name(self) -> str:
        return CLASS_NAMES[self._proofs().cell.class_id]

    def _faction(self) -> Faction:
        return _FACTIONS[self._proofs().cell.faction]

    def _check_cell(self, m: SupplementFile) -> None:
        """Zone, boss record, participants and stream format all describe the cell."""
        cell = m.cell
        if cell.class_id not in CLASS_NAMES:
            raise SupplementError("the supplement cell class is unsupported")
        try:
            policy = ranking_policy(cell.class_id, cell.category, cell.metric)
        except ValueError as error:
            raise SupplementError(str(error)) from None
        if (policy.category, policy.metric) != (cell.category, cell.metric):
            raise SupplementError("the supplement cell is not a canonical ranking policy")
        if (m.zone.id, m.zone.partition) != (cell.zone_id, cell.partition):
            raise SupplementError("the supplement zone is not its cell's")
        if (
            cell.zone_id not in ENCOUNTER_CONTEXT_ZONES
            or cell.partition not in ENCOUNTER_CONTEXT_PARTITIONS
        ):
            raise SupplementError("a supplement requires a supported encounter-context partition")
        names = {
            int(e["id"]): str(e["name"])
            for e in load_rules(GAME, f"zones/{raid_for_zone(cell.zone_id).slug}")["encounters"]
        }
        if len(m.bosses) != 1:
            raise SupplementError("a supplement covers exactly one encounter")
        boss = m.bosses[0]
        name = names.get(cell.encounter_id)
        if boss.get("encounter_id") != cell.encounter_id or boss.get("boss") != name:
            raise SupplementError("the supplement boss is not its cell's encounter")
        if any(boss.get(k) is not None for k in ("subject", "subject_pick", "cross_faction")):
            raise SupplementError("a supplement holds no subject or cross-faction entry")
        expected: dict[str, object] = {
            "class_name": policy.class_name,
            "spec": policy.category,
            "role": policy.role,
            "faction": cell.faction,
            "zone": cell.zone_id,
            "partition": cell.partition,
            "encounter": cell.encounter_id,
        }
        key = boss.get("key")
        if not isinstance(key, dict):
            raise SupplementError("the supplement boss has no ranking key")
        if "metric" in key:
            expected["metric"] = policy.metric
        for dimension, value in expected.items():
            found = key.get(dimension)
            if found != {"value": value, "status": "enforced"}:
                raise SupplementError(f"the supplement boss key {dimension} is not its cell's")
        for f in m.fights:
            for p in f.participants:
                if (p.kind, p.encounterID, p.boss, p.spec) != (
                    "top",
                    cell.encounter_id,
                    name,
                    policy.category,
                ):
                    raise SupplementError("a supplement fight lists a subject or another cell")
        rules = [s.derivation.rule for s in m.streams if s.derivation] + [
            s.derivation.rule for s in m.encounter_streams if s.derivation
        ]
        filtered = any(r in {SOURCE_RULE, CRITICAL_RULE} for r in rules)
        derived_target = cell.zone_id in DERIVED_TARGET_ZONES
        found_format = 4 if filtered or (rules and not derived_target) else 3 if rules else 2
        if found_format != m.stream_format:
            raise SupplementError("the stream format differs from the supplement's streams")
        if found_format == 4 and cell.zone_id not in DERIVED_VIEW_ZONES:
            raise SupplementError("derived projections are not supported for this raid")

    def _check_candidates(self) -> None:
        """Participants, complete boss entries and candidates are the same players."""
        m = self._proofs()
        listed = [
            (f.reportID, f.fightID, p.player, p.server) for f in m.fights for p in f.participants
        ]
        if len(set(listed)) != len(listed) or set(listed) != {
            (c.report, c.fight, c.name, c.server) for c in m.candidates
        }:
            raise SupplementError("the supplement participants are not exactly its candidates")
        for c in m.candidates:
            actor, _why = player_actor(self._bundle(c.report), c.name, c.server, self._class_name())
            if actor != c.actor_id:
                raise SupplementError(f"candidate {c.name} is not report actor {c.actor_id}")
        entries = m.bosses[0].get("cohort") or []
        if any(not isinstance(e, dict) or e.get("kind") != "cohort" for e in entries):
            raise SupplementError("a supplement boss entry is not a comparison entry")
        complete = [
            (e.get("player"), e.get("report"), e.get("fight"))
            for e in entries
            if e.get("status") == "complete"
        ]
        if len(set(complete)) != len(complete) or set(complete) != {
            (c.name, c.report, c.fight) for c in m.candidates
        }:
            raise SupplementError("the complete boss entries are not exactly its candidates")
        failed = sorted(str(e.get("player")) for e in entries if e.get("status") != "complete")
        if failed != sorted(r.name for r in m.ledger if r.status == "attempted-here"):
            raise SupplementError("the failed boss entries are not the ledger's attempted rows")

    def _check_ranking_rows(self) -> None:
        """The ledger is the saved leaderboard's rows in order; candidates are published rows."""
        m = self._proofs()
        member = f"leaderboards/{m.cell.encounter_id}_{safe_name(str(m.bosses[0]['boss']))}.json"
        boards = [n for n in self._names if n.startswith(("leaderboards/", "user_rankings/"))]
        document = dict(self.rankings()).get(member)
        if boards != [member] or document is None:
            raise SupplementError("a supplement holds exactly its cell's leaderboard")
        pages = sorted(document.get("pages") or [], key=lambda p: p["page"])
        if [p["page"] for p in pages] != list(range(1, len(pages) + 1)):
            raise SupplementError("the saved leaderboard is not pages 1..n once each")
        rows = [
            (p["page"], i, row)
            for p in pages
            for i, row in enumerate(p["characterRankings"].get("rankings") or [])
        ]
        if len(m.ledger) > len(rows):
            raise SupplementError("the ledger examines rows the saved leaderboard does not hold")
        for entry, (page, index, row) in zip(m.ledger, rows, strict=False):
            server = row.get("server") if isinstance(row, dict) else None
            report = row.get("report") if isinstance(row, dict) else None
            if (entry.page, entry.row, entry.name, entry.server) != (
                page,
                index,
                row.get("name") if isinstance(row, dict) else None,
                server.get("name") if isinstance(server, dict) else None,
            ) or (
                entry.report is not None
                and (
                    not isinstance(report, dict)
                    or (entry.report, entry.fight) != (report.get("code"), report.get("fightID"))
                )
            ):
                raise SupplementError(f"ledger row {entry.page}/{entry.row} is not the saved row")
        if m.stop == "exhausted" and (
            len(m.ledger) != len(rows)
            or pages[-1]["characterRankings"].get("hasMorePages") is not False
        ):
            raise SupplementError("stop exhausted while the saved leaderboard has more rows")
        if any(c.leaderboard_member != member for c in m.candidates):
            raise SupplementError("a candidate's published row is not in its cell's leaderboard")


def read_supplement(archive: VerifiedArchive) -> Supplement:
    """Strictly read one supplement: every raw proof, then its declarations."""
    return SupplementReader(archive).supplement()


def supplement_marker(base: dict[str, Any], supplement: Supplement) -> dict[str, Any]:
    """Turn the marker of a candidates-only live acquisition into the supplement marker."""
    if base.get("kind") != SNAPSHOT_KIND or base.get("formatVersion") not in (2, 3, 4):
        raise WriteError("a supplement needs an encounter-context live acquisition")
    bosses = base["bosses"]
    if len(bosses) != 1 or bosses[0].get("subject") is not None:
        raise WriteError("a supplement acquires exactly its cell's encounter and no subject")
    return {
        "kind": KIND,
        "formatVersion": FORMAT_VERSION,
        "stream_format": base["formatVersion"],
        **supplement.model_dump(mode="json"),
        "zone": base["zone"],
        "endpoint": base["endpoint"],
        "fights": base["fights"],
        "bosses": [{k: v for k, v in bosses[0].items() if k not in ("subject", "subject_pick")}],
        "streams": base["streams"],
        "encounter_streams": base["encounter_streams"],
        "report_sets": base["report_sets"],
        "limitations": [
            DESCRIPTION,
            *(line for line in base["limitations"] if line != LIVE_DESCRIPTION),
        ],
    }


def write_supplement(
    acquisition: Acquisition, store: Cache, out_dir: Path, stem: str, supplement: Supplement
) -> Written:
    """Publish `<stem>.zip`, `.entries` and `.sha256` for one supplement, or nothing."""

    def build() -> dict[str, tuple[bytes, EntryOrigin]]:
        members = build_members(acquisition, store)
        marker = supplement_marker(json.loads(members[MARKER][0]), supplement)
        members[MARKER] = (canonical_bytes(marker), members[MARKER][1])
        return members

    return write_members(out_dir, stem, build, read_supplement, "supplement")


__all__ = [
    "FORMAT_VERSION",
    "KIND",
    "Budget",
    "Candidate",
    "Cell",
    "Contract",
    "LedgerRow",
    "Source",
    "Supplement",
    "SupplementError",
    "SupplementReader",
    "read_supplement",
    "supplement_marker",
    "write_supplement",
]
