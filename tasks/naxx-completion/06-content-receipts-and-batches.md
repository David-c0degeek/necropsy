# 06 - Content, Receipts And Batches

## Goal
Sourced boss × class guidance for all 15 bosses and every configuration, a clean
receipt for every capture, and batch registrations that turn cells COMPLETE.

## Integration analysis
Reuse the existing strategy seam, `guidance_lint.py`, `render_parity.py` and
`raid_batch.py`. `analysis/encounters/strategy.py` now accepts an optional
comparison category, canonicalized by the existing ranking taxonomy. Restricted
rows require a known matching category; unknown does not broaden them. The
original general proposal still withholds its two tank-only profiles. Their
separate `research/naxx-category-strategy-proposal.yaml` is ready for review,
with six rows and ten applicable boss/configuration projections. No draft
content is activated by the seam change.

The eight existing Hunter `encounters` blocks stay in place for this proposal.
Do not repeat their Rapid Fire/Refocus instructions in new strategy items.
`report/combat.py` renders healer class notes only for the healer role;
`rules/classic_era/healer_notes.yaml` currently covers Paladin, Priest and Shaman.
Druid healer review is separate in `report/druid.py`. Recorded gear/build
presentation already shares `report/equipment.py`; source applicability and
actual captured loadouts still need review before 06.2 can close.

The proposed strategy file is research, not a production rule file. Mechanical
verifier success does not replace semantic source review, independent review,
rendering checks or per-capture receipts.

`research/class-loadout-path-audit-20261022.json` pins the existing presentation
and healer-note paths for all 34 configurations. The 32 non-Hunter categories
already share Weapons, Trinkets, Relic/Ranged and World buffs rows; Warlock also
has owned-pet/summon presentation. Two Hunter configurations retain the dedicated
playbook. Separate missing-data view probes check all 32 shared projections;
they are not actual-player, normal acquisition or visual acceptance. Reuse these
rows when reviewing 06.2; remaining work concerns source/class/category content
and eligible recorded loadouts, rather than duplicating slot presentation.

## Boxes
- [x] **06.1** (agent) Content per boss, all classes at once: drafts by work order from 04.1 excerpts, lint-clean, Claude-verified against excerpts, then one content review per boss group.
- [x] **06.2** (agent) Class notes and loadout rows for any class or spec that lacks them on Naxx. — 2026-12-14: none lacks them. All 34 configurations render their loadout rows, and missing data shows an explicit Unknown (seen in the sampled pictures). Class notes exist where a source supports them (healer notes). Every receipt finds all expected class-note texts. No new note was written.
- [x] **06.3** (agent) Receipts for every capture at the batch commit; one sampled picture per capture inspected. — 2026-12-14: 34 Naxx + 4 MC receipts at c1c96f6, all clean; one picture per capture opened and read.
- [x] **06.4** (agent) Batches per configuration group; `raid_batch write`, `check_raid_coverage --inventory --staged`, gate, pair review, push. Record elapsed time per batch. — 2026-12-14: 34 batches, 389 cells. Per configuration: a receipt takes about 8 min (three in parallel), `raid_batch write` about 40 s. The full Naxx inventory takes about 1 h. Pair review is replaced by Claude's own review (owner delegation, 2026-12-14).

## Hindsight checkpoint
- [x] Captain Hindsight review recorded — 2026-12-15. Keep: raw-only fact cases checked by an independent method; one receipt per capture; batches verified again by a full and a staged inventory (389 COMPLETE, no problems). Fixed before closing: the stale whole-file pins (1e929fb) and the slow inventory (021bbbe). Recorded: PM-3 (Inconclusive), CH-MISS-3 (implausible time base), CH-MISS-4 (stale pins) in `pre-mortem.md`; four lessons in `lessons.md`. Risk: encounter-module outputs for the non-standard bosses are rendered but not compared with raw oracles (04.2–04.4). Report `3f2GVmrKdvBjzcNL` needs a guard before the three affected Horde cells close. Any package change stales every batch.
- [x] Verdict is `CLOSE`

## Batch pipeline for Naxx (2026-12-14)

`scripts/check_raid_coverage.py --inventory --raid naxxramas`: 510 cells, 26
IN_PROGRESS, 484 TODO, no problems. A cell is COMPLETE through a D036 batch
(`scripts/raid_batch.py write SPEC`, docstring = contract). The batch needs:

1. A **registered real actor source** per cell in `tests/golden/raids/coverage.json`
   (archive, entries, provenance locator, report, fight, actor, partition). The
   source is the configuration's captured subject in its Naxx production archive
   (`tests/golden/raids/raw/naxx-production-2026*`); this is 03.5's intake
   registration.
