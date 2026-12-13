# 05 - Ranking Oracles

## Goal
A validated ranking metric policy for every Naxx boss × configuration, each with
a raw-frozen oracle of published rows, for both HPS and DPS.

## Integration analysis
The legacy Naxx `ranking_exclusions_rule` is empirical: its comment explicitly
describes fitting target sets to the historical Haplina cohort, and its standing
test calls production `ranking_damage`. It is not an independent raw oracle or
a per-configuration policy. The new `scripts/freeze_dps_ranking.py` imports only
standard-library code and the independent raw page validator in `fact_freeze`;
no analyzer, DuckDB or metric-policy imports. Specs bind a captured leaderboard
row, selected actor/fight/class/spec/role, explicit exclusion IDs and archive
hash. Ownership listings, request identities/page hashes and closed pagination
must qualify actor scopes. SOURCE/TARGET use maximum multiplicity. Damage to
owner/owned actors and explicit excluded game IDs is retained separately from
ranked damage; no exclusion search occurs. Published decimal tokens retain
lexical precision and are compared with exact Fractions. Result is a draft
actor-arithmetic oracle, not a validated configuration policy or full eligibility.

Reuse `scripts/freeze_hps_ranking.py`, the `ranking_metric_policies` schema and
`tests/golden/test_hps_ranking_policy.py` for HPS. Those helpers require actual
encounter-All evidence and frozen actor contexts; the available v1 pilots do not
satisfy that contract. Do not weaken the HPS verifier to accept them. Future
policy registration still needs the exact cell, reviewed scope and raw evidence.

## Boxes
- [x] **05.1** (agent) DPS oracle generator: raw re-enumeration of published DPS rows (damage done, pets/owned units, exclusions, duration), proven on one boss against published amounts with wrong-policy mutations rejected.
- [ ] **05.2** (agent) HPS oracles and policies for every HPS configuration × boss; contexts without owned-unit listings stay OPEN.
- [ ] **05.3** (agent) DPS oracles and policies for every DPS configuration × boss.
- [ ] **05.4** (agent) Golden policy tests cover every Naxx policy; mismatches investigated, never fitted.

## Hindsight checkpoint
- [ ] Captain Hindsight review recorded
- [ ] Verdict is `CLOSE`

## Progress log
2026-10-26 · 05.3 first cell-scoped DPS policies · Eight Druid Balance DPS Alliance policies registered in `naxxramas.yaml`: Gothik, Grobbulus, Kel'Thuzad, Maexxna, Noth, Sapphiron, Thaddius and Four Horsemen. Each is backed by `tests/golden/raids/dps-ranking-naxx-<boss>-balance-druid.json`, and `research/c1-dps-policy-matrix/` classifies every attempt.

Dispositions per policy (k admitted / n in-scope, r ownership refusals, c = 0 contradictions): Gothik 4/6, Grobbulus 5/6, Kel'Thuzad 4/5, Maexxna 4/6, Noth 3/6, Sapphiron 4/6, Thaddius 4/6, Four Horsemen 6/6. Every row has an observed Alliance faction verdict, and every policy includes at least one non-subject actor.

