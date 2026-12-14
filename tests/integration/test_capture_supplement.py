"""The follow-up supplement orchestrator against a fake Warcraft Logs (D023, 08.5)."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from necropsy.snapshot.archive import VerifiedArchive, load_entries_manifest
from necropsy.snapshot.supplement import Candidate, Supplement, read_supplement
from necropsy.snapshot.v1_writer import Written
from necropsy.wcl.cache import Cache
from scripts import capture_supplement as cs
from scripts import comparison_followup as followup
from tests.integration.test_encounter_snapshot import NaxxEncounterWcl, _naxx_capture
from tests.integration.test_live_snapshot import _client
from tests.unit.test_wcl_acquire import PATCHWERK, Player

CONFIGURATION = {
    "class": "Hunter",
    "category": "Marksmanship",
    "metric": "dps",
    "faction": "Alliance",
}


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Written:
    """A Marksmanship Patchwerk capture: Ally0-Ally2 complete comparisons."""
    written: Written = _naxx_capture(
        tmp_path_factory.mktemp("source") / "capture", True, "Marksmanship"
    )
    return written


def _register(tmp: Path, source: Written, **cell: Any) -> Path:
    entry: dict[str, Any] = {
        "configuration": CONFIGURATION,
        "encounter_id": PATCHWERK,
        "boss": "Patchwerk",
        "archive": {"path": source.archive.as_posix(), "sha256": source.sha256},
        "admitted": [{"report": "RAlly0", "fight": 3, "player": "Ally0", "realm": "Whitemane"}],
        "minimum": 3,
        "needs_followup": True,
        "followup": "more-comparisons",
        **cell,
    }
    path = tmp / "register.json"
    path.write_text(json.dumps({"minimum": 3, "cells": [entry]}), encoding="utf-8")
    return path


@pytest.fixture
def judged(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    """Stub admission: refuse the names in `refuse`, admit everyone else; record calls."""
    seen: dict[str, Any] = {"refuse": set(), "calls": [], "after": None}

    def admit(plan: cs.Plan, written: Written, c: Candidate) -> tuple[str, str | None]:
        seen["calls"].append(c.name)
        if seen["after"] is not None:
            seen["after"](c)
        if c.name in seen["refuse"]:
            return "refused", "pets.json missing: ownerless guardian"
        return "admitted", None

    monkeypatch.setattr(cs, "admit", admit)
    yield seen


def _run(
    tmp: Path,
    source: Written,
    fake: NaxxEncounterWcl,
    *,
    limit: int = 5,
    rows_limit: int = 20,
    resume: bool = False,
    register: Path | None = None,
) -> Written:
    plan = cs.preflight(register or _register(tmp, source), CONFIGURATION, PATCHWERK, [])
    client = _client(fake)
    try:
        return cs.capture(
            plan,
            client,
            Cache(tmp / "cache"),
            tmp / "out",
            limit=limit,
            rows_limit=rows_limit,
            endpoint="client",
            resume=resume,
        )
    finally:
        client.close()


@dataclass
class QuotaWcl(NaxxEncounterWcl):
    """Answers 429 to every request once `quota_after` requests were made."""

    quota_after: int | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.quota_after is not None and len(self.requests) >= self.quota_after:
            self.requests.append(json.loads(request.content))
            return httpx.Response(429, headers={"Retry-After": "1"})
        return super().__call__(request)


def _fake(names: Sequence[str | Player], **players: Player) -> QuotaWcl:
    return QuotaWcl(
        [n if isinstance(n, Player) else players.get(n) or Player(n) for n in names],
        Player("Haplina"),
    )


def _read(written: Written) -> Supplement:
    with VerifiedArchive(written.archive, entries=load_entries_manifest(written.entries)) as a:
        return read_supplement(a)


def _codes(fake: NaxxEncounterWcl) -> set[str]:
    return {r["variables"].get("code") for r in fake.requests} - {None}


ALLIES = [f"Ally{i}" for i in range(8)]


@pytest.fixture
def tmp(tmp_path: Path) -> Path:
    (tmp_path / "cache").mkdir()
    (tmp_path / "out").mkdir()
    return tmp_path


def test_minimum_met_stops_at_the_first_sufficient_candidate(
    tmp: Path, source: Written, judged: dict[str, Any]
) -> None:
    fake = _fake(ALLIES)
    s = _read(_run(tmp, source, fake))
    assert s.stop == "minimum-met" and s.source_admitted == 1
    assert [(r.name, r.status) for r in s.ledger] == [
        ("Ally0", "retained-in-source"),
        ("Ally1", "retained-in-source"),
        ("Ally2", "retained-in-source"),
        ("Ally3", "captured-here"),
        ("Ally4", "captured-here"),
    ]
    assert [(c.name, c.admission) for c in s.candidates] == [
        ("Ally3", "admitted"),
        ("Ally4", "admitted"),
    ]
    assert (s.budget.attempted, s.budget.captured, s.budget.rows_examined) == (2, 2, 5)
    assert "RAlly5" not in _codes(fake)  # nothing past the minimum is fetched
    assert not (tmp / "out" / cs.STATE).exists()


def test_a_refused_guardian_is_kept_and_the_next_candidate_is_tried(
    tmp: Path, source: Written, judged: dict[str, Any]
) -> None:
    judged["refuse"] = {"Ally3"}
    s = _read(_run(tmp, source, _fake(ALLIES)))
    assert s.stop == "minimum-met"
    assert [(c.name, c.admission, c.reason) for c in s.candidates] == [
        ("Ally3", "refused", "pets.json missing: ownerless guardian"),
        ("Ally4", "admitted", None),
        ("Ally5", "admitted", None),
    ]
    assert s.budget.attempted == 3


def test_a_moved_rank_is_recognised_by_identity(
    tmp: Path, source: Written, judged: dict[str, Any]
) -> None:
    s = _read(_run(tmp, source, _fake(["Ally3", "Ally2", "Ally0", "Ally4", "Ally1", "Ally5"])))
    assert [(r.row, r.name, r.status) for r in s.ledger] == [
        (0, "Ally3", "captured-here"),
        (1, "Ally2", "retained-in-source"),
        (2, "Ally0", "retained-in-source"),
        (3, "Ally4", "captured-here"),
    ]


def test_an_exhausted_leaderboard_stops_with_every_row_examined(
    tmp: Path, source: Written, judged: dict[str, Any]
) -> None:
    judged["refuse"] = {"Ally3", "Ally4"}
    horde = Player("Orcy", faction_code=0, guild=None)
    again = Player("Ally3", report="Again")  # the same player ranked twice, other report
    fake = _fake(["Ally0", "Orcy", "Ally3", again, "Ally4"], Orcy=horde)
    s = _read(_run(tmp, source, fake))
    assert s.stop == "exhausted"
    assert [(r.name, r.status, r.reason) for r in s.ledger] == [
        ("Ally0", "retained-in-source", None),
        ("Orcy", "skipped", "observed Horde"),
        ("Ally3", "captured-here", None),
        ("Ally3", "skipped", "repeated identity"),
        ("Ally4", "captured-here", None),
    ]


def test_the_attempt_and_row_limits_stop_the_walk(
    tmp: Path, source: Written, judged: dict[str, Any]
) -> None:
    judged["refuse"] = set(ALLIES)
    s = _read(_run(tmp, source, _fake(ALLIES), limit=1))
    assert (s.stop, s.budget.attempted, s.budget.limit) == ("limit", 1, 1)
    other = tmp / "rows"
    (other / "cache").mkdir(parents=True)
    (other / "out").mkdir()
    s = _read(_run(other, source, _fake(ALLIES), rows_limit=4))
    assert (s.stop, s.budget.rows_examined) == ("rows-limit", 4)


def test_a_quota_stop_resumes_without_charging_the_slot_twice(
    tmp: Path, source: Written, judged: dict[str, Any]
) -> None:
    fake = _fake(ALLIES)

    def stop_soon(c: Candidate) -> None:
        if c.name == "Ally3":  # verify and the bundle of the next candidate still answer
            fake.quota_after = len(fake.requests) + 2

    judged["after"] = stop_soon
    with pytest.raises(cs.QuotaStop):
        _run(tmp, source, fake)
    state = json.loads((tmp / "out" / cs.STATE / "state.json").read_text(encoding="utf-8"))
    assert state["reserved"] == [1, 4]
    assert [r["name"] for r in state["ledger"] if r["status"] == "captured-here"] == ["Ally3"]
    assert list((tmp / "out").glob("*.zip")) == []
    judged["after"], fake.quota_after = None, None
    s = _read(_run(tmp, source, fake, resume=True))
    assert s.stop == "minimum-met"
    assert (s.budget.attempted, [c.name for c in s.candidates]) == (2, ["Ally3", "Ally4"])
    assert judged["calls"].count("Ally3") == 2  # its admission is not judged twice
    # The resumed slot is the reserved one: Ally4 is charged once.


def test_a_report_generation_change_under_a_captured_candidate_refuses(
    tmp: Path, source: Written, judged: dict[str, Any]
) -> None:
    shared = {n: Player(n, report="Shared", fight=f) for n, f in (("Ally3", 3), ("Ally4", 4))}
    fake = _fake(ALLIES, **shared)

    def revise(c: Candidate) -> None:
        if c.name == "Ally3":
            fake.revisions["Shared"] = [5]

    judged["after"] = revise
    with pytest.raises(cs.Refused, match="changed generation"):
        _run(tmp, source, fake)
    assert list((tmp / "out").glob("*.zip")) == []


@pytest.mark.parametrize(
    "change,match",
    [
        ({"archive": {"path": "missing.zip", "sha256": "0" * 64}}, "differs from the register"),
        ({"followup": None}, "no comparison follow-up"),
        ({"followup": "admission-missing"}, "no comparison follow-up"),
        ({"minimum": 2}, "another minimum"),
        (
            {
                "admitted": [
                    {"report": f"RAlly{i}", "fight": 3, "player": f"Ally{i}", "realm": "Whitemane"}
                    for i in range(3)
                ]
            },
            "already has 3 admitted",
        ),
        ({"encounter_id": 51107}, "no single cell"),
    ],
)
def test_a_stale_or_unneeded_register_is_refused_before_any_request(
    tmp: Path, source: Written, change: dict[str, Any], match: str
) -> None:
    fake = _fake(ALLIES)
    with pytest.raises(cs.Refused, match=match):
        _run(tmp, source, fake, register=_register(tmp, source, **change))
    assert fake.requests == []


def test_a_chain_must_continue_the_same_cell_in_order(
    tmp: Path, source: Written, judged: dict[str, Any]
) -> None:
    judged["refuse"] = set(ALLIES)
    first = _run(tmp, source, _fake(ALLIES), limit=1)
    register = tmp / "register.json"
    plan = cs.preflight(register, CONFIGURATION, PATCHWERK, [first.archive])
    assert plan.source.chain == (first.sha256,)
    assert plan.known[followup.identity("Ally3", "Whitemane")] == "attempted-in-chain"
    other = _register(tmp / "out", source)
    with pytest.raises(cs.Refused, match="another cell, source, register or chain order"):
        cs.preflight(other, CONFIGURATION, PATCHWERK, [first.archive, first.archive])


def test_the_command_line_refuses_without_signing_in(tmp: Path, source: Written) -> None:
    register = _register(tmp, source, followup=None)
    args = [str(register), "--class", "Hunter", "--spec", "Marksmanship", "--metric", "dps"]
    args += ["--faction", "Alliance", "--encounter", str(PATCHWERK), "--limit", "2"]
    args += ["--rows-limit", "9", "--cache", str(tmp / "cache"), "--out", str(tmp / "out")]
    args += ["--outcome-json", str(tmp / "outcome.json")]
    assert cs.main(args) == 1
    receipt = json.loads((tmp / "outcome.json").read_bytes())
    assert (receipt["exit_code"], receipt["stop_class"], receipt["snapshot"]) == (
        1,
        "refused",
        None,
    )
    assert receipt["checkpoint_sha256"] is None and receipt["out"] == str(tmp / "out")


@pytest.mark.parametrize(
    ("refuse", "quota", "code", "stop"),
    [
        (set(), False, 0, "none"),
        (set(ALLIES), False, 4, "source-limit"),
        (set(), True, 3, "quota-reset"),
    ],
)
def test_the_command_line_writes_the_runners_receipt(
    tmp: Path,
    source: Written,
    judged: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    refuse: set[str],
    quota: bool,
    code: int,
    stop: str,
) -> None:
    from necropsy.wcl import auth, credentials

    fake = _fake(ALLIES)
    judged["refuse"] = refuse
    if quota:
        judged["after"] = lambda c: setattr(fake, "quota_after", len(fake.requests))
    monkeypatch.setattr(cs, "WclClient", lambda *_: _client(fake))
    monkeypatch.setattr(auth, "Auth", lambda *_: type("A", (), {"token_for": None})())
    monkeypatch.setattr(credentials.CredentialStore, "open", staticmethod(lambda: None))
    register = _register(tmp, source)
    args = [str(register), "--class", "Hunter", "--spec", "Marksmanship", "--metric", "dps"]
    args += ["--faction", "Alliance", "--encounter", str(PATCHWERK), "--limit", "2"]
    args += ["--rows-limit", "9", "--cache", str(tmp / "cache"), "--out", str(tmp / "out")]
    args += ["--endpoint", "client", "--outcome-json", str(tmp / "outcome.json")]
    assert cs.main(args) == code
    receipt = json.loads((tmp / "outcome.json").read_bytes())
    assert (receipt["exit_code"], receipt["stop_class"]) == (code, stop)
    checkpoint = tmp / "out" / cs.STATE / "state.json"
    if quota:
        assert receipt["snapshot"] is None
        assert receipt["checkpoint_sha256"] == hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    else:
        archive = Path(receipt["snapshot"]["archive"])
        assert archive.parent == tmp / "out" and not checkpoint.exists()
        assert receipt["snapshot"]["sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()


def test_a_source_elsewhere_must_still_match_the_pin(tmp: Path, source: Written) -> None:
    moved = tmp / "elsewhere" / source.archive.name
    moved.parent.mkdir()
    shutil.copyfile(source.archive, moved)
    shutil.copyfile(source.entries, moved.with_suffix(".entries"))
    register = _register(tmp, source)
    plan = cs.preflight(register, CONFIGURATION, PATCHWERK, [], moved)
    assert plan.source.archive_sha256 == source.sha256
    moved.write_bytes(moved.read_bytes() + b"x")
    with pytest.raises(cs.Refused, match="differs from the register's pin"):
        cs.preflight(register, CONFIGURATION, PATCHWERK, [], moved)


def test_the_real_freezer_judges_the_published_row(tmp: Path, source: Written) -> None:
    """Without the stub, admission comes from the freezer and reproduces from the bytes."""
    written = _run(tmp, source, _fake(ALLIES), limit=1)
    s = _read(written)
    [candidate] = s.candidates
    plan = cs.preflight(tmp / "register.json", CONFIGURATION, PATCHWERK, [])
    assert cs.admit(plan, written, candidate) == (candidate.admission, candidate.reason)
    # The fake report is not public: the freezer itself refuses, with its own reason.
    assert (candidate.admission, candidate.reason) == ("refused", "wrong/private report")


def _found(source: Written) -> list[dict[str, Any]]:
    return [c for c in followup.cells(source.archive) if c["encounter_id"] == PATCHWERK]


@pytest.fixture
def admitted_names(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """Stub the detector's freezer call: admit only these players."""
    names: set[str] = set()

    def judge(archive: Path, digest: str, who: dict[str, Any], **_: Any) -> Any:
        if who["player"] in names:
            return "admitted", who
        return "refused", who | {"reason": "stub refusal"}

    monkeypatch.setattr(followup, "judge", judge)
    return names


