"""The scoped Naxx DPS and HPS policies are re-proved from raw archive bytes.

Expected values come from the policy evidence; every amount is re-enumerated
here from raw pages with exact rational arithmetic, without analyzer, metric or
freezer code. Each wrong policy must fail where the row exercises it.
"""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from necropsy.analysis.class_catalog import CLASS_NAMES
from necropsy.rules import load_rules
from scripts.check_raid_coverage import (
    EXCLUSION_POLICY_CONDITIONS,
    NO_PRODUCTION_EXCLUSIONS,
    POLICY_CONDITIONS,
    TESTED_PRODUCTION_EXCLUSIONS,
)
from scripts.raw_projection import verify_projection

pytestmark = pytest.mark.golden
REPO = Path(__file__).parents[2]
ZONE = load_rules("classic_era", "zones/naxxramas")
POLICIES = {p["rule"]: p for p in ZONE["ranking_metric_policies"] if p["rule"].startswith("naxx-")}
EFFECTS = {"dps": frozenset({"damage"}), "hps": frozenset({"heal", "absorbed"})}
MINIMUM_ADMITTED = 3
IGNITE = 12654
# The first admitted row with positive owned-unit damage: Frelserboom's Servant of
# Weldon Barov (actor 81) on Maexxna. Hunter and Warlock policies add more.
OWNED_WITNESS = ("g8f9nGyRTpNLMqWm", 9, 442)


def _evidence(rule: str) -> dict[str, Any]:
    evidence: dict[str, Any] = json.loads((REPO / POLICIES[rule]["evidence"]).read_bytes())
    return evidence


ALL_ROWS = [(rule, row) for rule in POLICIES for row in _evidence(rule)["rows"]]


def _encounter(encounter_id: int) -> dict[str, Any]:
    return next(e for e in ZONE["encounters"] if e["id"] == encounter_id)


def _production_exclusions(encounter_id: int) -> frozenset[int]:
    return frozenset(
        int(x["game_id"]) for x in _encounter(encounter_id).get("ranking_exclusions") or ()
    )


def _witnesses() -> list[tuple[int, dict[str, Any]]]:
    """D027 boss-level list witnesses, once each, from every exclusion policy."""
    seen: dict[tuple[str, str, int, int], tuple[int, dict[str, Any]]] = {}
    for rule, policy in POLICIES.items():
        for row in _evidence(rule).get("list_witnesses", ()):
            key = (row["archive"]["path"], row["report"], row["fight"], row["actor"])
            seen.setdefault(key, (policy["scope"]["encounter_id"], row))
    return list(seen.values())


WITNESSES = _witnesses()


def _read(z: zipfile.ZipFile, name: str) -> Any:
    # Published numbers stay text so their declared precision survives.
    return json.loads(z.read(name), parse_float=str)


def _key(event: dict[str, Any]) -> str:
    return json.dumps(event, sort_keys=True, separators=(",", ":"))


def _stream_pages(
    z: zipfile.ZipFile,
    snapshot: dict[str, Any],
    fight: dict[str, Any],
    report: dict[str, Any],
    stream: dict[str, Any],
) -> list[dict[str, Any]]:
    """Pages bound to the snapshot's stream identity, in order, with a closed chain."""
    folder = f"events/{report['code']}/fight_{fight['id']}/{stream['role']}_{stream['actor_id']}_"
    names = sorted(
        n
        for n in z.namelist()
        if n.startswith(folder)
        and re.fullmatch(rf"{re.escape(stream['direction'])}_\d+\.json", n.rsplit("/", 1)[-1])
    )
    identity = stream["identity"]
    if "derivation" in stream:
        verify_projection(z, snapshot, stream, report)
        identity = stream["derivation"]["parent"]
    assert identity is not None, "a derived stream needs a derivation-aware raw check"
    assert identity["start_time"] == fight["startTime"] and identity["end_time"] == fight["endTime"]
    assert identity["revision"] == report["revision"] and identity["code"] == report["code"]
    assert names and stream["pages"] == [hashlib.sha256(z.read(n)).hexdigest() for n in names]
    rows: list[dict[str, Any]] = []
    floor = fight["startTime"]
    for index, name in enumerate(names):
        page = _read(z, name)
        last = index == len(names) - 1
        assert (page["nextPageTimestamp"] is None) is last, name
        assert all(floor <= e["timestamp"] <= fight["endTime"] for e in page["data"]), name
        if not last:
            floor = page["nextPageTimestamp"]
        rows.extend(page["data"])
    return rows


