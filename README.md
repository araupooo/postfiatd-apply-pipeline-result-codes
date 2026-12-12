# Postfiatd Apply-Pipeline and Result-Code Evidence Pack

Source-referenced assessment of the postfiatd transaction apply
pipeline (preflight / preclaim / doApply, signature, sequence and
fee checks, fee claiming, retry/queue disposition, metadata
generation, invariant checks) and the complete transaction result
code inventory (`tel`/`tem`/`tef`/`ter`/`tes`/`tec`), pinned to
postfiatd commit `0085a1ff885d6a446369cf73a4430f75af22be55`, with a script-extracted inventory and a
deterministic verification harness.

**Measured totals.** 188 result codes (17 tel, 50 tem, 22 tef,
14 ter, 1 tes, 84 tec), 187 with descriptions
(`tecHOOK_REJECTED` has none), 6 ApplyFlags, 24 invariant
checkers, 29 function anchors. Harness: 444 deterministic cases,
0 failures — every code classified and fee/retry-checked in both
`tapRETRY` states, 18 boundary values, 45 pipeline scenarios
(stage ordering, sequence gap/past, ticket, fee/balance edges,
oversize cap, invariant escalation, dry-run). Every case prints a
full SHA-256 over case-id + case-name + inputs + result; all 444
digests are distinct, asserted in the harness.

## Contents

- `apply-pipeline-report.md` — assessment, claims A1-A20,
  implemented vs assumed, open questions.
- `apply-pipeline-inventory.md` — generated inventory (every code,
  class helpers, ApplyFlags, invariant checkers, stage order,
  function anchors).
- `claim-evidence-index.md` — every claim mapped to a runnable
  check or pinned source permalink.
- `PERMALINKS.md` — pinned source permalinks and pack-file list.
- `fresh-clone-repro.md` — clean-checkout reproduction.
- `scripts/extract_inventory.py` — inventory extractor (stdlib only).
- `scripts/pipeline_harness.py` — pipeline/result-code model + cases.
- `scripts/run_all.sh` — suite driver with digest verification and
  tamper negative tests.
- `scripts/outputs/` — unedited logs, `inventories.json`, `SHA256SUMS`.
- `.github/workflows/ci.yml` — assess + pages jobs.

## Reproduce

```sh
cd scripts
sh run_all.sh --verify-digests
```

Expected: exit 0, final line `run_all: ALL HARNESSES PASSED`.
Committed deterministic outputs are verified against `SHA256SUMS`
before any regeneration; the pinned postfiatd commit is cloned
shallow by SHA (or taken from `$POSTFIATD_SOURCE`), the inventory
is regenerated from the pinned git objects and must diff empty
against the committed file, and tampered outputs are proven to
fail verification.

## Boundary

The harness models rules extracted from the pinned source; it does
not run postfiatd. Per-type transactor bodies, signature
cryptography, fee load-scaling, and TxQ queueing policy are out of
scope; see `apply-pipeline-report.md`.