def test_the_detector_recounts_a_cell_from_its_supplement_bytes(
    tmp: Path, source: Written, judged: dict[str, Any], admitted_names: set[str]
) -> None:
    written = _run(tmp, source, _fake(ALLIES))
    admitted_names.update({"Ally0"})
    found = _found(source)
    assert found[0]["needs_followup"] and "supplements" not in found[0]
    followup.apply_supplements(found, [])
    assert "supplements" not in found[0]  # no supplements: the register is unchanged
    admitted_names.update({"Ally3", "Ally4"})
    followup.apply_supplements(found, [written.archive])
    [cell] = found
    assert (cell["admitted_distinct_players"], cell["needs_followup"]) == (3, False)
    [record] = cell["supplements"]
    assert record["sha256"] == written.sha256
    assert [(a["player"], a["ledger"]) for a in record["admitted"]] == [
        ("Ally3", [1, 3]),
        ("Ally4", [1, 4]),
    ]


def test_the_detector_admits_nothing_it_did_not_re_admit(
    tmp: Path, source: Written, judged: dict[str, Any], admitted_names: set[str]
) -> None:
    """The capture recorded both as admitted; the detector's own verdict wins."""
    written = _run(tmp, source, _fake(ALLIES))
    admitted_names.update({"Ally0", "Ally3"})
    found = _found(source)
    followup.apply_supplements(found, [written.archive])
    assert (found[0]["admitted_distinct_players"], found[0]["needs_followup"]) == (2, True)
    assert [r["player"] for r in found[0]["supplements"][0]["refused"]] == ["Ally4"]


