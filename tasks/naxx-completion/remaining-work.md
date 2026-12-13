# Remaining Naxx work — 2026-10-23

Ignite, 2026-12-13 (D033): the Ignite split held on a holdout of 102 AQ40/BWL
Fire Mage rows (94 match) and is in the freezer. 298 DPS policies; 390 Naxx
policies in all (298 DPS, 92 HPS) of 510 cells. DPS contradictions left: 7
(Gothik 4 Fire rows, Four Horsemen 1, Thaddius 1, Smallduke at Kel'Thuzad).
Open cells by the policy matrices: DPS 92 of 390 (85 below 3 admitted
players, 7 with a contradiction); HPS 28 of 120 (18 below the minimum, 10 with
"wrong encounter or not a kill" refusals). The register flags 155 cells for
follow-up because it is exclusion-neutral (D025); 12 of those are
admission-missing at exclusion bosses but already have D027 policies.
Closing the below-minimum cells needs the targeted follow-up (D023, deferred
by D024).

Friendly-target and absorbed damage, 2026-11-13 (D031, D032): 276 DPS
policies; 368 Naxx policies in all (276 DPS, 92 HPS) of 510 cells. DPS
contradictions left: 73 Fire Mage rows (Ignite), 2 Frost Mage rows at Faerlina
(Ignite), and 2 single rows (Smallduke at Kel'Thuzad, Behindya at Heigan).
Ignite research (`research/ignite-attribution-20261113/`): a per-target equal
split among contributing Fire-spec mages matches 78 of 85 Mage Ignite rows.
It is not in the freezer yet.

HPS, 2026-11-13 (D029, D030): the register admits the 8 HPS configurations
(120 cells; 322 rows admitted, no contradiction) and 92 cell-scoped HPS
policies exist. Open HPS cells: 18 below the minimum, 10 with "wrong encounter
or not a kill" refusals (ranked fights the report marks as wipes; Balance HPS,
one realm; none would reach 3 players). Totals: 360 Naxx policies (268 DPS,
92 HPS) of 510 cells.

Exclusion bosses and totems, 2026-11-12 (D027, D028): 268 Naxx DPS policies
of 390 DPS cells. Still open: 84 DPS cells below the minimum (mostly ownerless
guardians, D026; follow-up D023 deferred) and 38 with contradictions (27 Mage
Fire: WCL appears to redistribute Ignite among contributing mages, a separate
research unit).

Policies, 2026-11-12: 150 cell-scoped Naxx DPS policies now exist
(`research/dps-policies-20261112/`). Open DPS cells: 130 at the five
exclusion bosses (no policy evidence tests the lists), 84 below the minimum of
3 admitted players (D023 follow-up deferred; ownerless guardians, D026, are the
main cause), 26 with contradictions (Mage Fire). Shaman pet listings
(totems) block both Shaman DPS configurations.

Intake, 2026-11-11: every Naxx configuration is now captured (34, all
partial). The 27 new archives pass strict read and are in Git LFS under
`tests/golden/raids/raw/naxx-production-20261111/`
(`research/production-intake-20261111/`). The follow-up register covers 390
DPS cells: 208 meet the minimum, 182 need follow-up. Next blockers: the
missing pet-discovery listing (145 refusals across all classes), Fire Mage
published-vs-raw arithmetic, and Shaman pet listings. Then policies per
configuration. No actor registration, policy or cell status follows yet.

Intake, 2026-10-31: six new configurations (Balance DPS Horde, Balance HPS
Alliance/Horde, Feral DPS Alliance/Horde, Guardian DPS Alliance) pass strict
read and are in Git LFS under `tests/golden/raids/raw/naxx-production-20261031/`
(`research/production-intake-20261031/`). These include the first depth-3
archives. The regenerated follow-up register covers 75 DPS cells: 54 meet the
minimum, 21 need follow-up. HPS stays outside admission. No actor registration,
policy or cell status follows; 03.5 stays open with 27 configurations uncaptured.

Earlier intake checkpoint, 2026-10-26: the first usable production partial archive
has the same acquired event members and strict scopes as the already-registered
measurement archive. All917 members are checked;193 changed wrappers contain
actor ordering, ranking/leaderboard refreshes and corresponding marker hashes.
The comparison receipt is in research/production-intake-20261026/. Raw production
bytes remain on Tower and in the ignored workspace, with exact hash/size pins;
no redundant LFS object, source replacement or cell completion follows. Missing
ownership/faction and the other configurations remain open. Claude has returned
as required reviewer and owns the single operational quota probe; Codex retains
tree ownership until an explicit handoff. Claude verified an on-NAS retention
copy outside every container mount (maintenance commit74cbbb4, mailboxclaude:25).
At09:44UTC the owner-delegated recovery cleared the queue-scoped attention after
preserving state, and a Horde Balance capture child started. Production owns WCL
again; no competing PC calls. Historical scheduled-retry/attention statements
below do not describe this resumed operation.

Comparison depth, 2026-10-26 (D019): new captures take 3 top-ranked comparisons
per boss instead of 5, and archives at either depth remain readable. The
deterministic register `followup-comparisons.json` lists the cells whose admitted
comparisons fall below 3, kept apart from cells whose admission is still missing.
**Owner decision A is not fully operational yet**: the targeted capture that
consumes this register and rechecks admission is still to be built. There is no
all-boss recapture or wider-rank fallback.

Hardware, 2026-10-27 (D020, D021): the PC's faulty memory still bars local evidence. Work verified on Tower may be committed and released. The receipt re-verification since cc637a7 is done (`research/receipt-reconciliation-20261027/`). No corruption is demonstrated in what reproduced. Four records stay flagged as unverified historical observations.

Release 0.7.1, 2026-10-27: published and live on Tower since 12:36 UTC (`research/release-0.7.1-20261027.md`). New captures take three comparisons per boss. The first depth-3 archives were strictly read and taken in on 2026-10-31. The one-off rollout scripts must not be reused unchanged; reviewed hardened versions are needed before the next worker rollout.

Targeted follow-up, 2026-10-27: designed (D023) and deferred by the owner (D024) behind admission for the five bosses with production ranking exclusions. Decision A stays not fully operational.

Exclusion bosses, 2026-10-27 (D025): exclusion-neutral admission clears the five admission-missing cells in the follow-up register. Two of 15 cells (Loatheb, Patchwerk) remain short because of ownerless guardians.

The plan remains at 26 IN_PROGRESS, 484 TODO and zero COMPLETE cells.
The earlier single-attempt limit bounded a capture job; it did not require
stopping source, content or verification work. Those streams continue.

| Work | Current evidence | What remains and dependency |
|---|---|---|
| Local inference | Off and removed from active Naxx work under D016; tested work kinds failed acceptance | No further model experiments scheduled and no completion dependency. Codex continues the work. A future explicitly requested use must verify a saved balanced tune and actual launch arguments. |
| Measured v2 capture and smoke | Real55.8MB partial v2 archive produced; all 917 member digests,89 encounter and89 critical scopes verify; selected short/complex smoke passes. Final journal916 successful requests (842 acquisition/74 finalization), all data digests checked | Cold/bulk quota forecast remains unproven across resets/failures/cache. Four ownership-limited boss cohorts still need evidence; primary KelThuzad faction remains unknown, while separately observed comparison actors are reusable. No archive-shape wait remains. |
| Candidate queue | New archive mined and15 actor sources upgraded; actual reuse recognizes11 bosses and retains four ownership-limited bosses. All34 configurations have checked candidates:325 resolutions/112 metric checks after Tower released API ownership | Complete queue emitted/pinned, all75 pins verify and independently reviewed by owner-authorized separate Codex reviewer. Unknown faction, pet ownership and metric evidence remain refusals. |
| Tower production and intake | Reviewed0.6.1 Naxx production restarted20:39UTC with separate state and preservedMCdata. Only2activecontainers; watchdog15minutes, all 34quota-deferred until21:41:39UTC | Monitor automatic quota resume; bounded active-child alert retry is tested, independently reviewed and deployed; collect/verify/register finished configurations. Preserve all old/new mounted evidence. |
| Work-order acceptance | Fact-freeze tools/70 tests and historical actor scans retained; real strict v2 scopes now available | Recheck/freeze facts against newly registered actors and complete All scopes. Historical local trials remain rejected; no new inference dependency. |
| Sources and mechanics |42-source capability catalog, author source review and15 upgraded v2 actor references; new NPC packet verifies8947 occurrences/1766 casts across15 contexts; actor packet retains96 debuff transitions, one capability cast and one dispel | Semantic/source review of retained actor, recipient and NPC observations; resolve remaining source conflicts and applicability before policies. Earlier26-actor scans are historical evidence for their pinned sources, not automatically facts for replacement actors. |
| Ranking | 49 new-v2 arithmetic matches across 13 bosses, 40 ownership refusals; all 49 strict replays and independent raw checks pass. Historical 39 v1 matches remain separate | Exact per-cell DPS/HPS policies and goldens, ownership refusals and real v2/HPS evidence. Matches alone do not validate raid-wide exclusions or complete cells. |
| Guidance and loadouts | 510 revised source-bound drafts replayed; author source review of 50 profiles; category selector and separate tank proposal verified; reproducible 34-configuration synthetic layout packet passes 272 checks and nine-class author inspection | Independent source/content review, class/loadout coverage and integration without duplicating existing Hunter advice. Category safety is implemented in report selection and coverage auditing; two tank-only profiles are a separate unpromoted proposal. Ambiguous Sapphiron movement advice was withdrawn from the current revision. Synthetic previews prepare review without approving content. |
| Receipts and batches | First partial archive has strict smoke, full scope inventory, source/installed parity and inspected actual screenshots; fifteen v2 actor references validated | Remaining capture-specific receipts, frozen facts, content/policy approval and configuration batches. No batch or COMPLETE cell follows from source intake alone. |
| Product acceptance | Published assets preserved; mobile/Faerlina fixes passed52 golden replays,2703 tests and native CI. First real v2 archive replays identically from source/private wheel; actual Druid desktop/mobile/print-CSS samples inspected | All-class final content/visual/live/package checks and owner acceptance. Single-configuration smoke/intake does not close final product acceptance. |

Current collected runtime evidence is in
`workspace/codex-naxx/measurement-20261022/recovered-061-collected/` and
`recovered-061-cleanup-receipt.json`. The controller finished and was retired
at15:32:24UTC after strict verification/private archival. No capture worker
remains; production now owns the API during automatic scheduled capture. Candidate research has finished; do not run competing PC WCL calls. Older waiting/reset/cancel commands are historical; do not restart an
old controller or remove preserved mounted state.

Historical reconstruction before archive finalization reused 693 requests without
HTTP or token access: 74 complete acquisition entries across 15 encounter IDs,
requiring 59 independent report finalizations. That earlier preparation was superseded by the finished partial archive
and 916-request journal verification recorded above. New source/raw follow-ups retain the Maexxna ambiguity, one observed
Gothik cast pair 19.445 seconds apart, separate Kel'Thuzad cast/damage IDs and
Noth's unresolved descriptions without enabling a rule. Research remains reviewable
in the committed receipts; no source conflict is settled by majority vote.

Independent review and owner acceptance remain open where required; unavailable
Claude usage is not an approval and does not prevent ordinary Codex work.

2026-10-23 offline checkpoint: positive NPC observations and exhaustive new-v2
DPS drafts are retained as reproducible research, with strict ownership refusals.
The full 34-run/94-candidate queue and tested review image remain unchanged.
The prior checkpoint 605a46c passed 2710 fast tests plus125 related tests; its
GitHub CI and all four Desktop package jobs passed. A fresh isolated Git LFS
download verified the 55.8MB archive's exact size and digest. That historical review wait was resolved by the owner-authorized independent
Codex PASS and20:39UTC production restart, recorded below.

Actor follow-up: all 15 newly registered sources have now been scanned for exact
catalog-ID casts, personal debuff transitions and explicit dispels. Eight positive
fact files independently match raw multiplicity/witnesses and pass strict replay;
seven empty selections remain observations without absence claims. This exhausts
that bounded positive scan; semantic review and per-cell policies remain open.

Production follow-up: independent queue/image and corrected handover review
passed; Tower restarted20:39UTC under existing approval. All34 entries now wait
for the observed quota boundary plus margin at21:41:39UTC/23:41Amsterdam.
Heartbeat/status/watchdog are live,0 completed/usable runs, no Local AI. One start
notification failure was delivered on retry. Bounded active-child retry fix has
independent source review and focused regression proof; full gate/separate image
rollout is next during the no-child wait. Existing public release assets stayfixed.

Final operational checkpoint: worker image 372d7ecc runs the reviewed retry fix;
all 34 deferred entry records and www container are unchanged. Full source gate
passes 2714 fast plus 74 runner tests, independent context/rollout review and
real-image no-network child checks pass. Watchdog every 15 minutes, only two
active containers, all prior data/images preserved. Next retry at 21:41:39 UTC
(23:41 Amsterdam) is automatic; no input or local AI is needed for that retry.
Capture-specific intake and per-cell HPS/DPS policies, content and receipts still
require real evidence. Earlier references to rollout being next are historical;
the completed deployment and preserved failed guards are in the latest receipts.

2026-10-24 01:07Amsterdam follow-up supersedes the earlier scheduled retry:
three automatic rounds/102 attempts all quota-reset, all34 deferred until
01:45:44Amsterdam. There are zero completed/usable runs. All33 unique partial
archives are empty (no fights or streams) and remain ineligible;26 successful
leading-run journal records verify and differing finalization stop reports show
saved progress. No attention, pendingalerts or active child. Continue automatic
capture, then verify usable output before actor/policy intake. This is quota
waiting with retained work, not an archive accepted because it exists.
