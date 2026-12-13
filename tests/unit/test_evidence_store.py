"""The NAS evidence store keeps exact bytes behind committed pins (D034)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import evidence_store as es


def setup(tmp_path: Path) -> tuple[Path, Path, str, Path]:
    root, store = tmp_path / "repo", tmp_path / "store"
    root.mkdir()
    store.mkdir()
    archive = root / "tests/golden/raids/store/aq40/a.zip"
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"raw evidence \r\n bytes")
    return root, root / "manifest.json", str(store), archive


def test_put_pins_and_fetch_restores_the_exact_bytes(tmp_path: Path) -> None:
    root, manifest, store, archive = setup(tmp_path)
    original = archive.read_bytes()
    assert es.put(root, manifest, store, [archive]) == ["tests/golden/raids/store/aq40/a.zip"]
    pin = json.loads(manifest.read_bytes())["objects"][0]
    assert pin == {
        "path": "tests/golden/raids/store/aq40/a.zip",
        "sha256": es.sha256(archive),
        "bytes": len(original),
    }
    assert b"\r\n" not in manifest.read_bytes()
    archive.unlink()
    assert es.verify(root, manifest, store)[0].endswith(
        "missing; run scripts/evidence_store.py fetch"
    )
    assert es.fetch(root, manifest, store) == [pin["path"]]
    assert archive.read_bytes() == original
    assert es.verify(root, manifest, store, remote=True) == []
    assert es.fetch(root, manifest, store) == []  # already exact
    assert es.put(root, manifest, store, [archive]) == []  # same pin again


def test_a_pin_never_changes(tmp_path: Path) -> None:
    root, manifest, store, archive = setup(tmp_path)
    es.put(root, manifest, store, [archive])
    archive.write_bytes(b"other bytes")
    with pytest.raises(es.StoreError, match="pinned to other bytes"):
        es.put(root, manifest, store, [archive])
    assert es.verify(root, manifest, store) == [
        "tests/golden/raids/store/aq40/a.zip: bytes differ from the pin"
    ]


def test_fetch_refuses_a_corrupt_store_object(tmp_path: Path) -> None:
    root, manifest, store, archive = setup(tmp_path)
    es.put(root, manifest, store, [archive])
    sha = es.sha256(archive)
    (Path(store) / es._object(sha)).write_bytes(b"tampered")
    archive.unlink()
    with pytest.raises(es.StoreError, match="the store returned other bytes"):
        es.fetch(root, manifest, store)
    assert not archive.exists()
    assert not list(archive.parent.glob("*.partial"))
    assert "stored object is missing or differs" in es.verify(root, manifest, store, remote=True)[1]


def test_unknown_paths_outside_files_and_duplicate_pins_are_refused(tmp_path: Path) -> None:
    root, manifest, store, archive = setup(tmp_path)
    with pytest.raises(es.StoreError, match="outside the repository"):
        es.put(root, manifest, store, [tmp_path / "elsewhere.zip"])
    es.put(root, manifest, store, [archive])
    with pytest.raises(es.StoreError, match="not in the manifest"):
        es.fetch(root, manifest, store, ["tests/other.zip"])
    data = json.loads(manifest.read_bytes())
    data["objects"].append(dict(data["objects"][0]))
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(es.StoreError, match="pins a path twice"):
        es.load(manifest)


@pytest.mark.parametrize(
    ("store", "remote"),
    [
        (
            "unraid:/mnt/user/backups/necropsy-evidence",
            ("unraid", "/mnt/user/backups/necropsy-evidence"),
        ),
        ("C:/stores/evidence", None),
        ("relative/store", None),
    ],
)
def test_only_host_and_absolute_path_is_a_remote_store(
    store: str, remote: tuple[str, str] | None
) -> None:
    assert es._remote(store) == remote
