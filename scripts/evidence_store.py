"""Keep raw evidence on the NAS instead of Git LFS (D034).

Usage: uv run python scripts/evidence_store.py put PATH...
       uv run python scripts/evidence_store.py fetch [PATH...]
       uv run python scripts/evidence_store.py verify [--remote]

Objects are content-addressed under the store root as `objects/<aa>/<sha256>`.
The committed manifest (`tests/golden/raids/evidence-store.json`) pins each
object's repository path, SHA-256 and size; the files themselves are ignored by
Git. `put` uploads a file and adds its pin; an existing pin never changes.
`fetch` restores missing or different files and accepts only exact bytes.
`verify` checks the checkout against the manifest, and with `--remote` also
every stored object. A store is `host:/path` (reached with ssh and scp) or a
local directory. Any mismatch fails; nothing is skipped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests/golden/raids/evidence-store.json"
STORE = "unraid:/mnt/user/backups/necropsy-evidence"


class StoreError(Exception):
    """The store, the manifest or a file disagrees with a pin."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _remote(store: str) -> tuple[str, str] | None:
    """`host:/path` is remote; a local path (a Windows drive included) is not."""
    host, sep, path = store.partition(":")
    if not sep or len(host) == 1 or not path.startswith("/"):
        return None
    return host, path


def _object(sha: str) -> str:
    return f"objects/{sha[:2]}/{sha}"


def _run(*args: str) -> str:
    done = subprocess.run(args, capture_output=True, text=True, check=False)
    if done.returncode:
        raise StoreError(f"{args[0]} failed: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout


def _stored_digest(store: str, sha: str) -> tuple[str, int] | None:
    """The digest and size of a stored object, or None when it is absent."""
    remote = _remote(store)
    if remote is None:
        path = Path(store) / _object(sha)
        return (sha256(path), path.stat().st_size) if path.exists() else None
    host, root = remote
    target = f"{root}/{_object(sha)}"
    out = _run(
        "ssh", host, f"test -f '{target}' && sha256sum '{target}' && stat -c %s '{target}' || true"
    )
    lines = out.split()
    return (lines[0], int(lines[2])) if len(lines) == 3 else None


def _upload(store: str, source: Path, sha: str) -> None:
    remote = _remote(store)
    if remote is None:
        target = Path(store) / _object(sha)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".partial")
        shutil.copyfile(source, partial)
        partial.replace(target)
        return
    host, root = remote
    stored = f"{root}/{_object(sha)}"
    _run("ssh", host, f"mkdir -p '{root}/objects/{sha[:2]}'")
    _run("scp", "-q", str(source), f"{host}:{stored}.partial")
    _run("ssh", host, f"mv '{stored}.partial' '{stored}'")


def _download(store: str, sha: str, target: Path) -> None:
    remote = _remote(store)
    if remote is None:
        source = Path(store) / _object(sha)
        if not source.exists():
            raise StoreError(f"object {sha} is not in the store")
        shutil.copyfile(source, target)
        return
    host, root = remote
    _run("scp", "-q", f"{host}:{root}/{_object(sha)}", str(target))


def load(manifest: Path) -> dict[str, Any]:
    if not manifest.exists():
        return {"version": 1, "store": STORE, "objects": []}
    data: dict[str, Any] = json.loads(manifest.read_bytes())
    if data.get("version") != 1 or not isinstance(data.get("objects"), list):
        raise StoreError(f"{manifest} is not a version 1 evidence manifest")
    paths = [o["path"] for o in data["objects"]]
    if len(paths) != len(set(paths)):
        raise StoreError(f"{manifest} pins a path twice")
    return data


def save(manifest: Path, data: dict[str, Any]) -> None:
    data["objects"].sort(key=lambda o: o["path"])
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    manifest.write_text(text, encoding="utf-8", newline="\n")


def _relative(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        raise StoreError(f"{path} is outside the repository") from None


def put(root: Path, manifest: Path, store: str, paths: Sequence[Path]) -> list[str]:
    data = load(manifest)
    pins = {o["path"]: o for o in data["objects"]}
    added = []
    for path in paths:
        rel = _relative(root, path)
        sha, size = sha256(path), path.stat().st_size
        if rel in pins:
            if (pins[rel]["sha256"], pins[rel]["bytes"]) != (sha, size):
                raise StoreError(f"{rel} is pinned to other bytes; a pin never changes")
            continue
        stored = _stored_digest(store, sha)
        if stored is None:
            _upload(store, path, sha)
            stored = _stored_digest(store, sha)
        if stored != (sha, size):
            raise StoreError(f"stored object for {rel} differs after upload: {stored}")
        pins[rel] = {"path": rel, "sha256": sha, "bytes": size}
        added.append(rel)
    data["objects"] = list(pins.values())
    save(manifest, data)
    return added


def fetch(root: Path, manifest: Path, store: str, only: Sequence[str] = ()) -> list[str]:
    data = load(manifest)
    wanted = set(only)
    unknown = wanted - {o["path"] for o in data["objects"]}
    if unknown:
        raise StoreError(f"not in the manifest: {sorted(unknown)}")
    restored = []
    for pin in data["objects"]:
        if wanted and pin["path"] not in wanted:
            continue
        target = root / pin["path"]
        if (
            target.exists()
            and target.stat().st_size == pin["bytes"]
            and sha256(target) == pin["sha256"]
        ):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=target.parent, suffix=".partial")
        os.close(handle)
        partial = Path(name)
        try:
            _download(store, pin["sha256"], partial)
            got = (sha256(partial), partial.stat().st_size)
            if got != (pin["sha256"], pin["bytes"]):
                raise StoreError(f"{pin['path']}: the store returned other bytes {got}")
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        restored.append(pin["path"])
    return restored


def verify(root: Path, manifest: Path, store: str, *, remote: bool = False) -> list[str]:
    problems = []
    for pin in load(manifest)["objects"]:
        target = root / pin["path"]
        if not target.exists():
            problems.append(f"{pin['path']}: missing; run scripts/evidence_store.py fetch")
        elif (sha256(target), target.stat().st_size) != (pin["sha256"], pin["bytes"]):
            problems.append(f"{pin['path']}: bytes differ from the pin")
        if remote and _stored_digest(store, pin["sha256"]) != (pin["sha256"], pin["bytes"]):
            problems.append(f"{pin['path']}: the stored object is missing or differs")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--store", help="defaults to the manifest's store")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("put").add_argument("paths", nargs="+", type=Path)
    sub.add_parser("fetch").add_argument("paths", nargs="*")
    sub.add_parser("verify").add_argument("--remote", action="store_true")
    args = parser.parse_args(argv)
    store = args.store or load(args.manifest)["store"]
    try:
        if args.command == "put":
            for rel in put(ROOT, args.manifest, store, args.paths):
                print(f"stored {rel}")
        elif args.command == "fetch":
            for rel in fetch(ROOT, args.manifest, store, args.paths):
                print(f"fetched {rel}")
        else:
            problems = verify(ROOT, args.manifest, store, remote=args.remote)
            print("\n".join([*problems, f"{len(problems)} problem(s)"]))
            return int(bool(problems))
    except StoreError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
