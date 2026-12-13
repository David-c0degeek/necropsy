"""Follow-up supplements write and read strictly, and never pass for a normal capture (D023)."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from necropsy.snapshot.archive import VerifiedArchive, load_entries_manifest
from necropsy.snapshot.model import SnapshotError
from necropsy.snapshot.supplement import (
    Budget,
    Candidate,
    Cell,
    Contract,
    LedgerRow,
    Source,
    Supplement,
    SupplementError,
    SupplementReader,
    _relationships,
    read_supplement,
    write_supplement,
)
from necropsy.snapshot.v1 import open_snapshot
from necropsy.snapshot.v1_writer import WriteError, Written
from necropsy.wcl.acquire import Acquisition, Run, acquire, finalize_reports
from necropsy.wcl.cache import Cache
from necropsy.wcl.sites import VANILLA
from tests.integration.test_encounter_snapshot import NaxxEncounterWcl
from tests.integration.test_live_snapshot import _client
from tests.unit.test_wcl_acquire import PATCHWERK, Player, _context

SHA = "a" * 64
MARKER = "necropsy-snapshot.json"
BOARD = f"leaderboards/{PATCHWERK}_Patchwerk.json"


@pytest.fixture(scope="module")
def capture(tmp_path_factory: pytest.TempPathFactory) -> tuple[Acquisition, Cache]:
    """A real Marksmanship Naxx capture with its subject removed: candidates only."""
    root = tmp_path_factory.mktemp("capture")
    (root / "cache").mkdir()
    fake = NaxxEncounterWcl([Player(f"Ally{i}") for i in range(5)], Player("Haplina"))
    context = _context()
    assert context.partition is not None
    context = replace(
        context,
        ranking_category="Marksmanship",
        zone_id=2006,
        partition=replace(context.partition, id=1),
    )
    client, store = _client(fake), Cache(root / "cache")
    try:
        result = acquire(
            client, store, VANILLA, context, encounters=(PATCHWERK,), encounter_context=True
        )
        boss = result.bosses[0]
        boss.subject, boss.subject_pick = None, None
        finalize_reports(Run(client, store, VANILLA), result)
        keep = {e.report_code for _, e in result.complete_entries()}
        result.reports = {k: v for k, v in result.reports.items() if k in keep}
    finally:
        client.close()
    return result, store


def _declaration(result: Acquisition, **changes: Any) -> Supplement:
    """Ranking rows 0-2 captured and admitted, row 3 skipped: the minimum is met."""
    chosen = [e for e in result.bosses[0].cohort if e.status == "complete"]
    ledger = [
        LedgerRow(
            page=1,
            row=i,
            name=e.name,
            server=e.server,
            status="captured-here",
            report=e.report_code,
            fight=e.fight_id,
            actor_id=e.actor_id,
        )
        for i, e in enumerate(chosen)
    ]
    ledger.append(
        LedgerRow(page=1, row=3, name="Ally3", server="Whitemane", status="skipped", reason="x")
    )
    candidates = tuple(
        Candidate(
            name=e.name,
            server=e.server or "",
            report=e.report_code,
            fight=e.fight_id,
            actor_id=e.actor_id or 0,
            admission="admitted",
            reason=None,
            leaderboard_member=BOARD,
            page=1,
            row=i,
        )
        for i, e in enumerate(chosen)
    )
    values: dict[str, Any] = {
        "source": Source(archive_sha256=SHA, entries_sha256=SHA, register_sha256=SHA),
        "contract": Contract(
            freezer_sha256=SHA, page_validator_sha256=SHA, detector_sha256=SHA, min_same_faction=3
        ),
        "cell": Cell(
            zone_id=2006,
            partition=1,
            class_id=3,
            category="Marksmanship",
            metric="dps",
            faction="Alliance",
            encounter_id=PATCHWERK,
        ),
        "ledger": tuple(ledger),
        "budget": Budget(limit=5, attempted=3, captured=3, rows_limit=10, rows_examined=4),
        "candidates": candidates,
        "stop": "minimum-met",
        "source_admitted": 0,
    }
    values.update(changes)
    return Supplement(**values)


def _read(written: Written) -> Supplement:
    with VerifiedArchive(
        written.archive, entries=load_entries_manifest(written.entries)
    ) as archive:
        return read_supplement(archive)


@pytest.fixture(scope="module")
def written(
    capture: tuple[Acquisition, Cache], tmp_path_factory: pytest.TempPathFactory
) -> Written:
    result, store = capture
    out = tmp_path_factory.mktemp("written")
    return write_supplement(result, store, out, "supplement", _declaration(result))


def test_a_supplement_round_trips_and_is_refused_as_a_snapshot(
    capture: tuple[Acquisition, Cache], written: Written
) -> None:
    assert _read(written) == _declaration(capture[0])
    with VerifiedArchive(written.archive) as archive:
        with pytest.raises(SnapshotError, match="not a snapshot"):
            open_snapshot(archive)
        with pytest.raises(SupplementError, match="not a snapshot"):
            SupplementReader(archive).descriptor()
    with zipfile.ZipFile(written.archive) as z:
        marker = json.loads(z.read(MARKER))
        names = z.namelist()
    assert not {"subject", "top_n", "cohort"} & set(marker)
    assert "subject" not in marker["bosses"][0] and marker["stream_format"] in (2, 3, 4)
    assert not any(n.startswith("user_rankings/") for n in names)


def test_a_refused_candidate_is_kept_and_does_not_count_toward_the_minimum(
    capture: tuple[Acquisition, Cache], tmp_path: Path
) -> None:
    result, store = capture
    good = _declaration(result)
    refused = replace_model(good.candidates[2], admission="refused", reason="pets disagree")
    supplement = replace_model(
        good,
        candidates=(*good.candidates[:2], refused),
        stop="limit",
        budget=replace_model(good.budget, limit=3),
    )
    written = write_supplement(result, store, tmp_path, "refused", supplement)
    assert _read(written).candidates[2].admission == "refused"


def replace_model(model: Any, **changes: Any) -> Any:
    return type(model)(**{**{k: getattr(model, k) for k in type(model).model_fields}, **changes})


def _write_cases(good: Supplement) -> dict[str, dict[str, Any]]:
    b, cands, ledger = good.budget, good.candidates, good.ledger
    return {
        "captured_mismatch": {"budget": replace_model(b, captured=2)},
        "attempted_over_limit": {"budget": replace_model(b, limit=2)},
        "stop_minimum_wrong": {"stop": "quota", "source_admitted": 0},
        "stop_limit_unspent": {
            "stop": "limit",
            "source_admitted": 0,
            "contract": replace_model(good.contract, min_same_faction=4),
        },
        "ledger_out_of_order": {"ledger": tuple(reversed(ledger))},
        "ledger_attempts_twice": {
            "ledger": (
                *ledger[:3],
                replace_model(ledger[3], name="Ally0", status="attempted-here", reason=None),
            ),
            "budget": replace_model(b, attempted=4),
        },
        "candidate_not_in_ledger": {"candidates": (replace_model(cands[0], row=3), *cands[1:])},
        "duplicated_candidates": {"candidates": (cands[0], cands[0], cands[0])},
        "refused_without_reason": {
            "candidates": (replace_model(cands[0], admission="refused"), *cands[1:])
        },
        "chain_repeats_source": {"source": replace_model(good.source, chain=(SHA,))},
        "rows_over_limit": {"budget": replace_model(b, rows_limit=3)},
        "published_row_mismatch": {
            "ledger": (*ledger[:3], replace_model(ledger[3], name="Stranger"))
        },
        "wrong_class": {"cell": replace_model(good.cell, class_id=11, category="Fury")},
        "wrong_faction": {"cell": replace_model(good.cell, faction="Horde")},
        "wrong_encounter": {"cell": replace_model(good.cell, encounter_id=51117)},
        "exhausted_early": {
            "stop": "exhausted",
            "contract": replace_model(good.contract, min_same_faction=4),
        },
    }


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("captured_mismatch", "captured count disagrees"),
        ("attempted_over_limit", "attempted count is outside"),
        ("stop_minimum_wrong", "stop disagrees with the admitted count"),
        ("stop_limit_unspent", "stop limit without a spent"),
        ("ledger_out_of_order", "not in unique saved ranking order"),
        ("ledger_attempts_twice", "attempts a player twice"),
        ("candidate_not_in_ledger", "not exactly the ledger's captured rows"),
        ("duplicated_candidates", "captured count disagrees|listed twice"),
        ("refused_without_reason", "inconsistent admission reason"),
        ("chain_repeats_source", "source chain repeats"),
        ("rows_over_limit", "examined rows disagree"),
        ("published_row_mismatch", "is not the saved row"),
        ("wrong_class", "boss key class_name"),
        ("wrong_faction", "boss key faction"),
        ("wrong_encounter", "boss is not its cell's encounter"),
        ("exhausted_early", "stop exhausted while"),
    ],
)
def test_inconsistent_declarations_publish_nothing(
    capture: tuple[Acquisition, Cache], tmp_path: Path, change: str, reason: str
) -> None:
    result, store = capture
    good = _declaration(result)
    bad = replace_model(good, **_write_cases(good)[change])
    with pytest.raises(WriteError, match=reason):
        write_supplement(result, store, tmp_path, "supplement", bad)
    assert not [p for p in tmp_path.iterdir() if not p.name.startswith(".")]


def test_pins_are_full_digests() -> None:
    for pin in ("abc", "x" + SHA, SHA + "\n", SHA.upper()):
        with pytest.raises(ValidationError):
            Source(archive_sha256=SHA, entries_sha256=SHA, register_sha256=SHA, chain=(pin,))
        with pytest.raises(ValidationError):
            Contract(
                freezer_sha256=pin,
                page_validator_sha256=SHA,
                detector_sha256=SHA,
                min_same_faction=3,
            )


def test_a_repeated_ranking_identity_may_be_recorded_as_skipped(
    capture: tuple[Acquisition, Cache],
) -> None:
    good = _declaration(capture[0])
    repeat = replace_model(good.ledger[3], name="Ally0", reason="duplicate ranking row")
    _relationships(replace_model(good, ledger=(*good.ledger[:3], repeat)))


def _tamper(written: Written, path: Path, change: Callable[[dict[str, bytes]], None]) -> Path:
    with zipfile.ZipFile(written.archive) as z:
        files = {n: z.read(n) for n in z.namelist()}
    change(files)
    with zipfile.ZipFile(path, "w") as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    return path


def _marker(edit: Callable[[dict[str, Any]], None]) -> Callable[[dict[str, bytes]], None]:
    def change(files: dict[str, bytes]) -> None:
        marker = json.loads(files[MARKER])
        edit(marker)
        files[MARKER] = json.dumps(marker).encode()

    return change


def _empty_source_page(files: dict[str, bytes]) -> None:
    name = next(n for n in files if n.endswith("/source_001.json") and "/player_" in n)
    files[name] = json.dumps({"data": [], "nextPageTimestamp": None}).encode()


def _drop_target_pages(files: dict[str, bytes]) -> None:
    for name in [n for n in files if "/player_" in n and "/target_" in n][:1]:
        del files[name]


def _one_candidate(marker: dict[str, Any]) -> None:
    first = marker["candidates"][0]
    marker["candidates"] = [first, first, first]
    marker["fights"] = [
        f
        for f in marker["fights"]
        if (f["reportID"], f["fightID"]) == (first["report"], first["fight"])
    ]


def _horde_warrior(marker: dict[str, Any]) -> None:
    marker["cell"].update(class_id=11, faction="Horde")


def _horde_everywhere(marker: dict[str, Any]) -> None:
    marker["cell"]["faction"] = "Horde"
    marker["bosses"][0]["key"]["faction"]["value"] = "Horde"


def _wrong_digest(marker: dict[str, Any]) -> None:
    marker["streams"][0]["pages"][0] = SHA


def _wrong_identity(marker: dict[str, Any]) -> None:
    """Shift a requested stream's bounds, and every projection's copy of that request."""
    stream = next(s for s in marker["encounter_streams"] if s.get("identity"))
    old = dict(stream["identity"])
    stream["identity"]["start_time"] += 1
    for s in (*marker["streams"], *marker["encounter_streams"]):
        if (s.get("derivation") or {}).get("parent") == old:
            s["derivation"]["parent"] = stream["identity"]


def _duplicate_report_set(marker: dict[str, Any]) -> None:
    marker["report_sets"].append(marker["report_sets"][0])


def _other_board(marker: dict[str, Any]) -> None:
    marker["candidates"][0]["leaderboard_member"] = "leaderboards/1_Other.json"


def _extra_participant(marker: dict[str, Any]) -> None:
    fight = marker["fights"][0]
    fight["participants"].append(dict(fight["participants"][0], server="Elsewhere"))


def _wrong_format(marker: dict[str, Any]) -> None:
    marker["stream_format"] = 2 if marker["stream_format"] != 2 else 4


def _subject(marker: dict[str, Any]) -> None:
    marker["bosses"][0]["subject"] = marker["bosses"][0]["cohort"][0]


def _top_n(marker: dict[str, Any]) -> None:
    marker["top_n"] = 3


def _user_rankings(files: dict[str, bytes]) -> None:
    files[f"user_rankings/{PATCHWERK}_Patchwerk.json"] = files[BOARD]


def _unknown_member(files: dict[str, bytes]) -> None:
    files["events/notes.txt"] = b"x"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_empty_source_page, "differ from the certified digests"),
        (_drop_target_pages, "differ from the certified digests|no certified pages"),
        (_marker(_one_candidate), "captured count disagrees|listed twice"),
        (_marker(_horde_warrior), "Warrior category"),
        (_marker(_horde_everywhere), "faction"),
        (_marker(_wrong_digest), "differ from the certified digests"),
        (_marker(_wrong_identity), "identity is invalid|bounds differ"),
        (_marker(_duplicate_report_set), "report set is listed twice"),
        (_marker(_other_board), "not in its cell's leaderboard"),
        (_marker(_extra_participant), "0 player actors named"),
        (_marker(_wrong_format), "stream format differs"),
        (_marker(_subject), "no subject"),
        (_marker(_top_n), "not a valid supplement"),
        (_user_rankings, "exactly its cell's leaderboard"),
        (_unknown_member, "unrecognised supplement content"),
    ],
)
def test_tampered_supplements_are_refused_on_read(
    written: Written, tmp_path: Path, change: Callable[[dict[str, bytes]], None], reason: str
) -> None:
    path = _tamper(written, tmp_path / "tampered.zip", change)
    with VerifiedArchive(path) as archive, pytest.raises(SnapshotError, match=reason):
        read_supplement(archive)


def test_an_untampered_rewrite_still_reads(written: Written, tmp_path: Path) -> None:
    path = _tamper(written, tmp_path / "same.zip", lambda files: None)
    with VerifiedArchive(path) as archive:
        read_supplement(archive)
