# 08 — NAS evidence store and targeted follow-up (D034, D023)

Started 2026-12-13 as a DEEP unit on the owner's instruction: "run a deep
session"; no paid storage ("we won't be using money here, at all ... local / my
nas").

## Why

- 85 DPS and 18 HPS Naxx cells have fewer than 3 admitted comparison players.
  Only more comparisons close them: the targeted follow-up D023 (deferred by
  D024 when it helped 2 cells).
- New raw evidence (AQ40/BWL archives, follow-up supplements) cannot go to Git
  LFS: it costs money past the free quota. The 2.0 GB already in LFS stays; it is
  referenced by history and removing it from the tree frees nothing.

## Slices

| Slice | Content | Done when |
|---|---|---|
| 08.1 | D034 evidence store: content-addressed objects on Tower, a committed manifest of SHA-256 and size per repo path, `scripts/evidence_store.py` (`put`, `fetch`, `verify`) | Unit tests with a local store; a real round trip through Tower reproduces the bytes |
| 08.2 | AQ40/BWL custody: every finished AQ40/BWL archive in the store with its sidecars committed; no policy | `verify` passes from a clean fetch |
| 08.3 | D023 slice 0: the strict reader's raw proofs (actor dirs, pets, stream pages and request identity, encounter scopes) become functions over an archive and a provenance, used by V1–V4 unchanged | Every reader test, golden replay and the full gate pass with no output change |
| 08.4 | D023 slice A: `necropsy.live-supplement` kind, writer and strict reader built on 08.3; freezer supplement path | Refusal tests for every proof the CHALLENGE (mailbox 131) listed |
| 08.5 | D023 slice B: orchestrator and CLI `necropsy supplement`, fake WCL tests (moved rank, guardian refusal, minimum met, exhaustion, quota resume, generation mismatch, stale register) | Offline only |
| 08.6 | D023 slice C: the detector reads a source plus its chain and recounts from bytes | Register replay unchanged without supplements |
| 08.7 | Runner and queue integration, then the owner's spending ceiling | Separate checkpoint, after the campaign ends (~2026-12-30) |

## Invariants

- No existing archive, register entry, policy or reader output changes in
  08.1–08.3. Refactors are proven neutral by the full gate and golden replays.
- A store object is accepted only when its SHA-256 and size equal the manifest;
  a missing or different object fails loudly, never silently skips.
- The manifest and sidecars are committed; the store never holds the only copy
  of a pin.
- `open_snapshot` refuses a supplement. A supplement never becomes a cohort.

## Pre-mortem (continues PM-53)

| ID | Severity | Failure | Guardrail |
|---|---|---|---|
| PM-54 | High | The store is the only copy of evidence and Tower loses it | Store on the parity-protected array share `backups`; the PC keeps a working copy; manifest pins in Git. Off-site (CrashPlan) scope unverified |
| PM-55 | High | The 08.3 refactor changes what a reader accepts | Behaviour-neutral move only; full gate, all golden replays and reader refusal tests before and after |
| PM-56 | Medium | Golden tests silently skip when store objects are absent | Missing objects fail with the fetch command in the message |
| PM-57 | Medium | Supplement captures compete with the campaign for WCL quota | No live use before 08.7; serialized under one account owner |
| PM-58 | Medium | Windows writers change pinned bytes (CRLF) | Objects are binary; manifest written with LF; CRLF gate |

## 08.3 result (2026-12-13)

Two neutral hooks, no behaviour change:

- `V0Snapshot._selection()` returns the selected fights and source errors
  (by default from `_build_descriptor()`); every stream method reads
  `self._fights` / `self._source_errors` instead of the descriptor.
- `V1Snapshot._class_name()` and `_faction()` replace the six direct
  `live.subject` reads in the proof paths (`_prove_actors`, `_check_reports`,
  `scoped_reports`, `combatant_contexts`).

## 08.4 result (2026-12-13)

- `LiveProofs` (subject-free: zone, endpoint, fights, bosses, streams, report
  sets, limitations) is the base of `LiveSnapshotFile`; `LiveProofsV2` adds
  encounter streams. Proof methods read `_proofs()`; snapshot-only checks keep
  `_file()`. New V1 hooks `_cross_faction()` and `_subject_name()`, and
  `_selected_fights()` shared by the descriptor and the supplement.
- `v1_writer.write_members` is the one publish path (read-back, set lock,
  rollback) for snapshots and supplements.
- `necropsy/snapshot/supplement.py`: `Supplement` declaration, `SupplementFile`
  marker (`LiveProofsV2` + declaration, V4 stream types, `stream_format` 2–4),
  `SupplementReader(V4Snapshot)`, `read_supplement`, `write_supplement`.
  `open_snapshot` refuses the kind. Ledger rows are (page, 0-based row) of the
  saved leaderboard and must be its rows in order; a repeated identity may be
  recorded as `skipped`. Candidates, captured ledger rows, participants and
  complete boss entries are bijective; failed boss entries are the
  `attempted-here` rows. Cell metric may be `dps` or `hps`.
- Freezer: `compute` accepts the supplement kind for a uniquely listed
  candidate and binds the cell (class by WCL ID, category, metric, zone,
  partition 1) and the boss key (faction, zone, encounter). Raw faction is
  proven by the strict reader, not the freezer. Freezer SHA pins in both DPS
  matrices updated (cd8a991e… → 97bc7e4e…).
- Tests: tests/integration/test_supplement_archive.py (round trip, refused
  candidate kept, 16 declaration refusals, digest pins, 15 read-side tampers
  incl. the three mailbox-131 accepts), 10 freezer supplement cases.

## 08.4 design notes

- Writer: reuse `v1_writer.build_members(acquisition, store)` for the raw
  members and proofs of the candidates, then replace the marker with the
  supplement marker. No second writer of raw members.
- Marker: the V4 proof body (zone, endpoint, fights with `kind: "top"`
  participants only, bosses with cohort entries only, streams,
  encounter_streams, report_sets, limitations) plus the D023 fields (source,
  contract, cell, ledger, budget, candidates, stop, source_admitted), and no
  `subject`, `top_n` or `cohort`.
- Typing: split a subject-free base model (`LiveProofs`) out of
  `LiveSnapshotFile`/`V2`/`V3`/`V4` so the proof methods take `LiveProofs`;
  `LiveSnapshotFile` adds subject, cohort and top_n. Narrowing `subject` in a
  subclass is not allowed (Liskov), so the split is required.
- Reader: `SupplementReader(V4Snapshot)` overrides `_file` (supplement model),
  `_selection` (fights from the marker; no descriptor), `descriptor()` (raises
  SnapshotError), `_class_name`/`_faction` (from `cell`), `_canonical` (zone
  and encounter names, no subject) and runs the D023 relationship checks from the
  parked patch (`workspace/parked-d023-20261027/slice-a.patch`,
  `_relationships`). `open_snapshot` refuses the supplement kind.
- Freezer: `compute` accepts the supplement kind and binds the spec to the
  candidate row and the cell (parked patch hunk, rebased on D028–D033 and v4).
- Acquisition: `acquire._acquire_comparisons` and `Run` already take one
  candidate at a time; the orchestrator (08.5) drives them without a subject
  entry.