The five bosses with production `ranking_exclusions` (Anub'Rekhan, Gluth, Heigan, Faerlina, Razuvious) stay OPEN: all 49 admitted rows put zero ranked damage on excluded IDs, so those exclusions are untested. Loatheb and Patchwerk have no admitted row.

`check_raid_coverage` now has metric-specific condition sets. The HPS set is unchanged; the DPS set adds `encounter-has-no-production-ranking-exclusions`, which `ranking_problem` enforces against the live zone rules. New unit cases cover an added exclusion reopening a policy, cross-metric condition sets and an unknown metric.

The new golden re-enumerates all 34 rows from raw pages with standard-library code: page hashes, a closed pagination chain, maximum multiplicity, owned units, faction ID and the published token with an exact Fraction residual. Wrong duration fails on every row. Self damage fails on 15 rows and excluding the largest non-boss target on 14; dropped owned damage is exercised only by the Maexxna witness (442).

The production engine still reports Druid ranking damage as unknown. This is a raw-to-published explanation per cell, following the MC HPS closure precedent, not engine reconciliation. No cell changes status. 05.3 stays open for the other 33 configurations and the OPEN bosses.

2026-10-22 · 05.3 offline inventory · Exhausted the 102 supported DPS/tank participant rows in 12 deduplicated, pinned Naxx archives (116 selected fights including healer contexts), using an explicit empty exclusion set throughout. There are 39 arithmetic matches across 13 bosses and 63 refusals: 31 missing owned-unit listings, 28 disagreeing ownership listings, three without a unique published row and one without a unique name/realm actor. No exclusions were fitted. A separate stdlib ZIP/Counter enumeration reproduced all 2677 admitted damage occurrences, totals and exact Fraction residuals. All 39 full oracles then replayed byte-for-byte from the committed recipes and declared serialization; all 39 also pass the existing strict `actor_problems` checker. `research/offline-dps-inventory.json` pins inputs, recipes, raw multiset/member hashes and actor-source candidates. These are reusable v1 actor scopes, not new registrations, validated cell policies or complete encounter context. Full generated rows remain in ignored workspace. Loatheb and Maexxna have no admitted row in this inventory. 05.3 stays open.

2026-10-22 · 05.1 · Added `scripts/freeze_dps_ranking.py` with 15 synthetic/interface tests, including repeated observations, owned damage, self damage, explicit exclusions, hash/identity aliases, missing/foreign ownership, missing/noninteger amounts, out-of-bounds/unterminated streams, wrong published identity/duration/amount, duplicate/nonfinite JSON, output relocation, stale/tampered replay and refusal to overwrite. `research/dps-ranking-pilot/` retains two raw Patchwerk oracles and their review: Balance Haplina 68395 external damage versus published 535.273 DPS; Feral Hamtaro 163371 raw minus 1034 self = 162337 ranked, including 1256 Battle Chicken damage, versus published 1500 DPS at its integer lexical precision. Separate stdlib enumeration matches every raw occurrence and the manually recorded totals; real wrong-duration, dropped-owned-damage and included-self-damage mutations fail where applicable. Both frozen files replay with zero differences. Ten other sampled rows remain refused for missing/inconsistent ownership, without defaulting to zero pets or adjusting exclusions. No policy, actor-source or cell registration. PM-8/PM-9 are mitigated by these guards; 05.2–05.4 stay open.

Verification: targeted 15 tests, Ruff lint/format and mypy pass. Both committed draft paths replay with zero differences. Full checkpoint gate runs after commit with eight workers (`NECROPSY_GATE_WORKERS=8`, `PYTEST_ADDOPTS=-n 8 --dist worksteal`); receipt `workspace/codex-naxx/dps-oracle-full-gate.log`. No production engine/rule/render change, so no additional visual claim. Public WCL site fetches returned HTTP 403; maintenance status remains unknown and no authenticated API query was sent.

2026-10-22 · Page-validator provenance after dispel-query addition · DPS
freezing records the complete `fact_freeze.py` source hash. Its new optional
query changes that hash even though the reused raw page parser is unchanged.
All 39 earlier matches were recomputed: every spec, raw row, member digest,
ownership, total and publication residual is identical; only
`page_validator_sha256` differs. Original pilots/inventory remain unchanged and
belong to their historical source version. Strict `check` is deliberately not
weakened to ignore provenance. Two fresh drafts in
`research/dps-ranking-validator-20261022/` carry the new hash and both pass
strict check with zero differences. `research/dps-validator-compatibility-20261022.json`
retains all old/new hashes and the sole allowed difference. This is provenance
maintenance, not a new ranking policy or registration.

2026-10-23 · Exhaustive real-v2 actor arithmetic · All 89 retained participants
were attempted with explicit empty exclusions. `research/real-v2-dps-20261023/`
retains 49 strict arithmetic matches across 13 bosses and all 40 refusals:
26 disagreeing ownership listings and 14 missing pet-discovery files. Loatheb
and Patchwerk have no admitted row in this new archive. All 49 recipes replay
with zero differences. A separate stdlib checker independently reproduces raw
rows, witness multisets, owned-unit bindings, totals and exact publication
residuals. Its pet-stream witness selection was corrected before acceptance;
no oracle or refusal was altered to fit. The initial 15-participant trial is
preserved separately. These new-v2 drafts are separate from the historical
39 v1 matches; neither set establishes a per-cell or raid-wide policy.
05.2–05.4 remain open and no coverage status changes.

2026-11-12 · cell-scoped DPS policies for every captured configuration ·
`research/dps-policies-20261112/` applies the C1 rule to all 26 DPS
configurations in the follow-up register: 142 new policies (150 in total).
Open: 130 cells at the five exclusion bosses, 84 below the minimum of 3
admitted players, 26 with contradictions (mostly Mage Fire). The golden test
re-proves every row from raw pages. No independent Codex review (owner
decision 2026-11-12). No engine emission or cell status follows.

2026-11-12 · D027 policies at the five exclusion bosses ·
`research/dps-exclusion-policies-20261112/` tests each production exclusion
list per boss through list witnesses (3 to 34 per boss) and adds 87 policies
(237 Naxx DPS policies in total). Open there: 32 cells below the minimum and 11
with contradictions (mostly Mage Fire). Golden re-proof of every row and
witness passes.

2026-11-12 · D028 fight-active catalog units · A catalog-owned unit that the
fight's friendlyPets omit but its encounter-All pages name is the owner's unit
there (Shaman totems). "Pet listings disagree" is gone from the register;
policies rebuilt: 268 Naxx DPS policies of 390 DPS cells. Open: 84 below the
minimum, 38 with contradictions (27 Mage Fire). Golden re-proof: 1,195 checks.

2026-11-12 · D029 HPS admission and policies · The freezer gains an HPS mode
(heal plus absorbed amounts by the actor and its owned units on friendly
recipients; no target exclusions). The register admits the 8 HPS
configurations (120 cells, 299 rows) and `research/dps-policies-20261112/`
adds 83 HPS policies at all bosses, exclusion bosses included. Golden re-proof
of every row: 1,528 checks.

2026-11-13 · D030 heals on mind-controlled NPCs · All 23 HPS contradictions
(22 at Razuvious, 1 at Faerlina) were heals on Death Knight Understudies or
Naxxramas Worshippers that the event marks `targetIsFriendly: true`. Counting
those, and not the 70 events marked `false`, matches all 398 probed Naxx HPS
kill rows. 92 HPS policies, no HPS contradiction left; golden re-proof 1,564
checks.

2026-11-13 · D031 friendly-target damage · WCL ranks damage to another raider
only while Chains of Kel'Thuzad mind-controls it; Thaddius charge damage to
raiders is not ranked. The freezer takes the Chains windows from the certified
encounter-All pages. 7 of 13 non-Fire DPS contradictions resolved; 274 DPS
policies; golden re-proof 1,588 checks.

2026-11-13 · Ignite attribution research · `research/ignite-attribution-20261113/`
reconstructs how published DPS credits Ignite. Each tick is split equally
(floor, remainder to the owner) among Fire-spec mages with a fire crit on the
tick's target instance. This matches 78 of 85 Mage rows with Ignite; the
logged-source rule the freezer uses matches 10. Fitted without a holdout, and
not adopted yet.

2026-11-13 · D032 absorbed damage · A damage event's `absorbed` amount counts
as damage done. One register row depended on it. 276 DPS policies; golden
re-proof 1,596 checks (C1 version-1 evidence checked without absorbed damage).

2026-12-13 · D033 Ignite split · The model held on 102 AQ40/BWL Fire Mage rows
it never saw (94 match; logged owner 49), `research/ignite-holdout-20261213/`.
The freezer and the golden re-proof both credit Ignite by the split; the golden
test checks that the logged-owner amount fails where it differs. 298 DPS
policies; golden re-proof 1,684 checks.
