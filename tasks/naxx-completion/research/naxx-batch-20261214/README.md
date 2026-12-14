# Naxx actor sources and independent facts, 2026-12-14

`build.py` registers an actor source for every Naxx cell with a ranking
policy, and freezes that source's independent fact cases. It is 03.5's
registration and 04.3's facts for the batch pipeline in subject 06.

- **Source:** the policy evidence's subject row when it is an arithmetic match,
  else the first matched row. For HPS, the row's fight must also list every
  boss NPC of the encounter.
- **Provenance:** `tests/golden/raids/naxx-production-provenance.json` (33
  production archives, from the two intake receipts). The measurement archive
  keeps `naxx-v2-provenance.json`.
- **Facts:** actor cases `naxx-*` in `facts.json` (389) and recipient cases
  `healing-naxx-*` in `healing-facts.json` (91). They are enumerated one
  direction at a time; `scripts/check_raid_facts.py` recomputes them from the
  union of both directions.

Older coverage records pin `facts.json` and `healing-facts.json` as whole
files. The script re-pins them to the rewritten registers; every case they name
stays byte-identical.

## Result

- `check_raid_facts.py`: no problems on either register.
- `check_raid_coverage.py --inventory --raid naxxramas`: 510 cells, 399
  IN_PROGRESS, 111 TODO, no problems. Every new source passes the strict
  actor-source check.
- One HPS cell has no source: Kel'Thuzad Holy HPS Horde (Priest). None of its
  matched rows is from a fight whose NPC roster lists Kel'Thuzad (15990), so it
  stays without a source. In two other Kel'Thuzad HPS cells, a later matched
  row was used for the same reason.

## Limits

A registered source and frozen facts make a cell IN_PROGRESS only. COMPLETE
still needs the capture's render receipt, an opened visual sample and the batch
(`scripts/raid_batch.py write`).
