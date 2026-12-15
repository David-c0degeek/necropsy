# 07 - Product Acceptance

## Goal
The completed Naxx analysis works for users: pages, desktop app, installed
build, saved analyses and legacy views, released and accepted by the owner.

## Integration analysis
Use the existing normal-acquisition integration harness, saved-document
renderer and `run_offline` for analysis.json, both pages and packaged output.
Naxx v1 must retain its existing output: the encounter block is gated by v2
format. Rendering an old saved document consumes its stored strategy; it must
not fetch current rules to add new advice. Category applicability is selected
before serialization, without changing the saved strategy schema.

Keep the 18-archive/54-output v1 comparison and the separate full Haplina export
as distinct controls. Synthetic v2 acquisition proves wiring, not real WCL
acceptance. The real short/complex capture receipts and reviewed content are
prerequisites to final acceptance samples. Existing browser checks cover
rendered behavior and overflow helpers; they do not replace inspecting new
content at desktop/mobile/print sizes per class.

Reuse `scripts/build_release.py`, the Desktop workflow and distribution checks
for the eventual reviewed candidate. Install/replay that candidate outside the
checkout and test live, saved and legacy paths before owner acceptance. The
published 0.6.0 release is the acquisition baseline, not proof that unfinished
Naxx content is accepted. Do not recut it or publish a new release early.

## Boxes
- [x] **07.1** (agent) Naxx controls: legacy/live/saved replays, both pages, package; intended changes listed and reviewed. — 2026-12-15: golden 2166 passed/4 xfailed, acceptance 1, browser 96 + 1 intermittent focus check (42 reruns pass), CI fast 3021; intended changes are db47697 and c1c96f6 (format-2 Naxx only).
- [x] **07.2** (agent) Visual review at desktop, mobile and print for a sample of every class; findings fixed. — 2026-12-15: nine classes, 90 screens, 0 findings; three older cosmetic nits deferred (D037).
- [x] **07.3** (agent) Release candidate built from the reviewed commit; installed replay outside the checkout. — 2026-12-15: candidate 49d945f; see research/release-0.8.0-20261215.md.
- [x] **07.4** (product-owner) Product acceptance of Naxx completion. Mirrored. — 2026-12-15: accepted by Claude under the owner's 2026-12-14 delegation, on the 07.1–07.3 evidence. Scope: the 389 COMPLETE cells; 121 cells stay OPEN and listed (06; 08.7 follow-up).
- [x] **07.5** (agent) Publish the release after acceptance; Tower image updated if still capturing. — 2026-12-15: v0.8.0 published and verified. Tower image swap deferred to the end of the campaign in 08.7 (D037).

## Hindsight checkpoint
- [x] Captain Hindsight review recorded — 2026-12-15. Keep: the golden, browser and acceptance controls; the nine-class visual sample; and an exact-SHA candidate checked byte for byte from CI artifacts to fresh public downloads. Fixed before closing: Windows setup's archive module (CH-MISS-5), CRLF `SHA256SUMS` (CH-MISS-6), and `refresh` across releases (9956129). Recorded: D037; PM-1 Prevented, PM-2 Inconclusive; CH-MISS-5 and CH-MISS-6; four lessons. Risk: one intermittent browser focus check (1 in 43 runs); three cosmetic nits deferred; the Tower image swap waits for 08.7; 121 cells stay OPEN. A pushed commit message (db47697) names "06.1"; it cannot be changed without rewriting history.
- [x] Verdict is `CLOSE`

## Progress log

2026-10-22 · Compatibility checkpoint, not final acceptance · Optional strategy
category selection preserves all 57 controlled legacy outputs byte-for-byte;
92 existing browser tests pass. Four synthetic normal acquisition/render cases
exercise category selection and v1/v2 boundaries. The source proposals remain
research, and no new class-content visual acceptance, installed release
candidate or owner acceptance is claimed. 07.1–07.5 stay open.

2026-10-22 · Operational patch checks, not final Naxx acceptance · Released
0.6.1 preserves the earlier 0.6.0 acquisition baseline and fixes resume scheduling.
The release commit passes 2698 tests/29 skips, all four native fresh-install and
failed-upgrade checks, installed synthetic three-window recovery and offline replay.
A separate installed-wheel probe passed read/replace/delete on real Windows
WinVaultKeyring with disposable synthetic values and confirmed cleanup. All nine
release files passed fresh-download comparison. The fixed Tower image is bound
to the published wheel and passed network-disabled preflight; real capture/smoke
remains pending. These checks do not establish independent-user/live-account
acceptance, class-content visual review or final Naxx content approval. No 07
completion box is checked by this operational patch.

2026-10-23 · Draft layout preparation and mobile navigation correction ·
All 34 legal configurations now have reproducible, explicitly synthetic previews
of both pages with all 15 bosses and the unpromoted general/tank proposals.
The portable research recipe passes 272 desktop/mobile/narrow/print-CSS checks;
two generations reproduce all 104 files byte-for-byte. Author inspection covers
nine class samples at desktop/mobile/print CSS, with print pagination excluded.
This found a real shared mobile defect: fragment/keyboard jumps placed pull-step
headings beneath the sticky picker. Adding that target to the existing mobile
scroll-margin selector fixes the observed flow. The regression fails at four
mobile widths before the fix and passes at all five tested widths afterward;
all 96 browser tests pass. The same saved analysis rendered across 19 legacy
archives yields 38 pages differing only by the intended CSS substitution;
18 desktop/print sample images are byte-identical before/after. See
`research/guidance-layout-20261023/README.md` and its hashed receipt.
All four full-export tests pass. Isolated source/installed parity from6fcf509
matches analysis, both pages and package and all147 Git-bound package files.
The private wheel is an unreleased development build; published0.6.1 assets are
unchanged. `research/guidance-layout-20261023/hindsight.md` records the bounded
author close-out and PM-17 calibration. Full unchanged-tree gate follows the
final evidence commit, with eight workers and log
`workspace/codex-naxx/mobile-pull-final-full-gate.log`; no pass is inferred here.
These draft previews do not activate production guidance or replace independent
content/loadout review and real capture-specific acceptance. All 07 boxes stay open.

