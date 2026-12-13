# Ignite attribution holdout, 2026-12-13

The Ignite model in `../ignite-attribution-20261113/` was fitted on the same 85
Naxx Mage rows it was scored on. This note scores it, unchanged, on Fire Mage
captures from other raids, which it never saw.

## Data

The four AQ40 and BWL Fire Mage DPS archives the Tower campaign finished
(`archives.json`: entry, file, size, SHA-256 and Tower path). Each SHA-256
equals the one the runner state recorded for its entry. They stay on Tower and
in the ignored `workspace/ignite-holdout-20261213/raw/`; they are not in LFS
because AQ40 and BWL intake is a separate unit. MC Fire Mage was still pending.

`rows.json` is `collect.py` run on those archives (102 Mage rows, all Fire):

    uv run python tasks/naxx-completion/research/ignite-attribution-20261113/collect.py \
        tasks/naxx-completion/research/ignite-holdout-20261213/rows.json <the four archives>
    uv run python tasks/naxx-completion/research/ignite-attribution-20261113/simulate.py \
        --rows tasks/naxx-completion/research/ignite-holdout-20261213/rows.json \
        --raw 'workspace/ignite-holdout-20261213/raw/*.zip' pi-inst

## Result

| Model | Fitted, Naxx (85) | Holdout, AQ40 + BWL (102) |
|---|---|---|
| Logged Ignite source (freezer before D033) | 10 | 49 |
| `pi-inst` | 78 | **94** |

The holdout reproduces the fitted rate (92% on each). The freezer with D033
admits the same 94 holdout rows and refuses the same 8.

Not explained (8): C'Thun 5 rows (Jahma, Waite, Mallay, Eraizer, Béùq), where the
model credits 1.2k to 4.3k more than published; Silithid Royalty 3 rows, two
(Zulangf, Dontlookatme) whose non-Ignite damage alone is above published, so not
an Ignite question, and Whiterice, off by 1.0.

One variant was also tried: deciding eligibility from logged Ignite ownership
instead of `playerDetails` spec. It scored 33/85 and 73/102 and was dropped.
