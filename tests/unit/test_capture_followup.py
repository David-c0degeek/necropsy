"""Follow-up entries run after every raid stage, under the queue's pins and ceiling."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from scripts import capture_queue as cq
from scripts import capture_runner as cr
from tests.unit.test_capture_runner import (
    DONE,
    ENTRY,
    START,
    Alerts,
    Clock,
    Script,
    _go,
    _runner,
    _state,
    _status,
)

CAPTURED = hashlib.sha256(b"zip-bytes-1").hexdigest()
"""The archive the fake capture's first command writes."""
FOLLOWUP: dict[str, Any] = {
    "entry_id": "followup-51118-paladin-holy-hps-alliance",
    "kind": "supplement",
    "raid": "mc",
    "partition": 1,
    "class_id": 6,
    "class": "Paladin",
    "category": "Holy",
    "metric": "hps",
    "faction": "Alliance",
    "candidates": [],
    "encounter_id": 51118,
    "source_sha256": CAPTURED,
    "limit": 4,
    "rows_limit": 50,
}
PARTIAL: dict[str, Any] = {"exit": 4, "stop": "source-limit", "snapshot": True}


def _files(tmp: Path, *entries: dict[str, Any], **change: Any) -> tuple[Path, Path]:
    register = tmp / "register.json"
    register.write_text('{"kind": "register"}', encoding="utf-8")
    rows = list(entries) or [ENTRY, FOLLOWUP]
    data = {
        "version": 3,
        "raid_order": ["mc"],
        "followup_register_sha256": hashlib.sha256(register.read_bytes()).hexdigest(),
        "entries": rows,
    } | change
    queue = tmp / "queue.json"
    queue.write_text(json.dumps(data), encoding="utf-8")
    return queue, register


def test_a_followup_waits_for_the_stages_then_reads_the_captured_source(tmp_path: Path) -> None:
    queue, register = _files(tmp_path)
    clock = Clock()
    runner = _runner(tmp_path, clock, queue=queue, register=register)
    script = Script(clock, [DONE, DONE])
    assert _go(runner, script) == 0
    capture, followup = script.commands
    assert capture[1] == "analyze"
    assert followup[: len(runner.supplement)] == list(runner.supplement)
    source = Path(followup[followup.index("--source") + 1])
    assert hashlib.sha256(source.read_bytes()).hexdigest() == CAPTURED
    for flag, value in (("--limit", "4"), ("--rows-limit", "50"), ("--encounter", "51118")):
        assert followup[followup.index(flag) + 1] == value
    assert followup[len(runner.supplement)] == str(register)
    assert followup[followup.index("--out") + 1] == str(tmp_path / "out" / FOLLOWUP["entry_id"])
    assert _state(tmp_path)["entries"][FOLLOWUP["entry_id"]]["state"] == cr.COMPLETE


def test_the_status_names_the_followup_not_a_candidate(tmp_path: Path) -> None:
    queue, register = _files(tmp_path)
    clock = Clock()
    runner = _runner(tmp_path, clock, queue=queue, register=register)
    seen: list[dict[str, Any]] = []

    def watch(payload: dict[str, Any], out: Path) -> None:
        seen.append(runner.status()["current"])

    assert _go(runner, Script(clock, [DONE, DONE | {"mutate": watch}])) == 0
    assert seen[0]["followup_encounter"] == 51118 and "candidate" not in seen[0]


def test_a_followup_below_the_minimum_is_final(tmp_path: Path) -> None:
    queue, register = _files(tmp_path)
    clock = Clock()
    runner = _runner(tmp_path, clock, queue=queue, register=register)
    assert _go(runner, Script(clock, [DONE, PARTIAL])) == 0
    info = _state(tmp_path)["entries"][FOLLOWUP["entry_id"]]
    assert (info["state"], info["reason"]) == (cr.PARTIAL, cr.BELOW_MINIMUM)
    row = next(r for r in _status(tmp_path)["entries"] if r["id"] == FOLLOWUP["entry_id"])
    assert row["reason"] == "Follow-up ended below the minimum. The cell stays open."


def test_a_refused_followup_alerts_once_and_ends(tmp_path: Path) -> None:
    queue, register = _files(tmp_path)
    clock, alerts = Clock(), Alerts()
    runner = _runner(tmp_path, clock, alerts, queue=queue, register=register)
    refused = {"exit": 1, "stop": "refused", "checkpoint": False}
    assert _go(runner, Script(clock, [DONE, refused])) == 0
    info = _state(tmp_path)["entries"][FOLLOWUP["entry_id"]]
    assert (info["state"], info["reason"]) == (cr.REFUSED, cr.FOLLOWUP_REFUSED)
    assert [t for t, _ in alerts.sent].count("Necropsy follow-up refused") == 1


def test_a_followup_without_its_source_capture_is_refused_without_running(
    tmp_path: Path,
) -> None:
    queue, register = _files(tmp_path, ENTRY, FOLLOWUP | {"source_sha256": "0" * 64})
    clock = Clock()
    runner = _runner(tmp_path, clock, queue=queue, register=register)
    script = Script(clock, [DONE])
    assert _go(runner, script) == 0
    assert [c[1] for c in script.commands] == ["analyze"]
    info = _state(tmp_path)["entries"][FOLLOWUP["entry_id"]]
    assert (info["state"], info["reason"]) == (cr.REFUSED, cr.NO_SOURCE)