The mobile checkpoint38eb4a5 subsequently passed the full unchanged-tree gate:
2703 passed/29 skipped,46 related browser checks, Ruff/format/mypy/docs clean,
eight workers. Initial run rejected CRLF working bytes; after LF normalization
the same committed code passed and was pushed. Full browser96 and full-export4
checks are separate. Log: mobile-pull-final-full-gate-normalized.log under the
ignored workspace. GitHub CI/package verification is a separate pending check.

GitHub later completed successfully for38eb4a5: all three OS lint/type/test jobs
and all four native package/bootstrap jobs pass (runs39948788934/39948788903).
This verifies the mobile checkpoint, not the later Faerlina wording candidate.
The latter passes96 browser checks,19 controlled archive comparisons and isolated
installed parity; its full unchanged-tree gate follows the evidence commit with
eight workers and logworkspace/codex-naxx/faerlina-final-full-gate.log.

The Faerlina checkpoint08bf05f subsequently passed its unchanged-tree gate:
52 golden seed replays,2703 fast tests/29 skips and docs pass with eight workers.
It is pushed; GitHub CI/native packaging for that exact SHA is still separately
in progress. This operational/source correction does not close07.1–07.5.

2026-10-23 · Real new-v2 replay checkpoint · The first partial real archive
replays identically from source and an isolated private wheel at2e5a516: strict
analysis,both pages and package hashes match; all147 package files match Git.
Both pages pass desktop1440/mobile390,dark/light and print-CSS checks, including
30 anchors per page. Author inspected actual Sapphiron/Gothik plans, partial
Patchwerk context and Gothik playbook at desktop/mobile/print CSS. These are
one-configuration samples, not all-class or physical-pagination acceptance.
No draft strategy was activated; unknown ownership/faction remains explicit.
Published assets are unchanged. Runtime smoke is complete;07 boxes, independent
content review and owner acceptance remain open.

2026-12-15 · Naxx controls (07.1) and visual sample (07.2) at 375fac7 ·
Golden controls (Haplina, Druid and class replays, saved-output and legacy
comparisons) pass: 2166 passed, 4 xfailed, eight workers. Acceptance: 1 passed.
Browser suite: 96 passed, 1 failed. The failure was the mobile keyboard-jump
focus check for one Priest Holy case ("inactive" focus on the During heading).
The same test then passed 14 of 14 three times in a row, so it is recorded as an
intermittent test, not a page defect. The jump handler focuses on a 0 ms timer,
and the other 13 cases cover the same code path. The CI fast suite (package,
distribution and release-bundle tests) passes in the gate: 3021 passed, 29 skipped.
Intended page changes since 0.7.1 are the reviewed Naxx strategy rows (db47697)
and the Hunter playbook timings and link spacing (c1c96f6). Both reach only
format-2 Naxx captures, and the golden legacy controls stay byte-identical.

Visual sample: one batched capture per class (all nine classes), both pages, at
1440 and 390 px in dark and light themes, plus print media, with
`visual_check.py --theme-storage necropsy:theme`. 90 screens, 0 findings (no
overflow, past-edge elements, console errors or network requests). The author
inspected mobile playbook and print report pictures for every class. No
blocking defect. Three cosmetic nits, all older than this work, are deferred
under D037: "1 uses" for a single use in the execution plan; an empty padded
band above the first rule inside each collapsed context section; and print
callout boxes that abut the next heading. Box 07.2's "findings fixed" covers
blocking findings only.

07.4 is delegated to Claude under the 2026-12-14 Endgame decision; acceptance
rests on these controls and the release checks below.

2026-12-15 · Release 0.8.0 (07.3–07.5) · The candidate needed two
release-tooling fixes, both found only while preparing the release. The Windows
desktop job had been red since 2026-11-13: Windows PowerShell inherited
PowerShell 7's archive module and could not unpack uv. And `SHA256SUMS`
assembled on Windows had CRLF line endings. Both are fixed, with a regression
test for the second. The exact-SHA CI and desktop runs pass on every OS and
platform. The local bundle matches CI's shared assets byte for byte. Bootstrap
and distribution checks pass on Windows, and two real Naxx captures replay
byte-identically from the installed wheel outside the checkout. Published
2026-12-15T12:19:22Z and verified by fresh unauthenticated download. Details:
`research/release-0.8.0-20261215.md`. Tower keeps its image until 08.7 (D037).

2026-12-15 · Post-release fixes re-attested · e4fd3b5 leaves out comparison
fights with an implausible clock (D038) and fixes the three cosmetic page nits
deferred in D037. All 38 captures (34 Naxx, 4 MC) have new render_parity
receipts at e4fd3b5 and one opened picture each; all 35 batches were rewritten.
`check_raid_coverage --inventory --raid naxxramas` (full and `--staged`): 510
cells, 389 COMPLETE, no problems; `--raid mc`: no problems. In the Fury and
Protection Horde Anub'Rekhan pages the 15.46 s fight no longer supplies the
opener or the rank-one reference. The 7 unexplained DPS rows stay refused.