def _consistent(total: int, duration: int, published: str) -> bool:
    decimals = len(published.split(".")[1]) if "." in published else 0
    return abs(Fraction(total) * 1000 / duration - Fraction(published)) < Fraction(1, 10**decimals)


def _owned_units(
    listing: Any,
    fight: dict[str, Any],
    actors: dict[int, dict[str, Any]],
    actor: int,
    absent: frozenset[int] = frozenset(),
) -> set[int]:
    """The actor's owned units: an explicit listing that both catalogs confirm.

    A missing listing is unknown ownership, never an empty one; an empty list is
    accepted only when it is present and every catalog agrees. ABSENT are catalog
    pets the caller has shown never appear in this fight (D022).
    """
    assert isinstance(listing, list), "missing explicit owned-unit listing"
    ids = []
    for unit in listing:
        assert type(unit.get("id")) is int and unit["id"] > 0, unit
        assert type(unit.get("petOwner")) is int and unit["petOwner"] == actor, unit
        assert actors[unit["id"]].get("petOwner") == actor, unit
        assert actors[unit["id"]].get("gameID") == unit.get("gameID"), unit
        ids.append(unit["id"])
    assert len(ids) == len(set(ids)), "duplicate owned-unit listing"
    assert all(type(p.get("petOwner")) is int for p in fight["friendlyPets"])
    in_fight = {p["id"] for p in fight["friendlyPets"] if p["petOwner"] == actor}
    in_catalog = {a for a, v in actors.items() if v.get("petOwner") == actor}
    assert not absent & {p["id"] for p in fight["friendlyPets"]}, "an absent pet is listed"
    assert set(ids) == in_fight == in_catalog - absent, "owned-unit listings disagree"
    return set(ids)


