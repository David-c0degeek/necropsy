# Release 0.8.0

Owner-delegated (Endgame, 2026-12-14; D037). Claude drives and reviews. No
Codex review (owner, 2026-11-12).

## Candidate

Commit `49d945fd55b282d5ecd27d7d7c0b3fe81f232391` on main. It stamps the ten version surfaces at 0.8.0 and
carries two release-tooling fixes found while preparing it:

- Windows setup loads Windows PowerShell's own archive module. The Windows
  desktop job had failed its fresh-bootstrap check on every push since
  2026-11-13: Windows PowerShell started by Python inherited PowerShell 7's
  module path, and PowerShell 7's Expand-Archive cannot unpack on .NET
  Framework. Reproduced locally with PowerShell 7.7.1's module path; a CI probe
  on a throwaway branch (deleted) showed the downloads themselves succeed.
- `build_release.py` writes `SHA256SUMS` with LF line endings on Windows.

The full local gate passed on the candidate's tree: 3021 passed, 29 skipped,
ruff, format, mypy and docs. Exact-SHA runs:
[CI 49534013443](https://github.com/David-c0degeek/necropsy/actions/runs/49534013443) passed on
all three OSes, and
[desktop 49534013451](https://github.com/David-c0degeek/necropsy/actions/runs/49534013451)
passed on all four platforms, with every bootstrap receipt passed (Windows
included, for the first time since 2026-11-13).

## Pre-publication proof

- Wheel, sdist and both installers are byte-identical across the four platform
  artifacts and to the bundle assembled locally with `build_release.py
  --require-all-desktop`.
- `sha256sum -c SHA256SUMS` passes for all eight assets.
- Local Windows `check_bootstrap.py` (fresh bootstrap, app update, checksum
  refusal, failed-upgrade preservation, GUI readiness) and
  `check_distribution.py` with the Haplina subset pass on the assembled bundle.
- The bundle wheel, installed in a fresh venv outside the checkout, replays two
  real Naxx captures (Warlock Destruction DPS Alliance, Priest Holy HPS
  Alliance). analysis.json, report.html and playbook.html are byte-identical to
  the source render.
- The draft's nine server digests and sizes equal the local files.

## Publication

[v0.8.0](https://github.com/David-c0degeek/necropsy/releases/tag/v0.8.0) was
published at 2026-12-15T12:19:22Z and marked latest. All nine files were
downloaded again without authentication; each matches the draft digest, and
`sha256sum -c` passes. Tag `v0.8.0` and origin/main are both `49d945fd55b2`.

## Tower

Not swapped. The capture campaign keeps its current image until it ends
(~2026-12-30); 08.7 stages the image from this published wheel (D037).
