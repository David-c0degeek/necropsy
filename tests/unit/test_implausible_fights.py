"""A comparison fight whose clock is compressed is left out; real cast rates are kept."""

from __future__ import annotations

import duckdb

from necropsy.analysis.benchmark import IMPLAUSIBLE_CAST_RATE, implausible_fights
from necropsy.normalize.schema import ALL_TABLES


def _db(
    casts: dict[tuple[str, int, str], int], duration_s: float = 10.0
) -> duckdb.DuckDBPyConnection:
    """One player per kind and fight; `casts` maps (report, fight, kind) to cast events."""
    con = duckdb.connect(":memory:")
    for table in ALL_TABLES:
        con.execute(table.ddl())
    for actor, ((report, fight, kind), n) in enumerate(casts.items(), start=1):
        con.execute(
            "INSERT INTO fights (report_code, fight_id, start_time, end_time) "
            "SELECT ?, ?, 0, ? WHERE NOT EXISTS "
            "(SELECT 1 FROM fights WHERE report_code = ? AND fight_id = ?)",
            [report, fight, int(duration_s * 1000), report, fight],
        )
        con.execute(
            "INSERT INTO actors (report_code, actor_id, name, type) VALUES (?, ?, ?, 'Player')",
            [report, actor, f"p{actor}"],
        )
        con.execute(
            "INSERT INTO benchmark_participants (report_code, fight_id, kind, player) "
            "VALUES (?, ?, ?, ?)",
            [report, fight, kind, f"p{actor}"],
        )
        for i in range(n):
            con.execute(
                "INSERT INTO events (report_code, fight_id, event_uid, copy_index, type, "
                "source_id) VALUES (?, ?, ?, 0, 'cast', ?)",
                [report, fight, f"{actor}-{i}", actor],
            )
    return con


def test_a_compressed_comparison_fight_is_listed_with_its_rate() -> None:
    con = _db({("FAST", 5, "top"): 131, ("REAL", 1, "top"): 32})
    assert implausible_fights(con) == {("FAST", 5): 13.1}


def test_the_limit_itself_is_plausible() -> None:
    con = _db({("EDGE", 1, "top"): int(IMPLAUSIBLE_CAST_RATE * 10)})
    assert implausible_fights(con) == {}


def test_the_subjects_own_fight_is_never_listed() -> None:
    con = _db({("FAST", 5, "you"): 131})
    assert implausible_fights(con) == {}


def test_duplicate_copies_of_one_event_count_once() -> None:
    con = _db({("DUP", 1, "top"): 40})
    con.execute("INSERT INTO events SELECT * FROM events")
    assert implausible_fights(con) == {}
