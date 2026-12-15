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
| 08.5 | D023 slice B: orchestrator and CLI (`scripts/capture_supplement.py`; DONE 2026-12-14), fake WCL tests (moved rank, guardian refusal, minimum met, exhaustion, quota resume, generation mismatch, stale register) | Offline only |
| 08.6 | D023 slice C: the detector reads a source plus its chain and recounts from bytes (DONE 2026-12-14) | Register replay unchanged without supplements |
| 08.7 | Runner and queue integration under the owner's spending ceiling (recorded below; code DONE 2026-12-14) | Deployed after the campaign ends (~2026-12-30), pilot first; needs a release from main |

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

## 08.5 result (2026-12-14)

- `scripts/capture_supplement.py`: `preflight` (register, source and chain
  pins; known identities; `source_admitted`), `capture` (leaderboard walk,
  checkpoint and resume, draft supplement per captured candidate, freezer
  admission, final re-judge from the published bytes) and `main` (CLI; exit 1
  refused, 3 quota).
- `comparison_followup.judge` is the one per-comparison admission (detector and
  orchestrator). The register golden replay is unchanged.
- Made public for the script: `cohort.row_candidate`, `is_subject`,
  `key_mismatch` and `acquire.boss_coverage`.
- Tests: tests/integration/test_capture_supplement.py (16), covering minimum-met,
  guardian refusal, moved rank, exhaustion with an other-faction row and a
  repeated identity, the attempt and row limits, quota resume (reserved slot
  charged once), generation change, six stale-register refusals before any
  request, chain order, CLI refusal, and the real freezer's verdict reproduced
  from the published bytes.
- Gap: on fake WCL data the real freezer refuses (`wrong/private report`).
  Every admitted path is tested with a stubbed judgement.
- Gap: no live run. Live use waits for 08.7 (ceiling decided, see below).
- 08.6 should reuse `preflight`'s source and chain identity reading when it
  recounts.

## 08.7 spending ceiling (owner decision, 2026-12-14)

Per cell, the capture stops at the first limit reached:
- **Target:** the minimum of 3 admitted same-faction comparisons. No capture beyond it.
- **Captures started:** at most 2 × the cell's shortfall, capped at 6.
- **Leaderboard rows examined:** at most the top 50.
- A cell that reaches a cap before the target is recorded as exhausted. It is not retried.

Rollout order:
1. Pilot on 5–8 cells with mixed shortfalls, including HPS cells. Measure the
   freezer admission rate of new captures and the WCL points per capture.
2. Recalibrate the factor: more than 70% admitted, use 1.5×. Under 30%, stop and
   find the refusal cause before spending more.
3. Then run the rest, smallest shortfall first, in quota left after the campaign.

Out of scope for this ceiling: the 7 DPS contradictions and the 10 HPS
`kill: false` cells. More captures do not resolve them.

## 08.7 result (2026-12-14, code only; not deployed)

- 2026-12-15: the three Horde Anub'Rekhan cells that report 3f2GVmrKdvBjzcNL
  blocked (Warrior Protection, Warrior Fury, Shaman Restoration; 1, 0 and 0
  admitted of 3) are among the 105 follow-ups. That report's rows stay refused
  in the register because its archive has no `pets.json`, and supplements only
  add new candidates. Since e4fd3b5 the analyzer also leaves the fight out of
  pages (D038). The freezer has no clock check, so a supplement candidate from
  another compressed fight could still count toward the minimum; the pages would
  still leave it out.

- Queue version 3 (`scripts/capture_runner.py`): follow-up entries
  (`"kind": "supplement"`) come after every capture entry. Each one carries
  `encounter_id`, `source_sha256`, `limit` and `rows_limit`; the queue carries
  `followup_register_sha256`.
  - The runner refuses to load the queue without the pinned register (`--register`).
  - Follow-ups start only after every raid stage has passed.
  - The source is taken from the runner's own captured archives by SHA-256. A
    missing source refuses the entry without running it.
  - The checkpoint is `.necropsy-supplement/state.json`.
  - Exit 4 (`source-limit`) becomes PARTIAL "ended below the minimum" and is final.
  - A refusal ends the entry with one alert.
  - `extend-queue` appends follow-ups to the deployed v2 queue.