def test_the_detector_refuses_a_forked_chain(
    tmp: Path, source: Written, judged: dict[str, Any], admitted_names: set[str]
) -> None:
    judged["refuse"] = set(ALLIES)
    first = _run(tmp, source, _fake(ALLIES), limit=1)
    other = tmp / "fork"
    (other / "cache").mkdir(parents=True)
    (other / "out").mkdir()
    second = _run(other, source, _fake(ALLIES), limit=1)  # also chain (): a fork
    with pytest.raises(ValueError, match="does not continue its cell's chain"):
        followup.apply_supplements(_found(source), [first.archive, second.archive])
    with pytest.raises(ValueError, match="no source cell"):
        followup.apply_supplements([], [first.archive])


def test_the_detector_refuses_a_false_ledger_claim(
    tmp: Path, source: Written, judged: dict[str, Any], admitted_names: set[str]
) -> None:
    plan = cs.preflight(_register(tmp, source), CONFIGURATION, PATCHWERK, [])
    plan.known[followup.identity("Ally3", "Whitemane")] = "retained-in-source"
    client = _client(_fake(ALLIES))
    try:
        written = cs.capture(
            plan,
            client,
            Cache(tmp / "cache"),
            tmp / "out",
            limit=2,
            rows_limit=9,
            endpoint="client",
        )
    finally:
        client.close()
    with pytest.raises(ValueError, match="ledger claim retained-in-source for Ally3 is false"):
        followup.apply_supplements(_found(source), [written.archive])
