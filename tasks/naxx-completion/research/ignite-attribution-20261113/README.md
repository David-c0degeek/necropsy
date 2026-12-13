# How published Naxx DPS credits Ignite, 2026-11-13

Research note. Adopted as D033 on 2026-12-13 after the holdout in
`../ignite-holdout-20261213/` (94 of 102 AQ40 and BWL rows).

## Question

Fire Mage rows contradict published DPS (73 register rows; 2 Frost Mage rows at
Faerlina too). The freezer credits each Ignite tick (ability 12654) to its
logged source, the mage who owns the debuff. Published DPS does not.

## Data

`collect.py` replays the comparison follow-up register for every Mage archive
with the arithmetic check forced to pass. For each row it keeps the freezer's
ranked total without Ignite (`nonign`), the logged Ignite (`ign`), the
published amount and the fight duration. The output is in `rows.json`: 165 Mage
rows, of which 85 have Ignite or are Fire. The implied Ignite credit of a row is
`published × duration / 1000 − nonign`.

`simulate.py` rebuilds each fight from its certified encounter `all_` pages
(the `critical_` pages in the same folder are a different stream and must not be
added) and tests credit models. A row matches when `nonign + credit` meets the
published amount within one unit of its last decimal place.

    uv run python tasks/naxx-completion/research/ignite-attribution-20261113/simulate.py pi-inst

## Result

| Model | Rows matched of 85 |
|---|---|
| Logged Ignite source (freezer today) | 10 |
| Each tick split equally among the fight's Fire-spec mages (report `playerDetails`) | 58 |
| … among Fire-spec mages with any fire-school crit in the fight | 68 |
| … among Fire-spec mages with a fire-school crit on the tick's target | 74 |
| … on the tick's target instance, owner not added | **78** |
| Same, owner always added | 76 |
| Same, exact fractions instead of floor | 17 |

The best model (`pi-inst`) splits each Ignite tick:

- Pool: Fire-spec mages in the fight (`friendlyPlayers`) with a fire-school
  (`masterData.abilities` type 4) critical hit, other than Ignite, on the tick's
  `(targetID, targetInstance)` at any time in the fight. An empty pool means
  the logged source.
- Each pool member gets `floor(amount / k)`. The remainder goes to the logged
  source if it is in the pool, otherwise to the lowest actor ID.
- A Frost-spec owner of an Ignite gets nothing unless it is in the pool. This
  explains the Faerlina Frost rows.

## Not explained (7)

- Gothik, 4 rows: the living and undead sides; pools are probably per side or per time.
- Four Horsemen, 1 row (Bigherm, +427).
- Thaddius, 1 row (Macherie, −2.7 against a bound of ±1.17): remainder or rounding.
- Faerlina, 1 Frost row (三月灬初七丶): the model gives 0, but published needs its own logged Ignite (1,686).

## Unexplained rows after D033 (2026-12-13)

The freezer residuals (published minus ranked damage) of the 6 Mage rows still
refused: Gothik 小兰 −1,181.9, 十月的微风 −678.9, 绵羊骑士 +519.1, 木浔与森 +5.1;
Four Horsemen Bigherm +427.1; Thaddius Macherie −2.7. At Gothik only the boss and
the living-side adds carry Ignite, and every tick has a `targetInstance`. These
`simulate.py` variants were tried on the fitted and holdout rows; each matched
fewer rows than `pi-inst` (78/85, 94/102) and none fixed a Gothik row:

| Variant | Fitted | Holdout |
|---|---|---|
| `pi-inst-cum`: only crits before the tick | 35 | 62 |
| `pi-inst-reset`: pool reset when the Ignite debuff drops | 19 | 58 |
| `pi-inst-alive`: dead mages leave the pool | 75 | 91 |
| `pi-inst-allmage`: any mage, not only Fire-spec | 63 | 88 |
| `pi-inst-remmax`: remainder to the highest ID | 78 | — |
| `pi-inst-droprem`: remainder dropped | 35 | — |

`--by-encounter` prints the matches per boss.

## Limits

- The model was fitted on the same 85 rows it is scored on. The 2026-12-13
  holdout (`../ignite-holdout-20261213/`) scores it on 102 unseen rows.
- `collect.py OUT ARCHIVE...` and `simulate.py --rows OUT --raw GLOB` run the
  same steps on other archives; without arguments they reproduce this note.
- The spec comes from report-level `playerDetails`; a mage who changed spec
  between fights would be misclassified.
- WCL documents none of this. It is an inferred reconstruction.