- `capture_supplement.py`: `--source` (still pin-checked) and `--outcome-json`
  (the runner's receipt). Exits: 0 for minimum-met, 4 for limit, rows-limit or
  exhausted, 1 for refused, 3 for a quota stop with the observed reset.
  Unexpected errors write no receipt, so the runner pauses for attention
  (fail closed; this includes transient network errors).
- `capture_queue.py followup` builds the queue.
  - A cell is followed up when the register asks for more comparisons, it is
    below the minimum, no packaged policy covers it, and no refusal is a
    contradiction or "not a kill".
  - Order: smallest shortfall first.
  - Ceiling constants: `FOLLOWUP_ROWS`, `FOLLOWUP_CAPTURES_PER_MISSING`,
    `FOLLOWUP_MAX_CAPTURES`.
- Image: `stage_capture_image.py --register` stages the register. Every
  context gets the follow-up scripts. The Dockerfile smoke-imports
  `capture_supplement.py`, and the entrypoint passes `--register` when the
  register is present.
- Real data, 2026-12-14: the builder appends 105 entries (87 DPS, 18 HPS) to
  the campaign queue. Limits: 62 cells at 2, 24 at 4, 19 at 6; at most 334
  captures.
- Rehearsal on Tower, with copies of the live queue and state and no network:
  - a throwaway image was built from a local wheel;
  - `extend-queue` kept all 127 entries and appended 105;
  - 103 of the 105 sources were found among the runner's archives;
  - `preflight` passed on a real cell.
  - The image and its directory were removed afterwards.
- The two missing sources are the Balance Druid Alliance cells at Loatheb and
  Patchwerk. They point at the measurement archive
  (`naxx-balance-v2-measurement`), which the runner never captured, so they
  will be refused as "source not among this runner's captures".
- Tests:
  - tests/unit/test_capture_followup.py (13): stage wait, command, final
    partial, refusal alert, missing source, quota resume, six bad queues, the v2
    to v3 extension, the builder's selection and ceiling;
  - 3 receipt cases and a moved-source case in test_capture_supplement.py;
  - 4 staging cases.
- Pilot (7 cells, at most 24 captures):
  `followup-51115-druid-balance-hps-alliance`,
  `followup-51118-shaman-restoration-hps-horde`,
  `followup-51107-rogue-assassination-dps-horde`,
  `followup-51111-hunter-marksmanship-dps-horde`,
  `followup-51113-warrior-protection-dps-alliance`,
  `followup-51118-mage-fire-dps-alliance`,
  `followup-51115-warlock-destruction-dps-horde`.
- Deploy steps, after the campaign ends:
  1. Release main. The capture image installs the release wheel, and 0.7.1
     predates the supplement code.
  2. Run `capture_queue.py followup --only` with the pilot IDs, then commit
     the queue and its pin.
  3. Stage with `--queue`, `--queue-pin` and `--register`; build on Tower.
  4. Stop the runner, run `extend-queue`, swap the image, start it.
  5. Measure the admission rate and points per capture, then recalibrate
     (more than 70% admitted: 1.5x; under 30%: stop and diagnose).
  6. Append the rest.

## 08.6 result (2026-12-14)

- `comparison_followup.apply_supplements` (CLI `--supplement`, repeatable) runs
  after `cells`. For each supplement it:
  - reads it strictly and groups it by source SHA-256 and cell;
  - requires exactly one matching source cell among the given archives;
  - orders the cell's supplements by chain length and requires each one's chain
    to name exactly the earlier ones (a fork or a missing parent is refused);
  - checks every ledger claim against the source's identities
    (`source_identities`) and the earlier supplements;
  - re-admits every candidate with `judge` from the supplement's bytes;
  - sets `supplements` and recounts the cell with `classify`.
- Source identity reading (`identity`, `source_identities`) and classification
  (`classify`) are shared with `capture_supplement.preflight`.
- The contract digests are not compared: candidates are re-admitted under the
  current freezer, so an older contract cannot count. `min_same_faction` is the
  current packaged value.
- Tests (4 more in tests/integration/test_capture_supplement.py):
  - a recount to minimum-met, with a no-supplement call unchanged;
  - the detector's own verdict overrides the capture's;
  - a fork and a missing source cell are refused;
  - a false `retained-in-source` claim is refused.
- Register golden replay: unchanged.

## 08.5 design notes (2026-12-14)

- **Where.** The admission freezer is a repo script, independent of the analyzer,
  so the package cannot import it. The orchestrator is therefore the repo script
  `scripts/capture_supplement.py`. It drives package APIs (`Run`, `run.verify`,
  `run.entry`, `cohort.fetch_page`/`pages`, `finalize_reports`,
  `write_supplement`). It is not a `necropsy supplement` subcommand of the wheel.
  Runner integration (08.7) must ship the freezer with it.
- **Shared admission.** The per-comparison spec and judgement in
  `comparison_followup.cells` become one function: actor resolution, unique
  published row, exclusion-neutral rule and freezer call. The detector and the
  orchestrator both call it. An unverified result (exclusions exercised) is
  recorded as `refused` with an `unverified:` reason. It is never admitted.
- **Preflight, no network.** The script reads the register (SHA-256 of its bytes).
  It requires exactly one cell for the configuration and encounter, with
  `followup == "more-comparisons"`. The source archive must match the
  register's pin, and its entries sidecar must exist. Every `--chain`
  supplement must strictly read, have the same cell, source and register, and
  each one's chain must be the earlier ones in order. `source_admitted` is the
  register's admitted players plus the chain's admitted candidates, distinct by
  name and realm. A cell already at the minimum is refused.
- **Identity.** Each identity is (name, `realm_key(server)`).
  - In the source, complete same-cell cohort entries are `retained-in-source`;
    other entries are `attempted-in-source`.
  - Candidates and attempted rows of the chain are `attempted-in-chain`.
  - The source subject's row is `skipped`, and so is a repeated identity.
- **Walk.** The script pages the cell's leaderboard with the source subject's
  context (class, category, metric, faction, zone, partition 1). It reuses pages
  saved in the checkpoint. For each row in order:
  1. If the row is the wrong class or spec, hard mode, or has no report, it is
     `skipped` with that reason.
  2. Otherwise the faction is checked with `run.verify`. If it is not the
     cell's, the row is `skipped` ("observed X" or "faction unknown").
  3. Otherwise a budget slot is reserved in the checkpoint and `run.entry` runs.
     A complete entry is finalized and written as a provisional supplement, then
     judged with the shared admission. A failed entry is `attempted-here`.
- **Stops.** The walk stops at `minimum-met` (source plus chain plus admitted
  here reaches the minimum), `limit` (attempted equals limit), `rows-limit` or
  `exhausted` (no more pages). A rate or points stop is `quota`: the
  checkpoint keeps the reserved slot and the pages, and `--resume` continues
  without charging a second slot. A changed report revision under a captured
  candidate refuses the run and publishes nothing.
- **Publish.** The final supplement is written with the real admissions. Every
  candidate is then re-judged from the published bytes, and any difference
  refuses the run.