def test_a_quota_stop_resumes_the_followup_checkpoint(tmp_path: Path) -> None:
    queue, register = _files(tmp_path)
    clock = Clock()
    runner = _runner(tmp_path, clock, queue=queue, register=register)
    reset = cr.iso(START + timedelta(hours=2))
    quota = {"exit": 3, "stop": "quota-reset", "reset": reset}
    script = Script(clock, [DONE, quota, DONE])
    assert _go(runner, script) == 0
    assert "--resume" not in script.commands[1] and "--resume" in script.commands[2]
    out = tmp_path / "out" / FOLLOWUP["entry_id"]
    assert (out / cr.CHECKPOINTS[cr.SUPPLEMENT]).is_file()


@pytest.mark.parametrize(
    ("problem", "match"),
    [
        ("register", "follow-up register is missing or differs"),
        ("order", "after every capture entry"),
        ("version", "unsupported kind"),
        ("pin", "need the register's SHA-256"),
        ("limit", "positive limits"),
        ("candidates", "positive limits"),
    ],
)
def test_a_bad_followup_queue_is_refused(tmp_path: Path, problem: str, match: str) -> None:
    rows: list[dict[str, Any]] = [ENTRY, FOLLOWUP]
    change: dict[str, Any] = {}
    if problem == "order":
        rows = [FOLLOWUP, ENTRY]
    elif problem == "version":
        change = {"version": 2}
    elif problem == "pin":
        change = {"followup_register_sha256": None}
    elif problem == "limit":
        rows = [ENTRY, FOLLOWUP | {"limit": 0}]
    elif problem == "candidates":
        rows = [ENTRY, FOLLOWUP | {"candidates": ["https://example.invalid/x"]}]
    queue, register = _files(tmp_path, *rows, **change)
    if problem == "register":
        register.write_text("{}", encoding="utf-8")
    with pytest.raises(cr.QueueError, match=match):
        _runner(tmp_path, Clock(), queue=queue, register=register)


def test_a_v2_queue_extends_with_followups(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"version": 2, "raid_order": ["mc"], "entries": [ENTRY]}))
    runner = _runner(tmp_path, Clock(), queue=old)
    runner.save()
    new, _ = _files(tmp_path)
    result = cr.extend_queue(old, new, runner.paths.state)
    assert (result["preserved_entries"], result["appended_entries"]) == (1, 1)


def _cell(
    encounter: int, admitted: int, *, category: str = "Unranked", **change: Any
) -> dict[str, Any]:
    """A cell of a spec no packaged policy names, unless `category` is a real one."""
    return {
        "configuration": {
            "class": "Druid",
            "category": category,
            "metric": "dps",
            "faction": "Alliance",
        },
        "encounter_id": encounter,
        "archive": {"path": "source.zip", "sha256": "a" * 64},
        "admitted_distinct_players": admitted,
        "refused": [],
        "followup": "more-comparisons",
    } | change


def test_the_followup_queue_follows_the_ceiling_and_skips_closed_cells(tmp_path: Path) -> None:
    contradiction = [{"reason": "published DPS contradicts raw"}]
    cells = [
        _cell(51118, 0),  # Patchwerk: 3 missing, 6 captures
        _cell(51111, 2),  # Grobbulus: 1 missing, 2 captures
        _cell(51108, 1),  # Gluth: 2 missing, 4 captures
        _cell(51117, 0, category="Balance"),  # Noth: a packaged policy covers it
        _cell(51120, 1, refused=contradiction),  # Thaddius: a contradiction
        _cell(51112, 3),  # Heigan: minimum met
        _cell(51115, 1, followup=None),  # Loatheb: the register asks for nothing
    ]
    register = tmp_path / "register.json"
    register.write_text(json.dumps({"minimum": 3, "cells": cells}), encoding="utf-8")
    entries = cq.followup_entries(register)
    assert [(e["encounter_id"], e["limit"], e["rows_limit"]) for e in entries] == [
        (51111, 2, 50),
        (51108, 4, 50),
        (51118, 6, 50),
    ]
    assert entries[0]["entry_id"] == "followup-51111-druid-unranked-dps-alliance"
    base = tmp_path / "base.json"
    base.write_text(
        json.dumps({"version": 2, "raid_order": ["mc"], "entries": [ENTRY, entries[0]]}),
        encoding="utf-8",
    )
    out = tmp_path / "queue.json"
    assert (
        cq.followup_queue(base, register, out, ["followup-51118-druid-unranked-dps-alliance"]) == 0
    )
    queue = json.loads(out.read_bytes())
    assert queue["version"] == 3
    assert queue["followup_register_sha256"] == hashlib.sha256(register.read_bytes()).hexdigest()
    assert [e["entry_id"] for e in queue["entries"]][2:] == [
        "followup-51118-druid-unranked-dps-alliance"
    ]
    pin = out.with_suffix(".sha256").read_text(encoding="ascii").strip()
    assert pin == hashlib.sha256(out.read_bytes()).hexdigest()
    assert (
        cq.followup_queue(base, register, out, ["followup-51111-druid-unranked-dps-alliance"]) == 2
    )