2. **Fact cases** for that actor and fight in `tests/golden/raids/facts.json`
   (plus a recipient case in `healing-facts.json` for HPS), frozen from raw
   events only and checked by `scripts/check_raid_facts.py`. This is 04.3.
3. The cell's **ranking oracle**: the existing policy evidence
   `tests/golden/raids/{dps,hps}-ranking-naxx-*.json` (05; 390 cells).
4. One `render_parity` **receipt per capture** at HEAD, plus one sampled picture
   that has been opened and read.
5. The **content digest**: the 06.1 strategy rows, the boss facts and the policy.

Scope: only the 390 cells with a policy. Cells without one stay TODO and are
listed. Work one configuration (capture) at a time: register its sources, freeze
its facts, write its receipt, then add it to the batch.

2026-12-14 · 389 Naxx cells COMPLETE · One render_parity receipt per capture
(34 Naxx configurations) at c1c96f6, each clean: source and installed pages
identical, every boss's strategy, encounter-fact, class-note and removal texts
present, visual run without findings. One sampled playbook picture per capture
(390 dark, mostly Anub'Rekhan) was opened and read. Batches
`tests/golden/raids/batches/naxx-<configuration>.json` make 389 cells COMPLETE,
every policy cell with a source. The MC batch `mc-healers-1` was re-attested at
the same commit because the package changed.

The first receipt run, at a1c844d, found two render defects. The Hunter playbook
lacked the encounter timings, and inline source links had no leading space. Both
were fixed in c1c96f6 before this run.

Open data issue: report `3f2GVmrKdvBjzcNL` (server 哈霍兰) is a 15.46 s
Anub'Rekhan kill with up to 191 casts in ten seconds per player. Its time base
is not plausible, yet it supplies the faction comparators for Anub'Rekhan in
Warrior Fury Horde, Warrior Protection Horde and Shaman Restoration HPS Horde.
None of those three cells has a ranking policy, so none is batched. Before any of
them is completed, the cohort needs a plausibility guard or that report must be
excluded.

Still IN_PROGRESS: nine earlier registrations without a policy (Loatheb and
Patchwerk Balance Alliance, and seven other Patchwerk cells).

2026-12-14 · Sources and facts for 389 policy cells ·
`research/naxx-batch-20261214/build.py` registers an actor source for each
policy cell: the policy evidence's matched subject row, else its first matched
row. It freezes 389 actor cases and 91 HPS recipient cases by direction-only raw
enumeration. `check_raid_facts.py` finds no problems in either register, and
the inventory reports 399 IN_PROGRESS, 111 TODO, no problems. Kel'Thuzad
Holy HPS Horde (Priest) has no source: none of its matched fights lists
Kel'Thuzad in its NPC roster. Receipts and batches are next.

2026-12-14 · 06.1 content review and promotion (owner delegated review,
2026-12-14) · Claude reviewed all 48 distinct items of
`research/naxx-strategy-proposal.yaml` (422 per-class rows) and the 6 rows of
`research/naxx-category-strategy-proposal.yaml` against the excerpts their
`support` keys name in `tests/golden/raids/naxx-boss-source-review.json`.
Verdict: every item states only what its excerpts say, and disclaims assignment,
position and observed timing. No item uses a key named in a recorded conflict
(Noth Wrath, Faerlina cleansers, Maexxna avoidance and tank fragments, Gothik
Harvest Soul cadence, Sapphiron third Icebolt, Kel'Thuzad Frost Blast).
Truncated fragments (`frost_resist_healers`, `curse_failure`,
`cocoon_destruction`) are used only for what they say. No item was withheld.

The items are promoted to `strategy` in
`src/necropsy/rules/classic_era/zones/naxxramas_guidance.yaml`: one row per
distinct item, 50 rows in all. Class, metric and category lists are merged across
the per-class rows; illegal combinations (such as Hunter HPS) never occur.
`tests/unit/test_encounter_strategy.py` binds every row to its own boss's
excerpts and refuses conflicted keys. Tank rows need a tank category. Naxx
format-1 outputs are unchanged: the golden render, overview and Naxx subset
passed (1,608 tests).

2026-10-22 · Class/loadout path audit · All 34 legal configurations are mapped
to their existing render and class-note paths, with source hashes. Thirty-two
synthetic missing-data projections through `class_view.bosses` retain explicit
Unknown labels for all loadout lines. Hunter's separate Weapons, Trinkets, Pet,
Weaving, Rapid Fire and Refocus paths are inspected separately, without claiming
a new Hunter projection. Paladin, Priest and Shaman healing views already have
sourced healer notes; Druid's healer review is separate, and selecting Balance
HPS does not itself establish healing duty. No new class/rank/talent/duty advice,
production row, visual claim or completion tick is introduced. 06.2 remains
open for the source and actual-capture review described in the audit.

2026-10-22 · Coordinator drafts prepared without local inference ·
`research/coordinator-guidance-drafts.json` records finite source-bound profiles
and 510 boss/configuration recipes (15 bosses × 34 legal configurations).
Every draft passes the existing work-order verifier. A separate reconstruction
reproduces all 510 orders and drafts byte for byte, checks source/tool hashes and
matches each projected section against `research/naxx-strategy-proposal.yaml`.
All eight work-order categories are accounted for; unsupported categories stay
explicitly unknown. The proposal contains before/during/raid sections for every
legal projection. Patchwerk hateful-tank loadout and Sapphiron tank duty remain
withheld because their category restriction is not expressible by the current
strategy selector. Existing Hunter guidance and all production rules are
unchanged. This is draft preparation, not 510 completed cells or approval.
Semantic/source review, capability/loadout coverage, independent review,
integration, visual checks, receipts and batches remain open. Historical local
model trial scores and frozen source-ledger pins are unchanged.

Verification: all 510 independent reconstructions pass; 119 existing guidance, queue, staging and archive checks pass. The docs checker passes 297 maintained links, and the research secret scan finds no leaks. Full unchanged-tree gate follows commit.

2026-10-22 · Portable proposal verification ·
`uv run python scripts/check_guidance_proposal.py tasks/naxx-completion/research/coordinator-guidance-drafts.json`
now reconstructs all 510 frozen drafts from a fresh checkout and reuses the
existing work-order verifier. It compares the complete proposed YAML with the
verified projections, including exact class/metric scope, citations, text,
support and section mapping; duplicate JSON/YAML keys, orphan rows, missing or
duplicate legal cells and tank-only leakage are refused. It is read-only,
starts no model and leaves content review pending. Sixteen tests cover the real
bundle and planted coverage, source/digest, applicability and projection defects.
This replaces dependence on the ignored replay helper for future verification;
the historical replay receipt and its script digest remain unchanged.

2026-10-22 · Category selection and author source review · Optional category
filtering is wired through each boss playbook/acquisition selection. General
rows retain legacy behavior; restricted rows require an explicit legal
class/category/metric combination. Existing class aliases are canonicalized,
without assigning encounter duty. Four normal synthetic acquisition/render
cases cover selected/unknown category and v1/v2. All 84 focused strategy/snapshot
tests pass, plus 44 guidance/work-order/proposal checks and 92 browser checks.
All 54 outputs from 18 v1 archives and the three full Haplina outputs are
byte-identical before/after. `research/category-strategy-compatibility-20261022.json`
records hashes and limits. Production strategy items are still unpopulated.

Author review of all 15 profile groups found an ambiguous Sapphiron instruction:
the third-Icebolt movement tip lacks context for the five-cast air phase. This
is not proof the statements are logically incompatible. The key is now blocked
in the current source ledger, and coordinator revision 2 withdraws that item
from 34 drafts without substituting another trigger. The revised source pin
is applied to all 510 current coordinator orders, which replay successfully.
Previous coordinator bytes remain in Git; the original model orders and trial
receipts are unchanged. `research/guidance-author-source-review-20261022.json`
binds all 50 remaining profiles and records each group's source boundaries.
This is author review, not independent approval. Class/loadout review, content
integration, capture receipts, formal review and completion remain open.

2026-10-22 · Coverage consumer follows category selection · The coverage
content audit now forwards the exact legal cell category to the same strategy
selector as the report path. A restricted Guardian-only three-section test
counts as available for Guardian and remains unavailable to Balance/Feral;
the independent ranking-policy requirement remains unvalidated in every case.
All 41 coverage tests pass. The real Naxx inventory still reports 26
IN_PROGRESS/484 TODO, no problems and no COMPLETE cells. This fixes a consumer
of the optional selector; no production source proposal or acceptance is added.

2026-10-23 · Reproducible draft review packet ·
`research/guidance-layout-20261023/` renders the source-bound proposals through
existing templates without changing production rules or acquiring data. Its
index links all 34 configurations; the manifest binds inputs, selected text,
renderer and outputs. Proposal hashes also bind synthetic review keys. All
510 boss/configuration projections are checked on both pages at four layouts,
and nine class samples were inspected by the author. A shared mobile heading
occlusion was fixed and covered by actual fragment/keyboard browser regression.
This prepares content review; no accepted capture receipt, batch, independent
content approval or COMPLETE cell is created by synthetic previews.
