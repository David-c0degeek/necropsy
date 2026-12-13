# AQ40 and BWL archive custody, 2026-12-13 (D034)

Custody only: no strict read, register, policy or cell status follows from this
note. AQ40 and BWL stay parked (D037 of the raid-completion plan) until an
intake unit takes them in.

`custody.json` lists the 59 archives the Tower campaign had finished by
2026-12-13 20:22 UTC (AQ40 34, BWL 25; MC none): the campaign entry, its state,
the SHA-256 the runner state recorded, the Tower source path and the repository
path. Each copy on the PC matched the runner's SHA-256 before it was stored.

The archives are in the NAS evidence store, pinned by
`tests/golden/raids/evidence-store.json`; their `.entries` sidecars are
committed next to the ignored `.zip` paths under `tests/golden/raids/store/`.
Restore them with:

    uv run python scripts/evidence_store.py fetch
    uv run python scripts/evidence_store.py verify --remote

Checked on 2026-12-13: two archives were deleted locally and fetched back
byte-identical, and `verify --remote` found 0 problems for all 59 objects.
