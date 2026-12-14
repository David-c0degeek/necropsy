"""Acquire one character's selected raid data: subject fights, cohorts, deep event streams.

The analyze CLI passes the acquired data to the snapshot writer and offline pipeline.

Per supported boss: the subject's own fight is chosen from its rankings
(rule `subject-fight-v1`), the same-faction cohort is chosen by the benchmark
selector with every deep candidate's faction checked against its own report,
and each deep entry (subject, cohort, and the optional cross-faction #1) is
fetched as a whole generation: report bundle, player actor, faction, pets, then
player and pet event streams into the immutable cache. Nothing here analyses
the data.

Every request goes to the one endpoint the caller chose; there is no fallback.
Running out of points or hitting the rate limit stops the run at once with a
partial result that keeps everything acquired so far and names where it
stopped; a rerun reuses completed cache streams.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from typing import Any

from necropsy.analysis.context import realm_key
from necropsy.analysis.evidence import Faction
from necropsy.analysis.roles import CLASS_NAMES, ranking_policy
from necropsy.raids import (
    DEFAULT_RAID,
    DERIVED_TARGET_ZONES,
    DERIVED_VIEW_ZONES,
    ENCOUNTER_CONTEXT_PARTITIONS,
    ENCOUNTER_CONTEXT_ZONES,
    RAIDS,
    raid_for_zone,
)
from necropsy.rules import load_rules
from necropsy.wcl.cache import Cache, FightKey, StreamKey, StreamPages, valid_report_code
from necropsy.wcl.client import (
    RATE_FIELDS,
    BudgetExceeded,
    Endpoint,
    InvalidResponse,
    NotFound,
    PermissionDenied,
    RateLimited,
    WclClient,
)
from necropsy.wcl.cohort import (
    Candidate,
    CohortKey,
    Selection,
    Verdict,
    cohort_key,
    prefetch_boss,
    select_boss,
)
from necropsy.wcl.combatant import fetch_context
from necropsy.wcl.context import CharacterContext
from necropsy.wcl.derive import (
    CRITICAL_RULE,
    SOURCE_RULE,
    DerivationUnsupported,
    project_pages,
    source_actor_ids,
    stream_disagreement,
)
from necropsy.wcl.fetch import (
    REPORT_METADATA_QUERY,
    Bundle,
    ReportInaccessible,
    ReportRankingsUnavailable,
    RevisionChanged,
    fetch_bundle,
    fetch_stream,
    report_query,
    report_query_for_metric,
    stream_identity,
)
from necropsy.wcl.sites import Site

GAME = "classic_era"
ZONE = DEFAULT_RAID.slug

SUBJECT_QUERY = f"""
query NecropsySubject($id: Int!, $encounter: Int!, $partition: Int!) {{
  characterData {{
    character(id: $id) {{
      encounterRankings(encounterID: $encounter, partition: $partition, metric: dps,
                        includeCombatantInfo: true)
    }}
  }}
  {RATE_FIELDS}
}}
"""
"""Shape ported from the recorded exporter and exercised by authenticated live runs."""

_FACTIONS = {"Alliance": Faction.ALLIANCE, "Horde": Faction.HORDE}
_UNREACHABLE = (ReportInaccessible, PermissionDenied, NotFound)
_STOPS = (BudgetExceeded, RateLimited)


class RunStopped(Exception):
    """Points or rate limits ended the run; carries where it stopped."""


@cache
def _faction_codes() -> dict[int, Faction]:
    return {int(k): _FACTIONS[str(v)] for k, v in load_rules(GAME, "externals")["factions"].items()}


@cache
def _live() -> dict[str, Any]:
    return dict(load_rules(GAME, "benchmarks")["live_cohort"])


@cache
def boss_order(zone: str = ZONE) -> tuple[int, ...]:
    """Supported encounters in the zone rule data's order."""
    return tuple(int(e["id"]) for e in load_rules(GAME, f"zones/{zone}")["encounters"])


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _decode(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            raise InvalidResponse("rankings are not valid JSON") from None
    return value


# -- subject fight ---------------------------------------------------------------


@dataclass(frozen=True)
class SubjectPick:
    row: dict[str, Any] | None
    report_code: str | None
    fight_id: int | None
    rule: str
    notes: tuple[str, ...]
    """Why rows were excluded, why rankings were unavailable, and ties on missing fields."""


def _subject_row(
    row: Any, class_id: int = 3, category: str | None = None
) -> tuple[str, int, float] | str:
    if not isinstance(row, dict):
        return "row is not an object"
    class_name = CLASS_NAMES[class_id]
    value = row.get("class")
    if not ((type(value) is int and value == class_id) or value == class_name):
        return f"class {value!r} is not {class_name}"
    if category is not None and row.get("spec") != category:
        return f"spec {row.get('spec')!r} is not {category}"
    report = row.get("report")
    code = report.get("code") if isinstance(report, dict) else None
    fight = _int(report.get("fightID")) if isinstance(report, dict) else None
    if not valid_report_code(code) or fight is None or fight <= 0:
        return "no valid report reference"
    amount = _finite(row.get("amount"))
    if amount is None or amount < 0:
        return "no finite non-negative amount"
    assert isinstance(code, str)
    return code, fight, amount


def pick_subject(
    rows: list[Any], notes: tuple[str, ...] = (), *, class_id: int = 3, category: str | None = None
) -> SubjectPick:
    """Highest amount; then higher rankPercent, earlier startTime (missing after present).

    On the recorded Naxxramas fixture this reproduces the export's chosen subject
    fight on 15 of 15 bosses (ordering by rankPercent first would not). A present
    but unusable tie field counts as missing and is noted.
    """
    rule = str(load_rules(GAME, "benchmarks")["subject_fight"]["rule"])
    out: list[str] = list(notes)
    valid: dict[tuple[str, int], dict[str, Any]] = {}
    conflicting: set[tuple[str, int]] = set()
    for row in rows:
        checked = _subject_row(row, class_id, category)
        if isinstance(checked, str):
            out.append(f"excluded: {checked}")
            continue
        code, fight, _ = checked
        ident = (code, fight)
        if ident in valid and valid[ident] != row:
            conflicting.add(ident)
        valid.setdefault(ident, row)
    for ident in sorted(conflicting):
        out.append(f"excluded: {ident[0]} fight {ident[1]} has conflicting ranking rows")
        del valid[ident]
    if not valid:
        return SubjectPick(None, None, None, rule, (*out, "no valid subject fight"))

    def tie(row: dict[str, Any], name: str) -> float | None:
        value = _finite(row.get(name))
        if value is None or value < 0 or (name == "rankPercent" and value > 100):
            return None
        return value

    def order(item: tuple[tuple[str, int], dict[str, Any]]) -> tuple[Any, ...]:
        (code, fight), row = item
        percent, start = tie(row, "rankPercent"), tie(row, "startTime")
        return (
            -(_finite(row.get("amount")) or 0.0),
            percent is None,
            -(percent or 0.0),
            start is None,
            start or 0.0,
            code,
            fight,
        )

    ranked = sorted(valid.items(), key=order)
    (code, fight), row = ranked[0]
    if len(ranked) > 1 and order(ranked[0])[0] == order(ranked[1])[0]:
        for name in ("rankPercent", "startTime"):
            if tie(row, name) is None:
                out.append(f"tie on amount decided with {name} missing or unusable")
    return SubjectPick(row, code, fight, rule, tuple(out))


def subject_rankings(
    client: WclClient, context: CharacterContext, key: CohortKey, endpoint: Endpoint
) -> tuple[Any, list[Any], tuple[str, ...]]:
    """(raw encounterRankings document, ranking rows, notes on why rows are unavailable)."""
    client.ensure_budget(None)
    result = client.query(
        SUBJECT_QUERY.replace("metric: dps", "metric: hps")
        if key.metric.value == "hps"
        else SUBJECT_QUERY,
        {
            "id": context.character_id.value,
            "encounter": key.encounter.value,
            "partition": key.partition.value,
        },
        endpoint=endpoint,
    )
    character = (result.data.get("characterData") or {}).get("character")
    if not isinstance(character, dict):
        raise InvalidResponse("the subject character is missing from the answer")
    raw = character.get("encounterRankings")
    if raw is None:
        return raw, [], ("WCL returned no rankings for this boss",)
    data = _decode(raw)
    rows = data.get("ranks") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return raw, [], ("the rankings document has no ranks list (invalid)",)
    return raw, rows, ()


# -- identity checks from a report bundle -------------------------------------------


def player_actor(
    report: dict[str, Any], name: str, server: str | None, class_name: str = "Hunter"
) -> tuple[int | None, str]:
    """The one player actor of the expected class with this name and realm, or None with why not."""
    actors = (report.get("masterData") or {}).get("actors")
    if not isinstance(actors, list):
        return None, "report has no actor list"
    found = [
        a
        for a in actors
        if isinstance(a, dict)
        and a.get("type") == "Player"
        and str(a.get("name") or "") == name
        and (server is None or realm_key(a.get("server")) == realm_key(server))
    ]
    if len(found) != 1:
        return None, f"{len(found)} player actors named {name!r} on that realm"
    actor = found[0]
    actor_id = _int(actor.get("id"))
    if actor_id is None or actor_id <= 0:
        return None, "the player actor has no valid id"
    if actor.get("subType") != class_name:
        return None, f"the player actor is a {actor.get('subType')!r}, not a {class_name}"
    return actor_id, "matched by name and realm"


def _details(report: dict[str, Any], actor_id: int) -> list[dict[str, Any]]:
    raw = report.get("playerDetails")
    data = raw.get("data") if isinstance(raw, dict) else None
    details = data.get("playerDetails") if isinstance(data, dict) else None
    if not isinstance(details, dict):
        return []
    return [
        e
        for role in details.values()
        if isinstance(role, list)
        for e in role
        if isinstance(e, dict) and _int(e.get("id")) == actor_id
    ]


def faction_verdict(report: dict[str, Any], actor_id: int, class_name: str = "Hunter") -> Verdict:
    """Observed faction from playerDetails combatantInfo.factionID; else unknown with why."""
    entries = _details(report, actor_id)
    if not entries:
        return Verdict("unknown", None, "the actor has no player details")
    if any(e.get("type") != class_name for e in entries):
        return Verdict("unknown", None, f"player details do not describe a {class_name}")
    codes = []
    for e in entries:
        info = e.get("combatantInfo")
        if isinstance(info, dict) and "factionID" in info:
            code = _int(info.get("factionID"))
            if code is None:
                return Verdict("unknown", None, f"factionID {info.get('factionID')!r} unusable")
            codes.append(code)
    if not codes:
        return Verdict("unknown", None, "no factionID in the player details")
    names = _faction_codes()
    unmapped = sorted({c for c in codes if c not in names})
    if unmapped:
        return Verdict("unknown", None, f"unmapped faction codes {unmapped}")
    values = {names[c] for c in codes}
    if len(values) > 1:
        return Verdict("unknown", None, "faction fields disagree")
    return Verdict("observed", values.pop(), "playerDetails combatantInfo.factionID")


@dataclass(frozen=True)
class PetDiscovery:
    confirmed: tuple[int, ...]
    complete: bool
    reasons: tuple[str, ...] = ()


def discover_pets(report: dict[str, Any], fight: dict[str, Any], actor_id: int) -> PetDiscovery:
    """Keep proven ownership even when another raid pet cannot be attributed."""
    listed = fight.get("friendlyPets")
    if not isinstance(listed, list):
        return PetDiscovery((), False, ("the fight lists no friendly pets",))
    actors = (report.get("masterData") or {}).get("actors")
    if not isinstance(actors, list):
        return PetDiscovery((), False, ("report has no actor list",))
    by_id: dict[int, dict[str, Any]] = {}
    conflicts = set()
    for a in actors:
        aid = _int(a.get("id")) if isinstance(a, dict) else None
        if aid is None:
            continue
        if aid in by_id and by_id[aid] != a:
            conflicts.add(aid)
        by_id[aid] = a
    entries: dict[int, list[int | None]] = {}
    reasons = []
    for p in listed:
        if not isinstance(p, dict):
            reasons.append("a friendly pet entry is not an object")
            continue
        pid, owner = _int(p.get("id")), _int(p.get("petOwner"))
        if pid is None or pid <= 0:
            reasons.append("a friendly pet has no valid id")
            continue
        entries.setdefault(pid, []).append(owner if owner is not None and owner > 0 else None)
    mine = []
    for pid, owners in entries.items():
        if None in owners:
            reasons.append(f"pet {pid} has no valid owner")
            continue
        if len(set(owners)) != 1:
            reasons.append(f"pet {pid} is listed with two owners")
            continue
        owner = owners[0]
        actor = by_id.get(pid)
        if pid in conflicts:
            reasons.append(f"masterData lists actor {pid} twice with different records")
            continue
        if actor is None or actor.get("type") != "Pet":
            reasons.append(f"pet {pid} is not a pet actor in masterData")
            continue
        if actor.get("petOwner") is not None:
            master_owner = _int(actor["petOwner"])
            if master_owner is None or master_owner <= 0:
                reasons.append(f"masterData gives pet {pid} an unusable owner")
                continue
            if master_owner != owner:
                reasons.append(
                    f"pet {pid}: fight says owner {owner}, masterData says {master_owner}"
                )
                continue
        if owner == actor_id:
            mine.append(pid)
    return PetDiscovery(tuple(sorted(mine)), not reasons, tuple(dict.fromkeys(reasons)))


def fight_pets(
    report: dict[str, Any], fight: dict[str, Any], actor_id: int
) -> tuple[list[int] | None, str]:
    """Pets the player owned in this fight, proven by the fight list and masterData.

    Returns (ids, why). None means unknown: the fight lists no pets, an owner is
    missing or malformed, the same pet has two owners, or masterData does not
    agree (absent pet actor, not a pet, another owner). An empty list is a proven
    absence: a well-formed fight list in which no pet belongs to the player.
    """
    discovery = discover_pets(report, fight, actor_id)
    if not discovery.complete:
        return None, discovery.reasons[0]
    actors = {
        a["id"]: a for a in report["masterData"]["actors"] if isinstance(a, dict) and "id" in a
    }
    fight_only = sorted(
        {p["id"] for p in fight["friendlyPets"] if actors[p["id"]].get("petOwner") is None}
    )
    if fight_only:
        return list(
            discovery.confirmed
        ), f"masterData gives no owner for pets {fight_only}; fight list only"
    return list(discovery.confirmed), "fight pet list and masterData agree"


# -- entries ----------------------------------------------------------------------


DERIVATION_RULE = "target-equals-encounter-all-v1"
"""A target stream taken from its fight's encounter-All pages, never requested."""


@dataclass(frozen=True, slots=True)
class StreamRecord:
    role: str
    actor_id: int | None
    direction: str
    identity: dict[str, Any] | None
    """The request the cache certified; None for a stream that was never requested."""
    pages: int
    events: int
    reused: bool
    meta: dict[str, Any]
    derivation: dict[str, Any] | None = None
    """For a derived stream: the rule and the exact identity of its parent stream."""


@dataclass
class Entry:
    kind: str
    """`subject`, `cohort` or `cross_faction`."""
    name: str
    server: str | None
    report_code: str
    fight_id: int
    candidate: Candidate | None = None
    status: str = "pending"
    """`complete`, `rejected` (faction not the one required), `unknown` (identity or
    faction could not be established), `inaccessible`, `failed`, or `stopped` (the run
    hit its points or rate limit during this entry)."""
    reason: str | None = None
    verdict: Verdict | None = None
    bundle_key: FightKey | None = None
    bundle_sha256: str | None = None
    """Full digest of the report generation used to verify this entry."""
    actor_id: int | None = None
    pets: list[int] | None = None
    """None means pet ownership could not be proven (unknown), never "no pets"."""
    pets_reason: str | None = None
    confirmed_pets: list[int] = field(default_factory=list)
    """Proven owned actors when discovery is incomplete; never an exhaustive roster."""
    combatant_context: dict[str, Any] | None = None
    combatant_context_reason: str | None = None
    streams: list[StreamRecord] = field(default_factory=list)
    encounter_streams: list[StreamRecord] = field(default_factory=list)
    generations: int = 0

    @property
    def pet_ids(self) -> list[int]:
        return self.pets if self.pets is not None else self.confirmed_pets


def _derived_target(role: str, actor_id: int, parent: StreamRecord) -> StreamRecord:
    """A target stream taken from the fight's encounter-All stream, never requested."""
    assert parent.role == "encounter" and parent.identity is not None
    return StreamRecord(
        role,
        actor_id,
        "target",
        None,
        parent.pages,
        parent.events,
        True,
        {},
        {"rule": DERIVATION_RULE, "parent": dict(parent.identity)},
    )


def _record(role: str, actor_id: int | None, direction: str, stream: StreamPages) -> StreamRecord:
    return StreamRecord(
        role,
        actor_id,
        direction,
        stream.identity,
        len(stream.pages),
        sum(len(p["data"]) for p in stream.pages),
        stream.reused,
        stream.meta,
    )


class Run:
    """One acquisition run: shared client, cache, endpoint, bundle memo and stage."""

    def __init__(
        self,
        client: WclClient,
        store: Cache,
        site: Site,
        endpoint: Endpoint = "client",
        *,
        class_id: int = 3,
        category: str | None = None,
        metric: str | None = None,
        encounter_context: bool = False,
        derive_targets: bool = False,
        derive_views: bool = True,
    ) -> None:
        self.client, self.store, self.site, self.endpoint = client, store, site, endpoint
        self.policy = ranking_policy(class_id, category, metric)
        self.encounter_context = encounter_context
        if derive_targets and not encounter_context:
            raise ValueError("derived target streams need the encounter-All scope")
        self.derive_targets = derive_targets
        self.derive_views = derive_targets and derive_views
        self.report_points_bound = 6.0
        """Conservative floor; observed account-wide report costs may only increase it."""
        self._bundles: dict[tuple[str, int], Bundle] = {}
        self._metadata_bundles: dict[tuple[str, int], Bundle] = {}
        self.stage = "starting"

    def bundle(
        self,
        code: str,
        fight: int,
        encounter: int,
        *,
        fresh: bool = False,
        metadata_only: bool = False,
    ) -> Bundle:
        if fresh and self.client.journal is not None:
            self.client.journal.forget_report(code)
        bundles = self._metadata_bundles if metadata_only else self._bundles
        if metadata_only and not fresh and (code, fight) in self._bundles:
            bundles = self._bundles
        if fresh or (code, fight) not in bundles:
            before = self.client.last_rate
            bundles[(code, fight)] = fetch_bundle(
                self.client,
                self.store,
                self.site,
                code,
                fight,
                encounter,
                endpoint=self.endpoint,
                metric=self.policy.metric,
                metadata_only=metadata_only,
                include_rankings=False,
            )
            after = self.client.last_rate
            if (
                before is not None
                and after is not None
                and after.points_spent >= before.points_spent
            ):
                self.report_points_bound = max(
                    self.report_points_bound, after.points_spent - before.points_spent
                )
        found = bundles[(code, fight)]
        if _int(found.fight.get("encounterID")) != encounter:
            raise InvalidResponse(
                f"{code} fight {fight} is encounter {found.fight.get('encounterID')!r}, "
                f"not {encounter}"
            )
        return found

    def verify(self, encounter: int) -> Callable[[Candidate], Verdict]:
        """Selector callback: the row's faction from its own report bundle."""

        def check(c: Candidate) -> Verdict:
            if c.report_code is None or c.fight_id is None:
                return Verdict("inaccessible", None, "no report reference")
            self.stage = f"faction check of {c.name} ({c.report_code} fight {c.fight_id})"
            try:
                bundle = self.bundle(c.report_code, c.fight_id, encounter, metadata_only=True)
            except _UNREACHABLE as error:
                return Verdict("inaccessible", None, f"{type(error).__name__}: {error}")
            except InvalidResponse as error:
                return Verdict("unknown", None, f"invalid report data: {error}")
            actor, why = player_actor(bundle.report, c.name, c.server, self.policy.class_name)
            if actor is None:
                return Verdict("unknown", None, why)
            return faction_verdict(bundle.report, actor, self.policy.class_name)

        return check

    def entry(self, entry: Entry, encounter: int, want: Faction) -> Entry:
        """Fetch one whole generation; a revision change restarts it once.

        Points or rate limits mark the entry `stopped` (keeping what it has) and
        raise RunStopped so the caller stops making requests.
        """
        for generation in (1, 2):
            entry.generations = generation
            entry.streams, entry.pets, entry.pets_reason = [], None, None
            entry.encounter_streams = []
            entry.confirmed_pets = []
            entry.combatant_context = None
            entry.combatant_context_reason = None
            entry.actor_id, entry.bundle_key = None, None
            entry.bundle_sha256 = None
            try:
                self._generation(entry, encounter, want, fresh=generation > 1)
                return entry
            except RevisionChanged as error:
                if generation == 2:
                    entry.status, entry.reason = "failed", f"revision changed twice: {error}"
                    entry.streams = []
                    return entry
            except _UNREACHABLE as error:
                entry.status, entry.reason = "inaccessible", f"{type(error).__name__}: {error}"
                entry.streams = []
                return entry
            except InvalidResponse as error:
                entry.status, entry.reason = "failed", f"invalid response: {error}"
                entry.streams = []
                return entry
            except _STOPS as error:
                entry.status = "stopped"
                entry.reason = f"{type(error).__name__} during {self.stage}: {error}"
                raise RunStopped(entry.reason) from error
        return entry  # pragma: no cover

    def _generation(self, entry: Entry, encounter: int, want: Faction, fresh: bool) -> None:
        where = f"{entry.kind} {entry.name} ({entry.report_code} fight {entry.fight_id})"
        self.stage = f"report bundle for {where}"
        bundle = self.bundle(entry.report_code, entry.fight_id, encounter, fresh=fresh)
        entry.bundle_key = bundle.key
        entry.bundle_sha256 = bundle.sha256
        actor, why = player_actor(bundle.report, entry.name, entry.server, self.policy.class_name)
        if actor is None:
            entry.status, entry.reason = "unknown", why
            return
        entry.actor_id = actor
        entry.verdict = faction_verdict(bundle.report, actor, self.policy.class_name)
        if entry.verdict.status != "observed" or entry.verdict.faction is None:
            entry.status, entry.reason = "unknown", entry.verdict.reason
            return
        if entry.verdict.faction is not want:
            entry.status = "rejected"
            entry.reason = f"observed {entry.verdict.faction.value}, needed {want.value}"
            return
        entry.pets, entry.pets_reason = fight_pets(bundle.report, bundle.fight, actor)
        discovery = discover_pets(bundle.report, bundle.fight, actor)
        entry.confirmed_pets = list(discovery.confirmed)
        targets = [("player", actor)] + [("pet", pid) for pid in entry.pet_ids]
        whole = None
        whole_pages: Sequence[dict[str, Any]] | None = None
        if self.derive_targets:
            # The whole-fight scope comes first: every actor's target stream is taken
            # from it, and nothing is derived when it cannot be acquired.
            self.stage = f"encounter events for {where}"
            stream = fetch_stream(self.client, self.store, bundle, "encounter", None, "all")
            whole = _record("encounter", None, "all", stream)
            whole_pages = stream.pages
            entry.encounter_streams.append(whole)
        player_events = []
        fetched: list[tuple[str, int | None, str, list[dict[str, Any]]]] = []
        for role, actor_id in targets:
            for direction in ("source", "target"):
                if whole is not None and direction == "target":
                    entry.streams.append(_derived_target(role, actor_id, whole))
                    continue
                self.stage = f"{role} {actor_id} {direction} events for {where}"
                record, data = self._view(
                    bundle,
                    role,
                    actor_id,
                    direction,
                    whole,
                    whole_pages,
                    source_known=entry.pets is not None,
                )
                entry.streams.append(record)
                fetched.append((role, actor_id, direction, [e for p in data for e in p["data"]]))
                if role == "player" and direction == "source":
                    player_events = fetched[-1][3]
        if any(e.get("sourceID") == actor for e in player_events) and not any(
            e.get("type") == "combatantinfo" and e.get("sourceID") == actor for e in player_events
        ):
            self.stage = f"combatant snapshot and prelude for {where}"
            try:
                entry.combatant_context = fetch_context(self.client, bundle, actor)
            except RevisionChanged:
                raise
            except (InvalidResponse, *_UNREACHABLE) as error:
                # Optional enrichment must not discard verified ordinary streams.
                entry.combatant_context_reason = f"{type(error).__name__}: {error}"
        if self.encounter_context:
            for role in ("critical",) if whole is not None else ("encounter", "critical"):
                self.stage = f"{role} events for {where}"
                record, pages = self._view(bundle, role, None, "all", whole, whole_pages)
                entry.encounter_streams.append(record)
                if role == "encounter":
                    whole_pages = pages
                else:
                    fetched.append((role, None, "all", [e for p in pages for e in p["data"]]))
            assert whole_pages is not None
            # Cached streams of one fight may come from fetches days apart, and WCL can
            # change event content (such as aura labels) without a new report revision.
            reason = stream_disagreement((e for p in whole_pages for e in p["data"]), fetched)
            if reason is not None:
                raise InvalidResponse(f"{where}: {reason}")
        entry.status = "complete"
        entry.reason = None if entry.pets is not None else f"pets unknown: {entry.pets_reason}"

    def _view(
        self,
        bundle: Bundle,
        role: str,
        actor: int | None,
        direction: str,
        parent: StreamRecord | None,
        pages: Sequence[dict[str, Any]] | None,
        *,
        source_known: bool = True,
    ) -> tuple[StreamRecord, Sequence[dict[str, Any]]]:
        identity = stream_identity(bundle, role, actor, direction)
        cached = self.store.read_stream(
            StreamKey(bundle.key, role, actor, direction, self.endpoint), identity
        )
        if cached is not None:
            return _record(role, actor, direction, cached), cached.pages
        if self.derive_views and parent is not None and pages is not None and source_known:
            rule = CRITICAL_RULE if role == "critical" else SOURCE_RULE
            try:
                ids = (
                    None
                    if actor is None
                    else source_actor_ids(bundle.report, bundle.key.fight, actor)
                )
                projected = project_pages(pages, rule, actor_ids=ids)
            except DerivationUnsupported:
                pass  # Request the original scope rather than guessing.
            else:
                assert parent.identity is not None
                derivation: dict[str, Any] = {"rule": rule, "parent": dict(parent.identity)}
                if ids is not None:
                    derivation["actor_ids"] = list(ids)
                return StreamRecord(
                    role,
                    actor,
                    direction,
                    None,
                    len(projected),
                    sum(len(p["data"]) for p in projected),
                    True,
                    {},
                    derivation,
                ), projected
        stream = fetch_stream(self.client, self.store, bundle, role, actor, direction)
        return _record(role, actor, direction, stream), stream.pages


# -- per boss -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Dropped:
    candidate: Candidate
    reason: str


@dataclass
class BossAcquisition:
    encounter_id: int
    key: CohortKey | None = None
    subject_raw: Any = None
    subject_pick: SubjectPick | None = None
    subject: Entry | None = None
    selection: Selection | None = None
    """The selector's provisional result; final outcomes are in `cohort`, `dropped`
    and `metadata`."""
    cohort: list[Entry] = field(default_factory=list)
    """Deep entries attempted, in order; usable ones have status `complete`."""
    dropped: list[Dropped] = field(default_factory=list)
    """Metadata rows removed from the final cohort, with why (failed check or entry)."""
    metadata: list[Candidate] = field(default_factory=list)
    """Final same-faction metadata rows (known contradictions and unreachable removed)."""
    cross_faction_requested: bool = False
    cross_faction_applicable: bool | None = None
    """False when the overall #1 is own-faction or already a complete entry (nothing to
    fetch); None while its faction is unresolved; True for an observed other faction."""
    cross_faction: Entry | None = None
    cross_faction_reason: str | None = None
    coverage: dict[str, Any] = field(default_factory=dict)


def boss_coverage(boss: BossAcquisition, stopped: str | None) -> dict[str, Any]:
    cfg = _live()
    target, minimum, meta_target = (
        int(cfg["deep"]),
        int(cfg["min_same_faction"]),
        int(cfg["metadata"]),
    )
    usable = [e for e in boss.cohort if e.status == "complete"]
    levels = [c.faction.level for c in boss.metadata]
    reasons = []
    if boss.subject is None or boss.subject.status != "complete":
        why = "no subject fight" if boss.subject is None else boss.subject.reason
        if boss.subject is None and boss.subject_pick is not None:
            why = "; ".join(boss.subject_pick.notes) or why
        reasons.append(f"subject fight not acquired: {why}")
    if len(usable) < target:
        reasons.append(f"{len(usable)} of {target} same-faction deep entries")
    if len(usable) < minimum:
        reasons.append(f"below the minimum of {minimum} same-faction entries")
    if len(boss.metadata) < meta_target:
        reasons.append(f"{len(boss.metadata)} of {meta_target} same-faction metadata rows")
    for e in [boss.subject, *usable]:
        if e is not None and e.status == "complete" and e.pets is None:
            reasons.append(
                f"unresolved pet ownership for {e.name}: {e.pets_reason}; "
                f"{len(e.pet_ids)} confirmed pet-linked actors acquired"
                if e.pet_ids
                else f"pets unknown for {e.name}: {e.pets_reason}"
            )
        if e is not None and e.status == "complete" and e.combatant_context_reason:
            reasons.append(
                f"combatant context unavailable for {e.name}: {e.combatant_context_reason}"
            )
    if (
        boss.cross_faction_requested
        and boss.cross_faction_applicable is not False
        and (boss.cross_faction is None or boss.cross_faction.status != "complete")
    ):
        why = boss.cross_faction_reason
        if boss.cross_faction is not None:
            why = f"{boss.cross_faction.status}: {boss.cross_faction.reason}"
        reasons.append(f"cross-faction ceiling not acquired: {why}")
    if boss.selection is not None and boss.selection.stop not in ("targets met", "no more pages"):
        reasons.append(f"selection stopped: {boss.selection.stop}")
    if stopped:
        reasons.append(f"run stopped: {stopped}")
    return {
        "complete": not reasons,
        "usable_deep": len(usable),
        "target": target,
        "below_minimum": len(usable) < minimum,
        "metadata": len(boss.metadata),
        "metadata_target": meta_target,
        "metadata_observed": levels.count("observed"),
        "metadata_inferred": levels.count("inferred"),
        "reasons": reasons,
    }


@dataclass(frozen=True)
class ReportSet:
    """One combined report answer covering every complete entry's fight in a report."""

    key: FightKey
    """Locates the revision (its fight is the first of `fight_ids`)."""
    fight_ids: tuple[int, ...]
    endpoint: Endpoint
    report: dict[str, Any]
    sha256: str
    """Full digest of this exact cached combined-report record."""


class MixedRevision(Exception):
    """Entries of one report come from different revisions; nothing can be published."""


@dataclass
class Acquisition:
    endpoint: Endpoint
    cross_faction: bool
    context: CharacterContext | None = None
    """The resolved character the run was for (identity comes from here, not names)."""
    requested: tuple[int, ...] = ()
    """Every encounter the run was asked for, in order; all stay in the coverage."""
    bosses: list[BossAcquisition] = field(default_factory=list)
    stopped: str | None = None
    """Collection stopped; Druid personal data may already cover later comparison gaps."""
    stop_kind: str | None = None
    """"quota-reserve" when a stop kept the finalization reserve, else "quota-reset"."""
    reports: dict[str, ReportSet] = field(default_factory=dict)
    """Filled by `finalize_reports`: the combined report per code, for the snapshot."""
    comparison_order: tuple[int, ...] = ()
    """Planned comparison fetch order; report and snapshot remain in requested order."""
    metadata_order: tuple[int, ...] = ()
    """Completed first-page ranking prefetches, in requested encounter order."""
    encounter_context: bool = False

    def complete_entries(self) -> list[tuple[BossAcquisition, Entry]]:
        out = []
        for boss in self.bosses:
            for e in [boss.subject, *boss.cohort, boss.cross_faction]:
                if e is not None and e.status == "complete":
                    out.append((boss, e))
        return out


def _quota_stop(selection: Selection) -> bool:
    return selection.stop.startswith(tuple(f"{e.__name__}:" for e in _STOPS))


def _acquire_subject(
    run: Run, context: CharacterContext, boss: BossAcquisition, cross_faction: bool
) -> None:
    """Fill `boss` step by step, so a RunStopped leaves everything acquired in place."""
    encounter = boss.encounter_id
    key = cohort_key(run.site, context, encounter)
    boss.key = key
    boss.cross_faction_requested = cross_faction
    want: Faction = context.faction.value
    run.stage = "subject rankings"
    try:
        raw, rows, notes = subject_rankings(run.client, context, key, run.endpoint)
    except _STOPS as error:
        raise RunStopped(f"{type(error).__name__} during {run.stage}: {error}") from error
    boss.subject_raw = raw
    boss.subject_pick = pick_subject(
        rows, notes, class_id=context.class_id.value, category=context.ranking_category
    )
    pick = boss.subject_pick
    if pick.report_code is not None and pick.fight_id is not None:
        server = context.server.value
        boss.subject = Entry(
            "subject",
            str(context.name.value),
            None if server is None else str(server),
            pick.report_code,
            pick.fight_id,
        )
        run.entry(boss.subject, encounter, want)


def _acquire_comparisons(
    run: Run,
    context: CharacterContext,
    boss: BossAcquisition,
    cross_faction: bool,
) -> None:
    encounter = boss.encounter_id
    want: Faction = context.faction.value
    run.stage = "leaderboard selection"
    boss.selection = select_boss(
        run.client,
        run.site,
        context,
        encounter,
        run.verify(encounter),
        endpoint=run.endpoint,
        deep_needs_observed=True,
        **({"prefetched": boss.selection} if boss.selection is not None else {}),
    )
    selection = boss.selection
    boss.metadata = list(selection.metadata)
    if _quota_stop(selection):
        raise RunStopped(f"{selection.stop} during {run.stage}")
    target = int(_live()["deep"])
    verify = run.verify(encounter)
    for c in selection.metadata:
        if sum(1 for e in boss.cohort if e.status == "complete") >= target:
            break
        if c.faction.level != "observed":
            try:
                verdict = verify(c)
            except _STOPS as error:
                raise RunStopped(f"{type(error).__name__} during {run.stage}: {error}") from error
            if verdict.status != "observed" or verdict.faction is not want:
                why = verdict.reason or verdict.status
                if verdict.status == "observed" and verdict.faction is not None:
                    why = f"observed {verdict.faction.value}"
                boss.dropped.append(Dropped(c, f"replacement check: {why}"))
                boss.metadata.remove(c)
                continue
        assert c.report_code is not None and c.fight_id is not None
        entry = Entry("cohort", c.name, c.server, c.report_code, c.fight_id, candidate=c)
        boss.cohort.append(entry)
        run.entry(entry, encounter, want)
        if entry.status != "complete":
            boss.dropped.append(Dropped(c, f"entry {entry.status}: {entry.reason}"))
            boss.metadata.remove(c)
    if not cross_faction:
        return
    first = selection.overall_first
    if first is None or first.report_code is None or first.fight_id is None:
        boss.cross_faction_reason = "the overall #1 has no usable report reference"
        return
    ref = (first.report_code, first.fight_id)
    attempts = [e for e in [boss.subject, *boss.cohort] if e and (e.report_code, e.fight_id) == ref]
    if any(e.status == "complete" for e in attempts):
        boss.cross_faction_applicable = False
        boss.cross_faction_reason = "the overall #1 is already acquired as a same-faction entry"
        return
    current = next((e.verdict for e in reversed(attempts) if e.verdict is not None), None)
    try:
        verdict = current or selection.verdicts.get(1) or verify(first)
    except _STOPS as error:
        raise RunStopped(f"{type(error).__name__} during {run.stage}: {error}") from error
    if verdict.status != "observed" or verdict.faction is None:
        boss.cross_faction_reason = f"faction not observed: {verdict.reason or verdict.status}"
    elif verdict.faction is want:
        boss.cross_faction_applicable = False
        boss.cross_faction_reason = "the overall #1 is the subject's own faction"
    else:
        boss.cross_faction_applicable = True
        boss.cross_faction = Entry(
            "cross_faction", first.name, first.server, first.report_code, first.fight_id, first
        )
        run.entry(boss.cross_faction, encounter, verdict.faction)


def acquire_boss(
    run: Run,
    context: CharacterContext,
    boss: BossAcquisition,
    cross_faction: bool,
) -> None:
    """Preserve the original per-boss flow for Hunter and single-boss acquisitions."""
    _acquire_subject(run, context, boss, cross_faction)
    _acquire_comparisons(run, context, boss, cross_faction)


def _boss_progress(
    progress: Callable[[str], None] | None,
    encounter: int,
    requested: tuple[int, ...],
    stage: str,
) -> None:
    if progress is not None:
        encounters = [e for r in RAIDS for e in load_rules(GAME, f"zones/{r.slug}")["encounters"]]
        names = {int(e["id"]): str(e["name"]) for e in encounters}
        progress(
            f"{stage}: {names.get(encounter, encounter)} "
            f"({requested.index(encounter) + 1}/{len(requested)} bosses)"
        )


def _acquire_spec_view(
    run: Run,
    context: CharacterContext,
    out: Acquisition,
    progress: Callable[[str], None] | None = None,
) -> Acquisition:
    """Personal spec coverage precedes examples; absent personal fights get examples first."""
    for encounter in out.requested:
        _boss_progress(progress, encounter, out.requested, "Fetching personal logs")
        boss = BossAcquisition(encounter)
        out.bosses.append(boss)
        try:
            _acquire_subject(run, context, boss, out.cross_faction)
        except RunStopped as stop:
            out.stopped = f"personal data, encounter {encounter}: {stop}"
            out.stop_kind = "quota-reset"
            break
    if out.stopped is None:
        order = {
            encounter: i
            for i, encounter in enumerate(boss_order(raid_for_zone(context.zone_id).slug))
        }
        comparisons = sorted(
            out.bosses,
            key=lambda b: (
                b.subject is not None and b.subject.status == "complete",
                order[b.encounter_id],
            ),
        )
        out.comparison_order = tuple(b.encounter_id for b in comparisons)
        original_policy = run.client.policy
        try:

            def reserve_policy(extra_fights: int) -> None:
                rate = run.client.last_rate
                if rate is None:
                    raise RunStopped("no budget reading available for comparisons")
                fights = {(e.report_code, e.fight_id) for _, e in out.complete_entries()}
                prospective = len(fights) + extra_fights
                reserve = 2 * run.report_points_bound * prospective
                if run.client.journal is not None:
                    # Finalization can now span quota windows. Reserving the
                    # whole raid can otherwise consume a small account's entire
                    # allowance and prevent any further acquisition on resume.
                    reserve = min(reserve, original_policy.budget_share * rate.limit_per_hour / 2)
                # Lowering the comparison budget cannot spend the finalization reserve.
                # Event pagination still pays against this guard on every request.
                run.client.policy = replace(
                    original_policy,
                    wait_for_reset=False,
                    budget_share=max(
                        0.01, original_policy.budget_share - reserve / rate.limit_per_hour
                    ),
                )

            for boss in out.bosses:
                _boss_progress(progress, boss.encounter_id, out.requested, "Fetching rankings")
                try:
                    reserve_policy(0)
                    _acquire_rankings(run, context, boss)
                    out.metadata_order += (boss.encounter_id,)
                except (*_STOPS, RunStopped) as stop:
                    out.stopped = (
                        f"ranking metadata, encounter {boss.encounter_id}: {stop}; "
                        "budget reserve kept for fresh report finalization"
                    )
                    out.stop_kind = "quota-reserve"
                    break
            for boss in comparisons if out.stopped is None else ():
                _boss_progress(progress, boss.encounter_id, out.requested, "Fetching comparisons")
                try:
                    reserve_policy(int(_live()["deep"]) + int(out.cross_faction))
                    _acquire_comparisons(run, context, boss, out.cross_faction)
                except RunStopped as stop:
                    out.stopped = (
                        f"comparisons, encounter {boss.encounter_id}: {stop}; "
                        "budget reserve kept for fresh report finalization"
                    )
                    out.stop_kind = "quota-reserve"
                    break
        finally:
            run.client.policy = original_policy
    for boss in out.bosses:
        boss.coverage = boss_coverage(boss, out.stopped)
    return out


def _acquire_rankings(run: Run, context: CharacterContext, boss: BossAcquisition) -> None:
    """Keep ranking references across the raid before spending on deep event samples."""
    run.stage = f"ranking metadata, encounter {boss.encounter_id}"
    boss.selection = prefetch_boss(
        run.client, run.site, context, boss.encounter_id, endpoint=run.endpoint
    )
    boss.metadata = list(boss.selection.metadata)


def supports_encounter_context(context: CharacterContext) -> bool:
    """Whole-fight scopes are defined only for the supported new Era raids."""
    return (
        context.zone_id in ENCOUNTER_CONTEXT_ZONES
        and context.partition is not None
        and type(context.partition.id) is int
        and context.partition.id in ENCOUNTER_CONTEXT_PARTITIONS
    )


def acquire(
    client: WclClient,
    store: Cache,
    site: Site,
    context: CharacterContext,
    *,
    endpoint: Endpoint = "client",
    cross_faction: bool = False,
    encounters: tuple[int, ...] | None = None,
    progress: Callable[[str], None] | None = None,
    encounter_context: bool = False,
    derive_views: bool = True,
) -> Acquisition:
    """Acquire every supported boss (or `encounters`), stopping cleanly on point limits."""
    if encounter_context and not supports_encounter_context(context):
        raise ValueError("encounter context requires a supported new Era raid partition")
    run = Run(
        client,
        store,
        site,
        endpoint,
        class_id=context.class_id.value,
        category=context.ranking_category,
        metric=context.ranking_metric,
        encounter_context=encounter_context,
        derive_targets=encounter_context
        and (
            context.zone_id in DERIVED_TARGET_ZONES
            or (derive_views and context.zone_id in DERIVED_VIEW_ZONES)
        ),
        derive_views=derive_views,
    )
    requested = tuple(encounters or boss_order(raid_for_zone(context.zone_id).slug))
    allowed = set(boss_order(raid_for_zone(context.zone_id).slug))
    if any(e not in allowed for e in requested):
        raise ValueError("requested encounter does not belong to the selected raid")
    out = Acquisition(endpoint, cross_faction, context, requested)
    out.encounter_context = encounter_context
    if (context.class_id.value == 2 or context.ranking_category is not None) and len(requested) > 1:
        return _acquire_spec_view(run, context, out, progress)
    for encounter in requested:
        _boss_progress(progress, encounter, requested, "Fetching personal logs and comparisons")
        boss = BossAcquisition(encounter)
        out.bosses.append(boss)
        try:
            acquire_boss(run, context, boss, cross_faction)
        except RunStopped as stop:
            out.stopped = f"encounter {encounter}: {stop}"
            out.stop_kind = "quota-reset"
        boss.coverage = boss_coverage(boss, out.stopped)
        if out.stopped:
            break
    return out


def finalize_reports(run: Run, acquisition: Acquisition) -> dict[str, ReportSet]:
    """Finalize under an independent scope, including callers outside the CLI."""
    journal = run.client.journal
    previous = journal.scope if journal is not None else None
    try:
        if journal is not None:
            journal.scope = "finalization"
        return _finalize_reports(run, acquisition)
    finally:
        if journal is not None and previous is not None:
            journal.scope = previous


def _finalize_reports(run: Run, acquisition: Acquisition) -> dict[str, ReportSet]:
    """Fetch one combined report per code over the exact fight set of its complete entries.

    Network acquisition finalization (never part of the offline writer). Every
    entry of a code must share one revision and the combined answer must have it
    too, contain every selected fight with its encounter, and list each entry's
    player and pet actors with the same identity; otherwise `MixedRevision` or
    `InvalidResponse`, and nothing is recorded. Points or rate limits raise
    `RunStopped`.
    """
    by_code: dict[str, list[tuple[BossAcquisition, Entry]]] = {}
    for boss, entry in acquisition.complete_entries():
        by_code.setdefault(entry.report_code, []).append((boss, entry))
    sets: dict[str, ReportSet] = {}
    for code in sorted(by_code):
        items = by_code[code]
        keys = {e.bundle_key for _, e in items if e.bundle_key is not None}
        revisions = {k.revision for k in keys}
        if len(revisions) != 1 or len(keys) != len({e.fight_id for _, e in items}):
            raise MixedRevision(f"report {code} entries span revisions {sorted(revisions)}")
        revision = revisions.pop()
        encounters: dict[int, int] = {}
        for boss, e in items:
            if encounters.setdefault(e.fight_id, boss.encounter_id) != boss.encounter_id:
                raise InvalidResponse(f"{code} fight {e.fight_id} is claimed by two bosses")
        fight_ids = tuple(sorted(encounters))
        locate = FightKey(run.site, code, revision, fight_ids[0])
        # Validation has an independent journal scope because metadata can change
        # without a revision. Rankings retain their exact acquired API answer;
        # successful historical finalizations also remain resumable. Neither path
        # claims a global point-in-time view across reports.
        run.stage = f"combined report {code} fights {list(fight_ids)}"
        rankings_unavailable = False
        try:
            run.client.ensure_budget(None)
            try:
                report = _final_report(run, code, fight_ids, revision, items)
            except ReportRankingsUnavailable:
                # Never publish the partial answer. A separate successful query
                # must establish metadata, revision, fight and actor identities.
                result = report_query(
                    run.client,
                    REPORT_METADATA_QUERY,
                    {"code": code, "fightIDs": list(fight_ids)},
                    run.endpoint,
                )
                report = (result.data.get("reportData") or {}).get("report")
                rankings_unavailable = True
        except _STOPS as error:
            raise RunStopped(f"{type(error).__name__} during {run.stage}: {error}") from error
        if not isinstance(report, dict) or report.get("code") != code:
            raise ReportInaccessible(f"WCL returned no usable combined report {code}")
        if _int(report.get("revision")) != revision:
            if run.client.journal is not None:
                run.client.journal.forget_report(code)
            raise MixedRevision(
                f"combined report {code} is revision {report.get('revision')!r}, "
                f"entries are {revision}"
            )
        _check_report_set(report, code, encounters, [e for _, e in items], run.policy.class_name)
        if rankings_unavailable:
            reason = f"report rankings unavailable for {code}: WCL internal server error"
            for boss, _ in items:
                boss.coverage["complete"] = False
                reasons = boss.coverage.setdefault("reasons", [])
                if reason not in reasons:
                    reasons.append(reason)
        digest = run.store.put_report_set(locate, fight_ids, run.endpoint, report)
        sets[code] = ReportSet(locate, fight_ids, run.endpoint, report, digest)
    acquisition.reports = sets
    return sets


def _final_report(
    run: Run,
    code: str,
    fight_ids: tuple[int, ...],
    revision: int,
    items: list[tuple[BossAcquisition, Entry]],
) -> Any:
    """Validate independently, retaining exact API evidence rather than splicing it.

    Most report sets contain one fight. Their ranking-bearing acquisition answer
    already contains exactly the needed scope: a fresh ranking-free response can
    validate its metadata. If metadata changed or fights must be combined, fetch
    the original full query. Rankings remain those of the retained API answer,
    never a claim about a common capture time across reports.
    """
    variables = {"code": code, "fightIDs": list(fight_ids)}
    full_query = report_query_for_metric(run.policy.metric)
    saved = run.client.saved_result(full_query, variables, endpoint=run.endpoint)
    if saved is not None:
        return (saved.data.get("reportData") or {}).get("report")
    if len(fight_ids) == 1:
        entry = items[0][1]
        original = (
            run.store.get_bundle(entry.bundle_key, run.endpoint, entry.bundle_sha256)
            if entry.bundle_key is not None and entry.bundle_sha256 is not None
            else None
        )
        if original is not None and "rankings" in original["report"]:
            result = report_query(run.client, REPORT_METADATA_QUERY, variables, run.endpoint)
            fresh = (result.data.get("reportData") or {}).get("report")
            if not isinstance(fresh, dict) or fresh.get("code") != code:
                raise ReportInaccessible(f"WCL returned no usable combined report {code}")
            if _int(fresh.get("revision")) != revision:
                if run.client.journal is not None:
                    run.client.journal.forget_report(code)
                raise MixedRevision(f"combined report {code} revision changed from {revision}")
            retained = original["report"]
            if {k: v for k, v in fresh.items() if k != "rankings"} == {
                k: v for k, v in retained.items() if k != "rankings"
            }:
                return retained
    result = report_query(run.client, full_query, variables, run.endpoint)
    return (result.data.get("reportData") or {}).get("report")


def _check_report_set(
    report: dict[str, Any],
    code: str,
    encounters: dict[int, int],
    entries: list[Entry],
    class_name: str = "Hunter",
) -> None:
    fights = report.get("fights")
    found: dict[int, dict[str, Any]] = {}
    for f in fights or ():
        fid = _int(f.get("id")) if isinstance(f, dict) else None
        if fid is not None:
            found[fid] = f
    if set(found) != set(encounters):
        raise InvalidResponse(
            f"combined report {code} fights {sorted(found)} != {sorted(encounters)}"
        )
    for fid, encounter in encounters.items():
        if _int(found[fid].get("encounterID")) != encounter:
            raise InvalidResponse(f"combined report {code} fight {fid} is another encounter")
    for e in entries:
        actor, why = player_actor(report, e.name, e.server, class_name)
        if actor != e.actor_id:
            raise InvalidResponse(
                f"combined report {code}: {e.name} is not actor {e.actor_id} ({why})"
            )
        if e.actor_id is not None:
            pets, _ = fight_pets(report, found[e.fight_id], e.actor_id)
            confirmed = discover_pets(report, found[e.fight_id], e.actor_id)
            if pets != e.pets or list(confirmed.confirmed) != e.pet_ids:
                raise InvalidResponse(f"combined report {code}: pets of {e.name} differ")


__all__ = [
    "SUBJECT_QUERY",
    "Acquisition",
    "BossAcquisition",
    "Dropped",
    "Entry",
    "MixedRevision",
    "ReportSet",
    "Run",
    "RunStopped",
    "StreamRecord",
    "SubjectPick",
    "acquire",
    "acquire_boss",
    "boss_coverage",
    "boss_order",
    "faction_verdict",
    "fight_pets",
    "finalize_reports",
    "pick_subject",
    "player_actor",
    "subject_rankings",
]
