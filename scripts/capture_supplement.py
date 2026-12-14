"""Capture a follow-up supplement for one ranking cell (D023).

The follow-up register names the cells with fewer admitted comparison players
than the packaged minimum. For one such cell this script, in order:

1. refuses before any request unless the register still says the cell needs more
   comparisons, the source archive matches the register's pin and every earlier
   supplement of the cell (`--chain`) strictly reads with the same cell, source,
   register and chain order;
2. walks the cell's leaderboard in rank order. Players already in the source or
   the chain are recognised by name and realm, never by an old position. Every
   other same-faction row is captured through the normal acquisition path,
   finalized, and admitted by the DPS/HPS freezer on its exact published row;
3. stops when the source, the chain and this capture together reach the minimum
   (`minimum-met`, exit 0), at `--limit` started captures, at `--rows-limit`
   examined rows, or when the leaderboard ends (`exhausted`); those three exit 4.

A refusal exits 1. A points or rate stop keeps a checkpoint in
`OUT/.necropsy-supplement` (saved leaderboard pages, decided rows and the
reserved capture slot) and exits 3;
`--resume` continues it without charging a slot twice. A report revision
change under a captured candidate refuses the run. Nothing is published until
the final supplement reads back strictly and every candidate's admission is
reproduced from the published bytes.

The admission freezer is a repository script, independent of the analyzer, so
this orchestrator is one too.

`--source` reads the source archive from another path than the register's (the
capture server keeps it under its own output tree); its SHA-256 must still equal
the register's pin. `--outcome-json` writes the capture runner's outcome receipt.

Usage: uv run python scripts/capture_supplement.py REGISTER --class C --spec S
    --metric dps --faction F --encounter ID --limit N --rows-limit M
    --cache DIR --out DIR [--chain SUPPLEMENT.zip ...] [--source ARCHIVE]
    [--outcome-json PATH] [--endpoint user] [--resume]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from necropsy.analysis.class_catalog import CLASS_NAMES  # noqa: E402
from necropsy.analysis.evidence import Faction  # noqa: E402
from necropsy.analysis.roles import ranking_policy  # noqa: E402
from necropsy.raids import (  # noqa: E402
    DERIVED_TARGET_ZONES,
    DERIVED_VIEW_ZONES,
    ENCOUNTER_CONTEXT_PARTITIONS,
    ENCOUNTER_CONTEXT_ZONES,
)
from necropsy.snapshot.archive import VerifiedArchive, load_entries_manifest  # noqa: E402
from necropsy.snapshot.supplement import (  # noqa: E402
    Budget,
    Candidate,
    Cell,
    Contract,
    LedgerRow,
    Source,
    Supplement,
    read_supplement,
    write_supplement,
)
from necropsy.snapshot.v1 import MARKER  # noqa: E402
from necropsy.snapshot.v1_writer import Written, safe_name  # noqa: E402
from necropsy.wcl.acquire import (  # noqa: E402
    Acquisition,
    BossAcquisition,
    Entry,
    MixedRevision,
    Run,
    RunStopped,
    boss_coverage,
    finalize_reports,
)
from necropsy.wcl.analyze import plain_dir  # noqa: E402
from necropsy.wcl.cache import Cache  # noqa: E402
from necropsy.wcl.checkpoint import Journal  # noqa: E402
from necropsy.wcl.client import (  # noqa: E402
    BudgetExceeded,
    InvalidResponse,
    PermissionDenied,
    RateLimited,
    WclClient,
    pages,
)
from necropsy.wcl.cohort import (  # noqa: E402
    Selection,
    cohort_key,
    fetch_page,
    is_subject,
    key_mismatch,
    page_items,
    row_candidate,
)
from necropsy.wcl.context import CharacterContext, Field, Partition  # noqa: E402
from necropsy.wcl.fetch import ReportInaccessible  # noqa: E402
from necropsy.wcl.sites import VANILLA, Site  # noqa: E402
from scripts import comparison_followup as followup  # noqa: E402
from scripts import fact_freeze  # noqa: E402
from scripts import freeze_dps_ranking as dps  # noqa: E402

STATE = ".necropsy-supplement"
QUOTA_EXIT = 3
LIMIT_EXIT = 4
_STOPS = (BudgetExceeded, PermissionDenied, RateLimited, RunStopped)
_HERE = ("attempted-here", "captured-here")


class Refused(Exception):
    """The run is refused; nothing is published."""


class QuotaStop(Exception):
    """Points or rate limits stopped the run; the checkpoint resumes it."""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class Plan:
    """Everything the walk needs, fixed before any request."""

    register_sha256: str
    cell: Cell
    boss: str
    source: Source
    contract: Contract
    known: dict[tuple[str, Any], str]
    """Identity -> `retained-in-source`, `attempted-in-source` or `attempted-in-chain`."""
    source_admitted: int
    context: CharacterContext
    applied: list[int]
    """Production exclusion game ids the freezer applies at this boss (DPS only)."""


def _read_archive(path: Path) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    """SHA-256 of the archive and its entries sidecar, its marker and its leaderboards."""
    entries = path.with_suffix(".entries")
    if not entries.is_file():
        raise Refused(f"{path.name} has no entries sidecar")
    with VerifiedArchive(path, entries=load_entries_manifest(entries)) as archive:
        marker = archive.read_json(MARKER)
        boards = {n: archive.read_json(n) for n in archive.names() if n.startswith("leaderboards/")}
    return sha256_file(path), sha256_file(entries), marker, boards


def preflight(
    register: Path,
    configuration: dict[str, str],
    encounter: int,
    chain: Sequence[Path],
    source: Path | None = None,
) -> Plan:
    """Refuse a stale or unneeded run before any network request.

    `source` replaces the register's archive path; the pin still applies.
    """
    register_sha = sha256_file(register)
    document = json.loads(register.read_bytes())
    matches = [
        c
        for c in document["cells"]
        if c["configuration"] == configuration and c["encounter_id"] == encounter
    ]
    if len(matches) != 1:
        raise Refused("the register has no single cell for this configuration and encounter")
    entry = matches[0]
    if entry.get("followup") != "more-comparisons":
        raise Refused(
            f"the register lists no comparison follow-up for this cell ({entry.get('followup')})"
        )
    minimum = followup.minimum()
    if document.get("minimum") != minimum or entry.get("minimum") != minimum:
        raise Refused("the register was made with another minimum")
    if source is None:
        source = Path(entry["archive"]["path"])
        source = source if source.is_absolute() else ROOT / source
    if not source.is_file() or sha256_file(source) != entry["archive"]["sha256"]:
        raise Refused("the source archive differs from the register's pin")
    source_sha, entries_sha, marker, boards = _read_archive(source)
    subject, zone = marker["subject"], marker["zone"]
    class_id = int(subject["class_id"])
    policy = ranking_policy(class_id, configuration["category"], configuration["metric"])
    if (CLASS_NAMES.get(class_id), subject["faction"]) != (
        configuration["class"],
        configuration["faction"],
    ) or (policy.category, policy.metric) != (configuration["category"], configuration["metric"]):
        raise Refused("the source archive is not this configuration")
    if (
        zone["id"] not in ENCOUNTER_CONTEXT_ZONES
        or zone["partition"] not in ENCOUNTER_CONTEXT_PARTITIONS
    ):
        raise Refused("supplements need a supported encounter-context partition")
    boss = next((b for b in marker["bosses"] if b["encounter_id"] == encounter), None)
    if boss is None:
        raise Refused("the source archive has no record of this encounter")
    board = next((b for n, b in boards.items() if n.startswith(f"leaderboards/{encounter}_")), None)
    if board is None:
        raise Refused("the source archive has no saved leaderboard for this encounter")
    try:
        known = followup.source_identities(boss, board)
    except ValueError as error:
        raise Refused(str(error)) from None
    cell = Cell(
        zone_id=zone["id"],
        partition=zone["partition"],
        class_id=class_id,
        category=policy.category or "",
        metric="hps" if policy.metric == "hps" else "dps",
        faction=subject["faction"],
        encounter_id=encounter,
    )
    admitted = {followup.identity(a["player"], a["realm"]) for a in entry["admitted"]}
    earlier: list[str] = []
    for path in chain:
        digest = _read_archive(path)[0]
        with VerifiedArchive(
            path, entries=load_entries_manifest(path.with_suffix(".entries"))
        ) as a:
            s = read_supplement(a)
        if s.cell != cell or (
            s.source.archive_sha256,
            s.source.entries_sha256,
            s.source.register_sha256,
            s.source.chain,
        ) != (source_sha, entries_sha, register_sha, tuple(earlier)):
            raise Refused(f"{path.name} belongs to another cell, source, register or chain order")
        for row in s.ledger:
            if row.status in _HERE:
                known[followup.identity(row.name, row.server)] = "attempted-in-chain"
        admitted |= {
            followup.identity(c.name, c.server) for c in s.candidates if c.admission == "admitted"
        }
        earlier.append(digest)
    if len(admitted) >= minimum:
        raise Refused(f"the cell already has {len(admitted)} admitted comparisons")
    exclusions = followup._exclusions(cell.zone_id).get(encounter) or []
    context = CharacterContext(
        character_id=Field(subject["id"], "observed", "source archive"),
        canonical_id=Field(subject.get("canonical_id"), "observed", "source archive"),
        name=Field(subject["name"], "observed", "source archive"),
        server=Field(subject.get("server"), "observed", "source archive"),
        region=Field(subject.get("region"), "observed", "source archive"),
        class_id=Field(class_id, "observed", "source archive"),
        faction=Field(Faction(subject["faction"]), "observed", "source archive"),
        raw_faction=None,
        zone_id=zone["id"],
        zone_name=Field(zone.get("name"), "observed", "source archive"),
        partitions=(Partition(zone["partition"], f"partition {zone['partition']}", True, True),),
        partition=Partition(zone["partition"], f"partition {zone['partition']}", True, True),
        ranking_category=policy.category,
        ranking_metric=policy.metric,
    )
    return Plan(
        register_sha,
        cell,
        str(boss["boss"]),
        Source(
            archive_sha256=source_sha,
            entries_sha256=entries_sha,
            register_sha256=register_sha,
            chain=tuple(earlier),
        ),
        Contract(
            freezer_sha256=sha256_file(Path(dps.__file__)),
            page_validator_sha256=sha256_file(Path(fact_freeze.__file__)),
            detector_sha256=sha256_file(Path(followup.__file__)),
            min_same_faction=minimum,
        ),
        known,
        len(admitted),
        context,
        list(exclusions) if policy.metric == "dps" else [],
    )


def _board(written: Written, member: str) -> dict[str, Any]:
    with zipfile.ZipFile(written.archive) as z:
        document: dict[str, Any] = json.loads(z.read(member))
    return document


def admit(plan: Plan, written: Written, c: Candidate) -> tuple[str, str | None]:
    """The freezer's verdict on one candidate's exact published row in `written`."""
    policy = ranking_policy(plan.cell.class_id, plan.cell.category, plan.cell.metric)
    with tempfile.TemporaryDirectory(prefix="supplement-admit-") as work:
        verdict, judged = followup.judge(
            written.archive,
            written.sha256,
            {"report": c.report, "fight": c.fight, "player": c.name, "realm": c.server},
            actor=c.actor_id,
            cls=CLASS_NAMES[plan.cell.class_id],
            category=plan.cell.category,
            metric=plan.cell.metric,
            role=policy.role,
            encounter=plan.cell.encounter_id,
            board=(c.leaderboard_member, _board(written, c.leaderboard_member)),
            applied=plan.applied,
            work=Path(work),
        )
    if verdict == "admitted":
        return "admitted", None
    reason = str(judged["reason"])
    return "refused", reason if verdict == "refused" else f"unverified: {reason}"


class Checkpoint:
    """Saved pages, decided ledger rows and the reserved slot, bound to the run's pins."""

    def __init__(self, root: Path, pins: dict[str, Any], resume: bool) -> None:
        self.root = root
        self.path = root / "state.json"
        if resume:
            if not self.path.is_file():
                raise Refused("there is no supplement checkpoint to resume")
            self.state = json.loads(self.path.read_bytes())
            if self.state.get("pins") != pins:
                raise Refused("the checkpoint belongs to another register, cell, chain or limit")
        else:
            if root.exists():
                raise Refused(f"{root} exists; resume it with --resume or remove it")
            root.mkdir(parents=True)
            self.state = {"pins": pins, "pages": [], "ledger": [], "reserved": None}
            self.save()

    def save(self) -> None:
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.state, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        temp.replace(self.path)


