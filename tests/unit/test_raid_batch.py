"""A batch completes a cell only while every layer still verifies: its manifest
bytes, its pinned artifacts, the exact boss/configuration/actor identity, and
engine and content digests that equal the checkout's. Unrelated shared edits
leave it complete; relevant ones make it stale without touching other cells."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from necropsy import __version__
from scripts import raid_batch as rb

HEAD = "raid,zone_id,encounter_id,boss,variant,class_id,class,category,metric,faction,"
HEAD += "implementation,mechanics_and_guidance,synthetic_behavior,real_actor_source,"
HEAD += "independent_facts,ranking_reconciliation,render_review,status,owner,notes"
CELL = "mc/1/6/Holy/hps/Alliance"
OTHER = "mc/2/6/Holy/hps/Alliance"
ARCHIVE_PATH = "tests/golden/raids/raw/cap/a.zip"
ENTRIES_PATH = "tests/golden/raids/raw/cap/a.entries"
RANKING = "tests/golden/raids/hps-ranking-one.json"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, check=True, text=True)
    return done.stdout.strip()


def put(root: Path, path: str, data: Any) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        file.write_bytes(data)
    elif isinstance(data, str):
        file.write_text(data, encoding="utf-8", newline="\n")
    else:
        file.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def sha(root: Path, path: str) -> str:
    return hashlib.sha256((root / path).read_bytes()).hexdigest()


def source(root: Path, actor: int) -> dict[str, Any]:
    return {
        "archive": {"path": ARCHIVE_PATH, "sha256": sha(root, ARCHIVE_PATH), "locator": "x"},
        "entries": {"path": ENTRIES_PATH, "sha256": sha(root, ENTRIES_PATH), "locator": "x"},
        "provenance": {"path": ARCHIVE_PATH, "sha256": sha(root, ARCHIVE_PATH), "locator": "x"},
        "report": "R",
        "fight": actor,
        "actor": actor,
        "partition": 1,
    }


def receipt(commit: str, archive_sha: str, entries_sha: str) -> dict[str, Any]:
    clean: dict[str, Any] = {"missing": {"report.html": [], "playbook.html": []}, "expected": 1}
    boss: dict[str, Any] = {"outcome": "checked", "sections_missing": []}
    boss.update({k: clean for k in ("strategy", "facts", "class_notes", "removals")})
    return {
        "commit": commit,
        "unit": {"class_id": 6, "category": "Holy", "metric": "hps", "faction": "Alliance"},
        "archive": {"path": ARCHIVE_PATH.replace("/", "\\"), "sha256": archive_sha},
        "entries": {"path": ENTRIES_PATH.replace("/", "\\"), "sha256": entries_sha},
        "wheel": {
            "name": "necropsy-0.1.0-py3-none-any.whl",
            "payload": {"files": 3, "mismatched": [], "not_in_git": [], "missing_from_wheel": []},
        },
        "source_equals_installed": True,
        "outputs": {
            name: {"source": "a" * 64, "installed": "a" * 64}
            for name in ("analysis.json", "report.html", "playbook.html", "necropsy-R-2006.zip")
        },
        "content": {"bosses": {"1": boss, "2": boss}},
        "content_source_missing": 0,
        "visual": {
            p: {"exit": 0, "summary": "5 screens, 0 with findings"}
            for p in ("report.html", "playbook.html")
        },
    }


def build(root: Path, raid: str = "mc", zone: int = 2000) -> Path:
    """A one-commit repository with two Holy Paladin cells of `raid` in progress."""
    cell, other = (f"{raid}/{e}/6/Holy/hps/Alliance" for e in (1, 2))
    git(root, "init", "-q")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    git(root, "config", "core.autocrlf", "false")
    put(root, "src/necropsy/engine.py", "VALUE = 1\n")
    zones = "src/necropsy/rules/classic_era/zones"

    def policy(enc: int) -> dict[str, Any]:
        return {
            "rule": f"{raid}-{enc}-policy",
            "evidence": RANKING,
            "scope": {
                "encounter_id": enc,
                "class_id": 6,
                "category": "Holy",
                "metric": "hps",
                "faction": "Alliance",
            },
        }

    put(
        root,
        f"{zones}/{raid}.yaml",
        yaml.safe_dump({"rule": raid, "ranking_metric_policies": [policy(1)]}),
    )
    guidance = {
        "rule": "g",
        "strategy": {
            1: {"source": "s", "items": [{"rule": "a", "text": "one", "classes": [6]}]},
            2: {"source": "s", "items": [{"rule": "b", "text": "two"}]},
        },
    }
    put(root, f"{zones}/{raid}_guidance.yaml", yaml.safe_dump(guidance))
    facts = {"rule": "f", "encounters": [{"id": 1, "timings": []}, {"id": 2, "timings": []}]}
    put(root, f"{zones}/{raid}_facts.yaml", yaml.safe_dump(facts))
    put(root, ARCHIVE_PATH, b"archive")
    put(root, ENTRIES_PATH, b"entries")
    archive_sha = sha(root, ARCHIVE_PATH)
    cases = [
        {"id": f"actor-{n}", "report": "R", "fight": n, "actor": n, "sha256": archive_sha}
        for n in (7, 8)
    ]
    put(root, rb.FACTS, {"version": 1, "cases": cases})
    healing = [{**c, "id": f"heal-{c['actor']}", "actor_case": c["id"]} for c in cases]
    put(root, rb.HEALING_FACTS, {"version": 1, "kind": "k", "cases": healing})
    put(root, RANKING, {"version": 1, "rule": f"{raid}-1-policy", "rows": []})
    records = [
        {
            "cell_id": cell,
            "status": "IN_PROGRESS",
            "references": {},
            "real_actor_source": source(root, 7),
            "note": "",
        },
        {
            "cell_id": other,
            "status": "IN_PROGRESS",
            "references": {},
            "real_actor_source": source(root, 8),
            "note": "",
        },
    ]
    put(root, rb.COVERAGE, {"version": 1, "records": records})
    rows = [HEAD] + [
        f"{raid},{zone},{e},B{e},standard,6,Paladin,Holy,hps,Alliance,"
        + ",".join(["TODO"] * 7)
        + ",IN_PROGRESS,agent,"
        for e in (1, 2)
    ]
    put(root, "tasks/raid-completion/coverage-matrix.csv", "\n".join(rows) + "\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    commit = git(root, "rev-parse", "HEAD")
    put(root, "work/receipt.json", receipt(commit, archive_sha, sha(root, ENTRIES_PATH)))
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return build(tmp_path)


def spec(root: Path, cells: tuple[str, ...] = (CELL, OTHER)) -> dict[str, Any]:
    return {
        "batch": "b1",
        "captures": {
            "cap": {
                "receipt": str(root / "work/receipt.json"),
                "visual_sample": {"picture": "p.png", "by": "owner", "result": "fine"},
            }
        },
        "cells": {c: {"coverage_note": "n", "matrix_note": "m"} for c in cells},
    }


def written(repo: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    assert rb.write(spec(repo), repo) == 0
    manifest = json.loads((repo / rb.BATCHES / "b1.json").read_text(encoding="utf-8"))
    records = json.loads((repo / rb.COVERAGE).read_text(encoding="utf-8"))["records"]
    return manifest, {r["cell_id"]: r for r in records}


def problems(
    repo: Path, manifest: dict[str, Any], records: dict[str, Any], cell: str = CELL
) -> list[str]:
    return rb.manifest_problems(repo, manifest, cell, records[cell]["real_actor_source"])


def test_write_registers_cells_against_one_manifest(repo: Path) -> None:
    manifest, records = written(repo)
    record = records[CELL]
    assert record["status"] == "COMPLETE"
    ref = record["references"]["batch"][0]
    assert ref == {
        "path": f"{rb.BATCHES}/b1.json",
        "sha256": sha(repo, f"{rb.BATCHES}/b1.json"),
        "locator": CELL,
    }
    assert set(manifest["cells"]) == {CELL, OTHER}
    assert manifest["cells"][CELL]["ranking"]["path"] == RANKING
    assert "ranking" not in manifest["cells"][OTHER]  # no cell-scoped policy there
    assert [f["locator"] for f in manifest["cells"][CELL]["facts"]] == ["actor-7", "heal-7"]
    assert (repo / manifest["captures"]["cap"]["receipt"]["path"]).is_file()
    matrix = (repo / "tasks/raid-completion/coverage-matrix.csv").read_text(encoding="utf-8")
    assert matrix.count(",COMPLETE,agent,m") == 2
    assert problems(repo, manifest, records) == []
    assert problems(repo, manifest, records, OTHER) == []


def test_naxx_cells_batch_like_any_raid(tmp_path: Path) -> None:
    root = build(tmp_path, "naxxramas", 2006)
    cell, other = "naxxramas/1/6/Holy/hps/Alliance", "naxxramas/2/6/Holy/hps/Alliance"
    assert rb.write(spec(root, (cell, other)), root) == 0
    manifest = json.loads((root / rb.BATCHES / "b1.json").read_text(encoding="utf-8"))
    records = json.loads((root / rb.COVERAGE).read_text(encoding="utf-8"))["records"]
    by_cell = {r["cell_id"]: r for r in records}
    assert {by_cell[c]["status"] for c in (cell, other)} == {"COMPLETE"}
    assert set(manifest["engine"]) == {"naxxramas"}
    assert manifest["cells"][cell]["ranking"]["path"] == RANKING
    for c in (cell, other):
        assert rb.manifest_problems(root, manifest, c, by_cell[c]["real_actor_source"]) == []
    matrix = (root / "tasks/raid-completion/coverage-matrix.csv").read_text(encoding="utf-8")
    assert matrix.count("naxxramas,2006,") == 2 and matrix.count(",COMPLETE,agent,m") == 2


def test_unrelated_shared_edits_do_not_cascade(repo: Path) -> None:
    manifest, records = written(repo)
    zones = repo / "src/necropsy/rules/classic_era/zones"
    guidance = yaml.safe_load((zones / "mc_guidance.yaml").read_text(encoding="utf-8"))
    guidance["strategy"][1]["items"].append({"rule": "c", "text": "druid", "classes": [11]})
    guidance["strategy"][3] = {"source": "s", "items": [{"rule": "d", "text": "new boss"}]}
    (zones / "mc_guidance.yaml").write_text(yaml.safe_dump(guidance), encoding="utf-8")
    facts = json.loads((repo / rb.FACTS).read_text(encoding="utf-8"))
    facts["cases"].append({"id": "actor-99", "report": "Q", "fight": 1, "actor": 1, "sha256": "0"})
    (repo / rb.FACTS).write_text(json.dumps(facts), encoding="utf-8")
    put(repo, "src/necropsy/rules/classic_era/zones/bwl.yaml", "rule: bwl\n")
    assert problems(repo, manifest, records) == []


def test_content_edit_makes_only_that_boss_stale(repo: Path) -> None:
    manifest, records = written(repo)
    zones = repo / "src/necropsy/rules/classic_era/zones"
    guidance = yaml.safe_load((zones / "mc_guidance.yaml").read_text(encoding="utf-8"))
    guidance["strategy"][1]["items"][0]["text"] = "changed"
    (zones / "mc_guidance.yaml").write_text(yaml.safe_dump(guidance), encoding="utf-8")
    assert problems(repo, manifest, records) == [
        "stale content verification: review this boss and configuration again"
    ]
    assert problems(repo, manifest, records, OTHER) == []


def test_engine_edit_makes_the_raid_stale(repo: Path) -> None:
    manifest, records = written(repo)
    (repo / "src/necropsy/engine.py").write_text("VALUE = 2\n", encoding="utf-8")
    assert "stale engine verification: re-attest the batch" in problems(repo, manifest, records)
    put(repo, "src/necropsy/engine.py", "VALUE = 1\n")
    put(repo, "src/necropsy/new_module.py", "X = 1\n")  # untracked package code counts too
    assert "stale engine verification: re-attest the batch" in problems(repo, manifest, records)


def test_missing_or_changed_artifacts_are_refused(repo: Path) -> None:
    manifest, records = written(repo)
    (repo / RANKING).write_text('{"rule": "mc-1-policy", "rows": [1]}\n', encoding="utf-8")
    assert f"missing or changed batch artifact: {RANKING}" in problems(repo, manifest, records)
    receipt = manifest["captures"]["cap"]["receipt"]["path"]
    (repo / receipt).unlink()
    found = problems(repo, manifest, records)
    assert f"missing or changed batch artifact: {receipt}" in found
    assert any(p.startswith("unreadable batch receipt") for p in found)


def test_wrong_identity_is_refused(repo: Path) -> None:
    manifest, records = written(repo)
    wrong = copy.deepcopy(manifest)
    wrong["cells"][CELL]["actor"] = 8
    assert "batch identity differs from the registered actor source" in problems(
        repo, wrong, records
    )
    assert rb.manifest_problems(repo, manifest, "mc/3/6/Holy/hps/Alliance", {}) == [
        "batch manifest does not list the cell"
    ]
    other_source = copy.deepcopy(records)
    other_source[CELL]["real_actor_source"]["fight"] = 9
    assert "batch identity differs from the registered actor source" in problems(
        repo, manifest, other_source
    )
    moved = copy.deepcopy(manifest)
    moved["cells"][CELL]["facts"][0]["digest"] = "0" * 64
    assert "independent fact cases differ from the batch" in problems(repo, moved, records)


def test_receipt_must_show_the_cells_boss_cleanly(repo: Path) -> None:
    data = json.loads((repo / "work/receipt.json").read_text(encoding="utf-8"))
    data["content"]["bosses"]["1"]["strategy"] = {"missing": {"report.html": ["one"]}}
    data["visual"]["report.html"]["summary"] = "5 screens, 1 with findings"
    put(repo, "work/receipt.json", data)
    with pytest.raises(ValueError, match=r"every text of the cell's boss.*visual checks"):
        rb.write(spec(repo), repo)
    assert not (repo / rb.BATCHES).exists()
    records = json.loads((repo / rb.COVERAGE).read_text(encoding="utf-8"))["records"]
    assert {r["status"] for r in records} == {"IN_PROGRESS"}


@pytest.mark.parametrize(
    "damage",
    [
        lambda r: r["content"]["bosses"]["1"].pop("removals"),
        lambda r: r["content"]["bosses"]["1"]["facts"].pop("expected"),
        lambda r: r["content"]["bosses"]["1"]["facts"]["missing"].pop("playbook.html"),
        lambda r: r["content"]["bosses"]["1"].pop("sections_missing"),
        lambda r: r["outputs"]["report.html"].update(installed="b" * 64),
        lambda r: r["outputs"].pop("playbook.html"),
        lambda r: r.pop("outputs"),
        lambda r: r["wheel"]["payload"].pop("mismatched"),
    ],
)
def test_malformed_or_inconsistent_receipts_are_refused(repo: Path, damage: Any) -> None:
    data = json.loads((repo / "work/receipt.json").read_text(encoding="utf-8"))
    damage(data)
    put(repo, "work/receipt.json", data)
    with pytest.raises(ValueError, match="receipt"):
        rb.write(spec(repo), repo)


def test_a_failed_rewrite_keeps_every_earlier_byte(repo: Path) -> None:
    written(repo)
    paths = [
        repo / rb.BATCHES / "b1.json",
        repo / rb.RECEIPTS / "b1-cap.json",
        repo / rb.COVERAGE,
        repo / "tasks/raid-completion/coverage-matrix.csv",
    ]
    before = [p.read_bytes() for p in paths]
    put(repo, ARCHIVE_PATH, b"changed archive")  # fails only after the receipt copy
    with pytest.raises(ValueError, match="changed batch artifact"):
        rb.write(spec(repo), repo)
    assert [p.read_bytes() for p in paths] == before


def test_write_refuses_a_dirty_package_or_a_stale_receipt(repo: Path) -> None:
    put(repo, "src/necropsy/engine.py", "VALUE = 3\n")
    with pytest.raises(ValueError, match="differs from HEAD"):
        rb.write(spec(repo), repo)
    git(repo, "commit", "-qam", "engine change")
    with pytest.raises(ValueError, match="receipt engine differs from HEAD"):
        rb.write(spec(repo), repo)


def test_changed_manifest_bytes_fail_the_register(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import check_raid_coverage as crc

    _, records = written(repo)
    receipt = crc.Receipt.model_validate(records[CELL])
    assert crc.batch_problems(repo, receipt) == []
    path = repo / rb.BATCHES / "b1.json"
    path.write_bytes(path.read_bytes().replace(b'"b1"', b'"b2"'))
    assert crc.batch_problems(repo, receipt) == [
        f"missing or changed evidence: {rb.BATCHES}/b1.json"
    ]
    mixed = receipt.model_copy(
        update={"references": {**receipt.references, "render_review": receipt.references["batch"]}}
    )
    assert crc.batch_problems(repo, mixed) == [
        "a batch completion references exactly one manifest and nothing else"
    ]


def rendered(repo: Path, pages: bytes = b"page") -> rb.Render:
    """A batch over a receipt whose outputs are `pages`, and a renderer producing `pages`."""
    work = json.loads((repo / "work/receipt.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(pages).hexdigest()
    for name in rb.RENDERED:
        work["outputs"][name] = {"source": digest, "installed": digest}
    put(repo, "work/receipt.json", work)

    def render(archive: Path, sha256: str, entries: Path, out: Path) -> None:
        assert (archive.read_bytes(), entries.read_bytes()) == (b"archive", b"entries")
        out.mkdir(parents=True)
        for name in rb.RENDERED:
            (out / name).write_bytes(pages)

    return render


def test_refresh_reconfirms_an_engine_change_that_renders_the_same_pages(repo: Path) -> None:
    render = rendered(repo)
    written(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "batch")
    put(repo, "src/necropsy/engine.py", "VALUE = 2\n")
    git(repo, "commit", "-qam", "engine change")
    manifest = json.loads((repo / rb.BATCHES / "b1.json").read_text(encoding="utf-8"))
    records = {
        r["cell_id"]: r
        for r in json.loads((repo / rb.COVERAGE).read_text(encoding="utf-8"))["records"]
    }
    assert "stale engine verification: re-attest the batch" in problems(repo, manifest, records)
    assert rb.refresh("b1", repo, render) == 0
    manifest = json.loads((repo / rb.BATCHES / "b1.json").read_text(encoding="utf-8"))
    records = {
        r["cell_id"]: r
        for r in json.loads((repo / rb.COVERAGE).read_text(encoding="utf-8"))["records"]
    }
    head = git(repo, "rev-parse", "HEAD")
    assert manifest["refreshed"] == manifest["attested_at"] == head != manifest["commit"]
    assert records[CELL]["references"]["batch"][0]["sha256"] == sha(repo, f"{rb.BATCHES}/b1.json")
    assert problems(repo, manifest, records) == problems(repo, manifest, records, OTHER) == []


def test_refresh_accepts_pages_that_differ_only_in_the_release_version(repo: Path) -> None:
    def pages(version: str) -> dict[str, bytes]:
        analysis = f'{{"necropsy_version": "{version}"}}'.encode()
        key = hashlib.sha256(analysis).hexdigest()
        page = f"Necropsy {version} review key {key}, footer {key[:12]}".encode()
        return {"analysis.json": analysis, "report.html": page, "playbook.html": page + b"!"}

    work = json.loads((repo / "work/receipt.json").read_text(encoding="utf-8"))
    for name, data in pages("0.1.0").items():
        digest = hashlib.sha256(data).hexdigest()
        work["outputs"][name] = {"source": digest, "installed": digest}
    put(repo, "work/receipt.json", work)

    def render(archive: Path, sha256: str, entries: Path, out: Path) -> None:
        out.mkdir(parents=True)
        for name, data in pages(__version__).items():
            (out / name).write_bytes(data)

    written(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "batch")
    put(repo, "src/necropsy/engine.py", "VALUE = 2\n")
    git(repo, "commit", "-qam", "engine change")
    assert rb.refresh("b1", repo, render) == 0


def test_refresh_refuses_changed_pages_content_or_a_dirty_package(repo: Path) -> None:
    rendered(repo)
    written(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "batch")
    put(repo, "src/necropsy/engine.py", "VALUE = 2\n")
    git(repo, "commit", "-qam", "engine change")
    files = [repo / rb.BATCHES / "b1.json", repo / rb.COVERAGE]
    before = [f.read_bytes() for f in files]
    with pytest.raises(ValueError, match="differ from the receipt"):
        rb.refresh("b1", repo, rendered(repo, b"other"))
    guidance = repo / "src/necropsy/rules/classic_era/zones/mc_guidance.yaml"
    guidance.write_text(
        guidance.read_text(encoding="utf-8").replace("one", "uno"), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="differs from HEAD"):
        rb.refresh("b1", repo, rendered(repo))
    git(repo, "commit", "-qam", "content change")
    with pytest.raises(ValueError, match="content changed"):
        rb.refresh("b1", repo, rendered(repo))
    assert [f.read_bytes() for f in files] == before


def test_a_receipt_from_an_equivalent_earlier_commit_is_reused(repo: Path) -> None:
    put(repo, "src/necropsy/rules/classic_era/zones/bwl.yaml", "rule: bwl\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "another raid's rules")
    manifest, records = written(repo)
    assert manifest["commit"] != manifest["attested_at"] == git(repo, "rev-parse", "HEAD")
    assert problems(repo, manifest, records) == []
