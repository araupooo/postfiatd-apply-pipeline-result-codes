# Claim-to-Evidence Index

Pinned commit `0085a1ff885d6a446369cf73a4430f75af22be55`. Runnable checks:
`cd scripts && sh run_all.sh --verify-digests` (extractor log +
444-case harness log in `scripts/outputs/`, digest-pinned by
`SHA256SUMS`).

| claim | evidence |
|---|---|
| A1 | apply.cpp `apply`/`applyTransaction` anchor; extractor stage markers |
| A2 | inventory stage order `invokePreflight`; harness `order-*` cases |
| A3 | Transactor.cpp:45/164 anchors in inventory |
| A4 | Transactor.cpp:247 anchor; scenario `bad-sig-preflight2` |
| A5 | inventory stage order `invoke_preclaim`; harness trace cases |
| A6 | scenarios `seq-*`, `ticket-*`, `no-account` |
| A7 | scenarios `wrong-prior`, `past-last-ledger`, `already-in-ledger` |
| A8 | scenarios `sign-*`; Transactor.cpp:708/833/894 anchors |
| A9 | scenarios `fee-*`, `balance-*`, `batch-*` |
| A10 | scenario `no-delegate-perm` |
| A11 | scenarios `preclaim-tec-hard/retry`; applySteps.h:48 anchor |
| A12 | inventory stage order `Transactor::apply`; full-trace case |
| A13 | scenarios `doapply-tec-*`, `oversize`, `at-cap` |
| A14 | scenarios `invariant-tec/tef`; 24 checkers in inventory |
| A15 | metadata/disposition asserted in every scenario; scenarios `dry-run`, `closed-ledger-metadata` |
| A16 | 376 `code-*` cases + 18 `boundary-*` cases |
| A17 | 376 `code-*` cases; `summary-fee-claim` (85) |
| A18 | `summary-retry` (98); scenario `queued-is-ter`; TxQ.cpp:1350 |
| A19 | applySteps.cpp wrappers (source); anchors in inventory |
| A20 | extractor `no_description=['tecHOOK_REJECTED']` in log |