@dataclass
class Walk:
    ledger: list[LedgerRow]
    candidates: list[Candidate]
    stop: str


def _declaration(plan: Plan, limit: int, rows_limit: int, walk: Walk) -> Supplement:
    attempted = sum(1 for r in walk.ledger if r.status in _HERE)
    return Supplement(
        source=plan.source,
        contract=plan.contract,
        cell=plan.cell,
        ledger=tuple(walk.ledger),
        budget=Budget(
            limit=limit,
            attempted=attempted,
            captured=len(walk.candidates),
            rows_limit=rows_limit,
            rows_examined=len(walk.ledger),
        ),
        candidates=tuple(walk.candidates),
        stop=walk.stop,  # type: ignore[arg-type]
        source_admitted=plan.source_admitted,
    )


def capture(
    plan: Plan,
    client: WclClient,
    store: Cache,
    out: Path,
    *,
    limit: int,
    rows_limit: int,
    endpoint: str = "user",
    site: Site = VANILLA,
    resume: bool = False,
    progress: Callable[[str], None] = lambda _: None,
) -> Written:
    """Walk the cell's leaderboard and publish one supplement into `out`."""
    if limit <= 0 or rows_limit <= 0:
        raise Refused("--limit and --rows-limit must be positive")
    cell = plan.cell
    pins = {
        "register_sha256": plan.register_sha256,
        "source": plan.source.model_dump(mode="json"),
        "cell": cell.model_dump(mode="json"),
        "limit": limit,
        "rows_limit": rows_limit,
        "endpoint": endpoint,
    }
    checkpoint = Checkpoint(out / STATE, pins, resume)
    state = checkpoint.state
    client.journal = Journal(plain_dir(checkpoint.root / "requests", "request checkpoint"))
    context = plan.context
    run = Run(
        client,
        store,
        site,
        endpoint,  # type: ignore[arg-type]
        class_id=cell.class_id,
        category=cell.category,
        metric=cell.metric,
        encounter_context=True,
        derive_targets=cell.zone_id in DERIVED_TARGET_ZONES or cell.zone_id in DERIVED_VIEW_ZONES,
    )
    key = cohort_key(site, context, cell.encounter_id)
    member = f"leaderboards/{cell.encounter_id}_{safe_name(plan.boss)}.json"
    raw: list[dict[str, Any]] = []
    boss = BossAcquisition(cell.encounter_id, key=key, selection=Selection(key))
    assert boss.selection is not None
    boss.selection.raw_pages, boss.selection.endpoint = raw, endpoint  # type: ignore[assignment]
    acquisition = Acquisition(endpoint, False, context, (cell.encounter_id,))  # type: ignore[arg-type]
    acquisition.encounter_context = True
    acquisition.bosses.append(boss)
    saved = {p["page"]: p for p in state["pages"]}
    network = fetch_page(client, key, endpoint=endpoint, raw_pages=raw)  # type: ignore[arg-type]

    def fetch(page: int) -> tuple[list[Any], Any, Any]:
        if page in saved:
            raw.append(saved[page])
            return page_items(saved[page]["characterRankings"], page)
        items = network(page)
        state["pages"] = list(raw)
        checkpoint.save()
        return items

    decided = {(r["page"], r["row"]): r for r in state["ledger"]}
    want: Faction = context.faction.value
    walk = Walk([], [], "")
    admitted = 0
    seen: set[tuple[str, Any]] = set()
    position, last_page, index = 0, None, 0
    work = plain_dir(checkpoint.root / "provisional", "provisional supplements")

    def finalize() -> None:
        boss.coverage = boss_coverage(boss, None)
        try:
            finalize_reports(run, acquisition)
        except MixedRevision as error:
            raise Refused(f"a captured candidate's report changed generation: {error}") from None
        except (InvalidResponse, ReportInaccessible) as error:
            raise Refused(f"report finalization failed: {error}") from None

    try:
        for page, _size, row in pages(fetch, max_pages=rows_limit):
            index = index + 1 if page == last_page else 0
            last_page = page
            position += 1
            if len(walk.ledger) >= rows_limit:
                walk.stop = "rows-limit"
                break
            c = row_candidate(position, page, row)
            ident = followup.identity(c.name, c.server)
            base = {"page": page, "row": index, "name": c.name, "server": c.server}
            prior = decided.get((page, index))
            status, reason = "skipped", None
            mismatch = key_mismatch(c, key)
            if is_subject(c, context):
                reason = "the source subject"
            elif ident in seen:
                reason = "repeated identity"
            elif ident in plan.known:
                status = plan.known[ident]
            elif mismatch is not None:
                reason = f"not this cell: {mismatch}"
            elif c.server is None:
                reason = "hidden row: no realm"
            elif c.report_code is None or c.fight_id is None:
                reason = "no report reference"
            elif prior is not None and prior["status"] == "skipped":
                reason = prior["reason"]
            elif state["reserved"] != [page, index] and (
                prior is None or prior["status"] not in _HERE
            ):
                verdict = run.verify(cell.encounter_id)(c)
                if verdict.status != "observed" or verdict.faction is None:
                    reason = f"faction unknown: {verdict.reason or verdict.status}"
                elif verdict.faction is not want:
                    reason = f"observed {verdict.faction.value}"
                else:
                    status = "attempt"
            else:
                status = "attempt"
            seen.add(ident)
            if status == "skipped":
                walk.ledger.append(LedgerRow(**base, status="skipped", reason=reason))
            elif status != "attempt":
                walk.ledger.append(LedgerRow(**base, status=status))  # type: ignore[arg-type]
            else:
                if prior is None and state["reserved"] != [page, index]:
                    if sum(1 for r in walk.ledger if r.status in _HERE) >= limit:
                        walk.stop = "limit"
                        break
                    state["reserved"] = [page, index]
                    checkpoint.save()
                code, fight, server = c.report_code, c.fight_id, c.server
                assert code is not None and fight is not None and server is not None
                progress(f"capturing {c.name} ({server}), ranking page {page} row {index}")
                entry = Entry("cohort", c.name, server, code, fight, candidate=c)
                boss.cohort.append(entry)
                if prior is not None and prior["status"] == "attempted-here":
                    entry.status, entry.reason = "failed", prior["reason"]
                else:
                    run.entry(entry, cell.encounter_id, want)
                if entry.status != "complete" or entry.actor_id is None:
                    if prior is not None and prior["status"] == "captured-here":
                        raise Refused(f"{c.name} no longer acquires as it did before the resume")
                    why = prior["reason"] if prior else f"entry {entry.status}: {entry.reason}"
                    walk.ledger.append(LedgerRow(**base, status="attempted-here", reason=why))
                else:
                    finalize()
                    found = LedgerRow(
                        **base,
                        status="captured-here",
                        report=code,
                        fight=fight,
                        actor_id=entry.actor_id,
                    )
                    walk.ledger.append(found)
                    pending = Candidate(
                        name=c.name,
                        server=server,
                        report=code,
                        fight=fight,
                        actor_id=entry.actor_id,
                        admission="refused",
                        reason="admission pending",
                        leaderboard_member=member,
                        page=page,
                        row=index,
                    )
                    if prior is not None and prior.get("admission") is not None:
                        admission, why = prior["admission"], prior["admission_reason"]
                    else:
                        walk.candidates.append(pending)
                        draft = replace(walk, stop="quota")
                        written = write_supplement(
                            acquisition,
                            store,
                            work,
                            f"draft-{len(walk.ledger)}",
                            _declaration(plan, limit, rows_limit, draft),
                        )
                        admission, why = admit(plan, written, pending)
                        for path in (written.archive, written.entries, written.sha256_file):
                            path.unlink()
                        walk.candidates.pop()
                    walk.candidates.append(
                        pending.model_copy(update={"admission": admission, "reason": why})
                    )
                    admitted += admission == "admitted"
                state["reserved"] = None
                state["ledger"] = [
                    r.model_dump(mode="json")
                    | next(
                        (
                            {"admission": x.admission, "admission_reason": x.reason}
                            for x in walk.candidates
                            if (x.page, x.row) == (r.page, r.row)
                        ),
                        {},
                    )
                    for r in walk.ledger
                ]
                checkpoint.save()
                if plan.source_admitted + admitted >= plan.contract.min_same_faction:
                    walk.stop = "minimum-met"
                    break
                if sum(1 for r in walk.ledger if r.status in _HERE) >= limit:
                    walk.stop = "limit"
                    break
        else:
            walk.stop = "exhausted"
        finalize()
    except _STOPS as error:
        checkpoint.save()
        raise QuotaStop(f"{type(error).__name__}: {error}") from None
    stem = re.sub(
        r"[^A-Za-z0-9_.-]+",
        "-",
        f"supplement-{cell.encounter_id}-{CLASS_NAMES[cell.class_id]}-{cell.category}-"
        f"{cell.metric}-{cell.faction}-{len(plan.source.chain) + 1}",
    )
    final = plain_dir(checkpoint.root / "final", "final supplement")
    written = write_supplement(
        acquisition, store, final, stem, _declaration(plan, limit, rows_limit, walk)
    )
    for x in walk.candidates:
        if admit(plan, written, x) != (x.admission, x.reason):
            raise Refused(f"{x.name}'s admission did not reproduce from the published bytes")
    published = []
    for path in (written.archive, written.entries, written.sha256_file):
        target = out / path.name
        if target.exists():
            raise Refused(f"{target} already exists")
        published.append(target)
    for path, target in zip(
        (written.archive, written.entries, written.sha256_file), published, strict=True
    ):
        path.replace(target)
    shutil.rmtree(checkpoint.root)
    return replace(written, archive=published[0], entries=published[1], sha256_file=published[2])