def _measure(
    archive: dict[str, Any],
    row: dict[str, Any],
    excluded_ids: frozenset[int] = frozenset(),
    metric: str = "dps",
    count_absorbed: bool = True,
) -> dict[str, Any]:
    effects = EFFECTS[metric]
    path = REPO / archive["path"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == archive["sha256"]
    with zipfile.ZipFile(path) as z:
        snapshot = json.loads(z.read("necropsy-snapshot.json"))
        report = _read(z, f"reports/{row['report']}/bundle.json")["reportData"]["report"]
        fight = next(f for f in report["fights"] if f["id"] == row["fight"])
        actor = row["actor"]
        actors = {a["id"]: a for a in report["masterData"]["actors"]}
        folders = {
            n.rsplit("/", 1)[0]
            for n in z.namelist()
            if n.startswith(f"events/{row['report']}/fight_{row['fight']}/player_{actor}_")
        }
        assert len(folders) == 1, folders
        listing_name = f"{folders.pop()}/pets.json"
        listing = _read(z, listing_name) if listing_name in z.namelist() else None
        absent = frozenset(p["pet"] for p in row.get("catalog_pets_out_of_scope", ()))
        active = frozenset(u["unit"] for u in row.get("fight_active_catalog_units", ()))
        scope_events: list[dict[str, Any]] = []
        if absent or active:
            # D022: a catalog pet is out of scope only if the fight's encounter-All
            # pages never name it. D028: one they do name is the owner's unit there.
            prefix = f"events/{row['report']}/fight_{row['fight']}/encounter/"
            pages = sorted(n for n in z.namelist() if n.startswith(prefix))
            assert pages
            for name in pages:
                scope_events.extend(_read(z, name)["data"])
            named = {i for e in scope_events for i in (e.get("sourceID"), e.get("targetID"))}
            assert not absent & named
            assert active <= named
            assert all(
                actors[u]["type"] == "Pet" and actors[u]["petOwner"] == actor for u in active
            )
        owned = _owned_units(listing, fight, actors, actor, absent | active)
        details = [
            p
            for role in report["playerDetails"]["data"]["playerDetails"].values()
            for p in role
            if p["id"] == actor
        ]
        known = {actor} | owned | active
        observations = []
        for stream in snapshot["streams"]:
            if (stream["report"], stream["fight"]) != (row["report"], row["fight"]):
                continue
            if stream["actor_id"] not in known - active:
                continue
            counter: Counter[str] = Counter()
            for event in _stream_pages(z, snapshot, fight, report, stream):
                if event.get("type") not in effects or event.get("sourceID") != stream["actor_id"]:
                    continue
                assert type(event["targetID"]) is int and type(event["amount"]) is int
                assert event["amount"] >= 0
                counter[_key(event)] += 1
            observations.append(counter)
        directions = {
            (s["actor_id"], s["direction"])
            for s in snapshot["streams"]
            if (s["report"], s["fight"]) == (row["report"], row["fight"]) and s["actor_id"] in known
        }
        assert directions == {(a, d) for a in known - active for d in ("source", "target")}
        merged: Counter[str] = Counter()
        for counter in observations:
            merged |= counter  # maximum multiplicity: a row seen in both directions counts once
        for event in scope_events:  # D028: each page event once, no requested stream
            if event.get("type") in effects and event.get("sourceID") in active:
                assert _key(event) not in merged
                merged[_key(event)] += 1
        events = [(json.loads(k), n) for k, n in merged.items()]
        # D033: each Ignite tick in the encounter-All pages is split equally (floor)
        # among the Fire-spec mages with a fire-school crit on its target instance,
        # the remainder to the logged source if it shares, else the lowest ID.
        fire = {
            p["id"]
            for role in report["playerDetails"]["data"]["playerDetails"].values()
            for p in role
            if p["type"] == "Mage" and any(s["spec"] == "Fire" for s in p.get("specs", ()))
        } & set(fight["friendlyPlayers"])
        split = metric == "dps" and (
            actor in fire or any(e.get("abilityGameID") == IGNITE for e, _ in events)
        )
        shares: list[tuple[dict[str, Any], int]] = []
        if split:
            prefix = f"events/{row['report']}/fight_{row['fight']}/encounter/all_"
            ticks_scope = [
                e
                for name in sorted(n for n in z.namelist() if n.startswith(prefix))
                for e in _read(z, name)["data"]
            ]
            assert ticks_scope
            fire_school = {
                a["gameID"] for a in report["masterData"]["abilities"] if a["type"] == "4"
            }
            pool: dict[tuple[Any, Any], set[int]] = {}
            for e in ticks_scope:
                if (
                    e.get("type") == "damage"
                    and e.get("hitType") == 2
                    and e["sourceID"] in fire
                    and e["abilityGameID"] in fire_school - {IGNITE}
                ):
                    pool.setdefault((e["targetID"], e.get("targetInstance")), set()).add(
                        e["sourceID"]
                    )
            for e in ticks_scope:
                if e.get("type") != "damage" or e.get("abilityGameID") != IGNITE:
                    continue
                members = pool.get((e["targetID"], e.get("targetInstance"))) or {e["sourceID"]}
                if actor in members:
                    amount = e["amount"] + e.get("absorbed", 0)
                    share, rest = divmod(amount, len(members))
                    holder = e["sourceID"] if e["sourceID"] in members else min(members)
                    shares.append((e, share + (rest if actor == holder else 0)))
        board = _read(z, row["leaderboard_member"])
        page = next(p for p in board["pages"] if p["page"] == row["page"])
        published = page["characterRankings"]["rankings"][row["row"]]
        friendly = set(fight["friendlyPlayers"]) | {p["id"] for p in fight["friendlyPets"]} | known
        raiders = friendly - known
        windows: dict[int, list[tuple[int, int]]] = {}
        if metric == "dps" and any(e["targetID"] in raiders for e, _ in [*events, *shares]):
            # D031: damage to another raider counts only while Chains of Kel'Thuzad
            # (28410) mind-controls it, per the fight's encounter-All pages.
            if not scope_events:
                prefix = f"events/{row['report']}/fight_{row['fight']}/encounter/"
                for name in sorted(n for n in z.namelist() if n.startswith(prefix)):
                    scope_events.extend(_read(z, name)["data"])
            assert scope_events
            started: dict[int, int] = {}
            for e in sorted(scope_events, key=lambda e: e["timestamp"]):
                if e.get("abilityGameID") != 28410 or e.get("targetID") not in raiders:
                    continue
                if e["type"] in ("applydebuff", "applybuff"):
                    started.setdefault(e["targetID"], e["timestamp"])
                elif e["type"] in ("removedebuff", "removebuff"):
                    windows.setdefault(e["targetID"], []).append(
                        (started.pop(e["targetID"]), e["timestamp"])
                    )
            for t, begin in started.items():
                windows.setdefault(t, []).append((begin, fight["endTime"]))
    by_target: Counter[int] = Counter()
    by_source: Counter[int] = Counter()
    controlled = outside = logged = 0
    logged_targets: Counter[int] = Counter()

    def worth(event: dict[str, Any]) -> int:
        """D032: DPS counts damage a shield absorbed (`absorbed`) as damage done."""
        if metric != "dps" or not count_absorbed:
            return int(event["amount"])
        absorbed = event.get("absorbed", 0)
        assert type(absorbed) is int and absorbed >= 0
        return int(event["amount"]) + absorbed

    for event, n in events:
        by_source[event["sourceID"]] += worth(event) * n
        if split and event.get("abilityGameID") == IGNITE:
            logged += worth(event) * n
            logged_targets[actors[event["targetID"]].get("gameID")] += worth(event) * n
            continue
        if event["targetID"] in raiders and metric == "dps":
            hit = event["timestamp"]
            if any(a <= hit <= b for a, b in windows.get(event["targetID"], ())):
                controlled += worth(event) * n
            else:
                outside += worth(event) * n
        elif event["targetID"] not in known:
            by_target[actors[event["targetID"]].get("gameID")] += worth(event) * n
    raw = sum(by_source.values())
    marked = credit = 0
    if metric == "hps":
        # HPS: every effect on a friendly recipient, the actor itself included; no
        # target exclusions. Overheal is never in "amount".
        assert not excluded_ids
        # D030: a recipient the event marks friendly (a mind-controlled NPC) counts too.
        assert all(type(e.get("targetIsFriendly", False)) is bool for e, _ in events)
        ranked = sum(
            e["amount"] * n
            for e, n in events
            if e["targetID"] in friendly or e.get("targetIsFriendly") is True
        )
        marked = sum(
            e["amount"] * n
            for e, n in events
            if e["targetID"] not in friendly and e.get("targetIsFriendly") is True
        )
        totals = {"raw": raw, "self": 0, "excluded": raw - ranked, "ranked": ranked}
    else:
        for e, share in shares:
            if e["targetID"] in raiders:
                hit = e["timestamp"]
                if any(a <= hit <= b for a, b in windows.get(e["targetID"], ())):
                    credit += share
            elif e["targetID"] not in known:
                if actors[e["targetID"]].get("gameID") not in excluded_ids:
                    credit += share
        others = sum(by_target.values())
        excluded = sum(v for g, v in by_target.items() if g in excluded_ids)
        ranked = others - excluded + controlled + credit
        self_damage = raw - others - controlled - outside - logged
        totals = {"raw": raw, "self": self_damage, "excluded": excluded, "ranked": ranked}
        if outside:
            totals["friendly"] = outside
        if split:
            totals["ignite"] = logged
    return {
        "marked_friendly": marked,
        "controlled": controlled,
        "outside": outside,
        "details": details,
        "owned": sorted(owned),
        "totals": totals,
        "absorbed": sum(e["amount"] * n for e, n in events if e["type"] == "absorbed"),
        "overheal": sum(e.get("overheal", 0) * n for e, n in events if e["type"] == "heal"),
        "owned_damage": sum(v for s, v in by_source.items() if s != actor),
        "by_target": by_target,
        "ignite_credit": credit,
        "ignite_logged": sum(v for g, v in logged_targets.items() if g not in excluded_ids),
        "duration_ms": fight["endTime"] - fight["startTime"],
        "published": published,
    }


@pytest.mark.parametrize("rule", list(POLICIES))
def test_policy_scope_matches_its_frozen_evidence(rule: str) -> None:
    policy = POLICIES[rule]
    evidence = _evidence(rule)
    assert evidence["rule"] == rule and evidence["scope"] == policy["scope"]
    encounter = policy["scope"]["encounter_id"]
    if TESTED_PRODUCTION_EXCLUSIONS in policy["conditions"]:
        # D027: the exact production list, exercised by boss-level witnesses.
        assert set(policy["conditions"]) == EXCLUSION_POLICY_CONDITIONS
        listed = _production_exclusions(encounter)
        assert listed and sorted(listed) == policy["tested_exclusions"]
        assert evidence["tested_exclusions"] == policy["tested_exclusions"]
        witnesses = evidence["list_witnesses"]
        assert len(witnesses) >= MINIMUM_ADMITTED
        assert all(w["totals"]["excluded"] > 0 for w in witnesses)
        assert all(r["excluded_game_ids"] == policy["tested_exclusions"] for r in evidence["rows"])
    elif policy["scope"]["metric"] == "hps":
        # D029: production lists name damage targets; HPS takes none at any boss.
        assert set(policy["conditions"]) == POLICY_CONDITIONS["hps"]
        assert "tested_exclusions" not in policy
    else:
        assert set(policy["conditions"]) == POLICY_CONDITIONS["dps"]
        # The no-exclusions condition holds in the production rules this policy sits beside.
        assert NO_PRODUCTION_EXCLUSIONS in policy["conditions"]
        assert not _production_exclusions(encounter)
    rows, refusals = evidence["rows"], evidence["refusals"]
    counts = evidence["dispositions"]
    assert counts["n"] == counts["k"] + counts["r"] + counts["c"]
    assert (counts["k"], counts["r"], counts["c"]) == (len(rows), len(refusals), 0)
    assert counts["k"] >= MINIMUM_ADMITTED
    assert any(r["kind"] != "subject" for r in rows)
    assert len({(r["report"], r["fight"], r["actor"]) for r in rows}) == len(rows)
    assert all(r["purpose"] == "policy-scope" for r in rows)
    for r in [*rows, *refusals]:
        assert (r["faction"], r["faction_status"]) == (policy["scope"]["faction"], "observed")
    assert f"{counts['k']} admitted of {counts['n']} in-scope" in policy["validated"]


@pytest.mark.parametrize(
    ("rule", "row"), ALL_ROWS, ids=lambda v: v if isinstance(v, str) else v["id"]
)
def test_published_amount_matches_raw_owner_and_owned_unit_effects(
    rule: str, row: dict[str, Any]
) -> None:
    policy = POLICIES[rule]
    scope = policy["scope"]
    hps = scope["metric"] == "hps"
    listed = frozenset() if hps else _production_exclusions(scope["encounter_id"])
    m = _measure(_evidence(rule)["archive"], row, listed, scope["metric"])
    class_name = CLASS_NAMES[scope["class_id"]]
    externals = load_rules("classic_era", "externals")["factions"]
    faction = {int(k) for k, v in externals.items() if v == scope["faction"]}
    assert m["details"] and all(d["type"] == class_name for d in m["details"])
    assert {d["combatantInfo"]["factionID"] for d in m["details"]} <= faction
    assert {d["name"] for d in m["details"]} == {row["player"]}
    assert m["owned"] == row["owned_actor_ids"]
    if _evidence(rule)["version"] == 1 and not hps:
        # Frozen before D032 (C1): its totals leave out damage a shield absorbed.
        # D032 must not move its ranked amount.
        old = _measure(_evidence(rule)["archive"], row, listed, "dps", count_absorbed=False)
        assert old["totals"] == row["totals"]
        assert m["totals"]["ranked"] == row["totals"]["ranked"]
    else:
        assert m["totals"] == row["totals"]
    published = m["published"]
    assert (
        published["report"]["code"],
        published["report"]["fightID"],
        published["name"],
        published["server"]["name"],
        published["class"],
        published["spec"],
    ) == (row["report"], row["fight"], row["player"], row["realm"], class_name, scope["category"])
    amount, duration = str(published["amount"]), m["duration_ms"]
    assert int(published["duration"]) == duration == row["duration_ms"]
    assert amount == row["published"]
    ranked = m["totals"]["ranked"]
    assert str(Fraction(ranked) * 1000 / duration - Fraction(amount)) == row["residual"]
    assert _consistent(ranked, duration, amount)
    # Each wrong policy must fail on its own.
    assert not _consistent(ranked, duration + 1000, amount)
    if m["owned_damage"]:
        assert not _consistent(ranked - m["owned_damage"], duration, amount)
    if hps:
        if m["totals"]["excluded"]:
            assert not _consistent(ranked + m["totals"]["excluded"], duration, amount)
        if m["marked_friendly"]:
            assert not _consistent(ranked - m["marked_friendly"], duration, amount)
        if m["overheal"]:
            assert not _consistent(ranked + m["overheal"], duration, amount)
        if m["absorbed"]:
            assert not _consistent(ranked - m["absorbed"], duration, amount)
        return
    if m["totals"]["self"]:
        assert not _consistent(m["totals"]["raw"], duration, amount)
    if m["totals"]["excluded"]:
        assert not _consistent(ranked + m["totals"]["excluded"], duration, amount)
    if m["outside"]:  # D031: friendly damage outside mind control is never ranked
        assert not _consistent(ranked + m["outside"], duration, amount)
    if m["controlled"]:
        assert not _consistent(ranked - m["controlled"], duration, amount)
    if m["ignite_credit"] != m["ignite_logged"]:  # D033: the logged Ignite owner is wrong
        logged_rule = ranked - m["ignite_credit"] + m["ignite_logged"]
        assert not _consistent(logged_rule, duration, amount)
    bosses = set(_encounter(policy["scope"]["encounter_id"])["boss_game_ids"])
    others = {g: v for g, v in m["by_target"].items() if g not in bosses and v}
    if others:
        largest = max(others.values())
        assert not _consistent(ranked - largest, duration, amount)


@pytest.mark.parametrize(
    ("encounter", "row"), WITNESSES, ids=lambda v: v["id"] if isinstance(v, dict) else str(v)
)
def test_a_list_witness_matches_with_the_production_list_and_not_without(
    encounter: int, row: dict[str, Any]
) -> None:
    listed = _production_exclusions(encounter)
    m = _measure(row["archive"], row, listed)
    assert m["totals"] == row["totals"] and m["totals"]["excluded"] > 0
    published = m["published"]
    assert (published["name"], published["server"]["name"]) == (row["player"], row["realm"])
    amount, duration = str(published["amount"]), m["duration_ms"]
    assert int(published["duration"]) == duration and amount == row["published"]
    assert _consistent(m["totals"]["ranked"], duration, amount)
    assert not _consistent(m["totals"]["ranked"] + m["totals"]["excluded"], duration, amount)


def test_every_wrong_policy_is_exercised_by_some_admitted_row() -> None:
    """Mutations that a row cannot exercise are named here instead of claimed."""
    measured = {
        (row["report"], row["fight"]): _measure(_evidence(rule)["archive"], row)
        for rule, row in ALL_ROWS
        if POLICIES[rule]["scope"]["metric"] == "dps"
    }
    self_damage = [k for k, m in measured.items() if m["totals"]["self"]]
    owned = [(k, m["owned_damage"]) for k, m in measured.items() if m["owned_damage"]]
    assert (OWNED_WITNESS[:2], OWNED_WITNESS[2]) in owned
    assert self_damage
    multi_target = [
        k for k, m in measured.items() if len([v for v in m["by_target"].values() if v]) > 1
    ]
    assert multi_target
    assert any(m["ignite_credit"] != m["ignite_logged"] for m in measured.values())  # D033


def test_every_wrong_hps_policy_is_exercised_by_some_admitted_row() -> None:
    """Overheal, absorbs and owned-unit healing each decide some HPS row."""
    measured = [
        _measure(_evidence(rule)["archive"], row, frozenset(), "hps")
        for rule, row in ALL_ROWS
        if POLICIES[rule]["scope"]["metric"] == "hps"
    ]
    assert measured
    assert any(m["overheal"] for m in measured)
    assert any(m["absorbed"] for m in measured)
    assert any(m["owned_damage"] for m in measured)  # owned units' healing
    assert any(m["marked_friendly"] for m in measured)  # D030 mind-controlled NPCs


def _witness_inputs() -> tuple[Any, dict[str, Any], dict[int, dict[str, Any]], int]:
    rule, row = next(
        (rule, row)
        for rule, row in ALL_ROWS
        if (row["report"], row["fight"]) == OWNED_WITNESS[:2]
        and POLICIES[rule]["scope"]["metric"] == "dps"
    )
    archive = _evidence(rule)["archive"]
    with zipfile.ZipFile(REPO / archive["path"]) as z:
        report = _read(z, f"reports/{row['report']}/bundle.json")["reportData"]["report"]
        name = next(
            n
            for n in z.namelist()
            if n.startswith(f"events/{row['report']}/fight_{row['fight']}/player_{row['actor']}_")
            and n.endswith("/pets.json")
        )
        listing = _read(z, name)
    fight = next(f for f in report["fights"] if f["id"] == row["fight"])
    return listing, fight, {a["id"]: a for a in report["masterData"]["actors"]}, row["actor"]


def test_owned_units_come_from_an_explicit_agreeing_listing() -> None:
    listing, fight, actors, actor = _witness_inputs()
    assert _owned_units(listing, fight, actors, actor) == {81}
    foreign = [{**listing[0], "petOwner": actor + 1}]
    wrong_game = [{**listing[0], "gameID": listing[0]["gameID"] + 1}]
    for bad in (None, [], foreign, wrong_game, [*listing, *listing]):
        with pytest.raises(AssertionError):
            _owned_units(bad, fight, actors, actor)