def _outcome(
    path: Path, out: Path, code: int, stop: str, reset: str | None, written: Written | None
) -> None:
    """The capture runner's receipt (`capture_runner.verify_outcome`), written atomically."""
    state = out / STATE / "state.json"
    receipt = {
        "version": 1,
        "exit_code": code,
        "stop_class": stop,
        "reset_at_utc": reset,
        "out": str(out),
        "checkpoint_sha256": sha256_file(state) if state.is_file() else None,
        "snapshot": None
        if written is None
        else {"archive": str(written.archive), "sha256": written.sha256},
        "written_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register", type=Path)
    parser.add_argument("--class", dest="cls", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--metric", choices=("dps", "hps"), required=True)
    parser.add_argument("--faction", choices=("Alliance", "Horde"), required=True)
    parser.add_argument("--encounter", type=int, required=True)
    parser.add_argument("--limit", type=int, required=True, help="most captures to start")
    parser.add_argument("--rows-limit", type=int, required=True, help="most ranking rows to read")
    parser.add_argument("--chain", type=Path, nargs="*", default=[], help="earlier supplements")
    parser.add_argument("--source", type=Path, help="source archive path; the pin still applies")
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--outcome-json", type=Path, help="write the capture runner's receipt")
    parser.add_argument("--endpoint", choices=("user", "client"), default="user")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    from necropsy.wcl.analyze import reset_at
    from necropsy.wcl.auth import Auth
    from necropsy.wcl.credentials import CredentialStore

    def finish(
        code: int, stop: str, reset: str | None = None, written: Written | None = None
    ) -> int:
        if args.outcome_json is not None:
            _outcome(args.outcome_json, args.out, code, stop, reset, written)
        return code

    try:
        plan = preflight(
            args.register,
            {
                "class": args.cls,
                "category": args.spec,
                "metric": args.metric,
                "faction": args.faction,
            },
            args.encounter,
            args.chain,
            args.source,
        )
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return finish(1, "refused")
    client = WclClient(VANILLA, Auth(VANILLA, CredentialStore.open()).token_for)
    try:
        written = capture(
            plan,
            client,
            Cache(args.cache),
            plain_dir(args.out, "output directory"),
            limit=args.limit,
            rows_limit=args.rows_limit,
            endpoint=args.endpoint,
            resume=args.resume,
            progress=print,
        )
    except QuotaStop as quota:
        print(f"stopped: {quota}; resume with --resume", file=sys.stderr)
        return finish(QUOTA_EXIT, "quota-reset", reset_at(client))
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return finish(1, "refused")
    finally:
        client.close()
    with VerifiedArchive(written.archive, entries=load_entries_manifest(written.entries)) as a:
        stop = read_supplement(a).stop
    print(f"wrote {written.archive} ({written.sha256}); stop {stop}")
    if stop == "minimum-met":
        return finish(0, "none", written=written)
    return finish(LIMIT_EXIT, "source-limit", written=written)


if __name__ == "__main__":
    raise SystemExit(main())
