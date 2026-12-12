# Postfiatd Apply Pipeline and Result-Code Assessment

Pinned source: postfiatd commit `0085a1ff885d6a446369cf73a4430f75af22be55`. All line numbers are from a
local checkout of that commit, cross-checked by the extractor
(`scripts/extract_inventory.py`), which regenerates
`apply-pipeline-inventory.md` and `scripts/outputs/inventories.json`
from the pinned git objects; regeneration must diff empty.

## Measured totals

188 result codes: 17 `tel` (-399..-383), 50 `tem` (-299..-250),
22 `tef` (-199..-178), 14 `ter` (-99..-86), 1 `tes` (0),
84 `tec` (100..198, with gaps, e.g. 106..120 unused). 187 codes have
a `MAKE_ERROR` description in `src/libxrpl/protocol/TER.cpp`;
`tecHOOK_REJECTED` (153) does not. 6 `ApplyFlags`, 24 invariant
checkers, 29 function anchors. Harness: 444 deterministic cases,
0 failures, every case printing a full SHA-256 over case-id +
case-name + inputs + result, all 444 digests distinct (asserted).

## Claims

- **A1 Pipeline shape.** `apply()` in `src/xrpld/app/tx/detail/apply.cpp`
  is `doApply(preclaim(preflight(...)))`; `applyTransaction`
  (apply.cpp:248) wraps it, OR-ing `tapRETRY` in when `retryAssured`.
- **A2 Preflight order.** `Transactor::invokePreflight`
  (Transactor.h:412): amendment/feature gate (`temDISABLED`) ->
  `checkExtraFeatures` -> `preflight1` -> per-type `T::preflight` ->
  `preflight2` (signature validity via `checkValidity`) ->
  `preflightSigValidated`. Preflight returns `NotTEC`: a `tec` result
  is unrepresentable there, by design, so no fee can be claimed
  before signature checking (TER.h, `NotTEC` comment).
- **A3 preflight1 checks.** TicketSequence without
  `featureTicketBatch` (`temMALFORMED`), delegate gating
  (`temDISABLED`/`temBAD_SIGNER`), `preflight0` (NetworkID rules
  `telWRONG_NETWORK`/`telREQUIRES_NETWORK_ID`/
  `telNETWORK_ID_MAKES_TX_NON_CANONICAL`, zero txid `temINVALID`,
  flag mask `temINVALID_FLAG`), zero/excluded source account
  (`temBAD_SRC_ACCOUNT`), excluded destination
  (`temINVALID_ACCOUNT_ID`), non-native/negative/illegal fee
  (`temBAD_FEE`), bad signing-key type (`temBAD_SIGNATURE`),
  ticket+AccountTxnID (`temINVALID`), inner-batch flag without
  `featureBatch` (`temINVALID_FLAG`) (Transactor.cpp:164, preflight0
  at :45).
- **A4 preflight2.** Simulation (`tapDRY_RUN`) key rules, batch-inner
  signature skip, then `checkValidity` (HashRouter-cached signature
  + local checks); bad signature -> `temINVALID`
  (Transactor.cpp:247).
- **A5 Preclaim order.** `invoke_preclaim` (applySteps.cpp:172):
  `checkSeqProxy` -> `checkPriorTxAndLastLedger` -> `checkSign`
  (all `NotTEC`, pre-signature section) -> `checkFee` ->
  `checkPermission` -> per-type `T::preclaim`. The source comment
  states the reason: allowing `tec` before the signature check risks
  charging a fee against an account without its valid signature.
  Zero-account (pseudo) transactions skip the whole block.
- **A6 Sequence/ticket.** `checkSeqProxy` (Transactor.cpp:480):
  missing account `terNO_ACCOUNT`; future sequence `terPRE_SEQ`
  (retry); past sequence `tefPAST_SEQ` (fail); seq+ticket
  `temSEQ_AND_TICKET`; future ticket `terPRE_TICKET`; missing/used
  ticket `tefNO_TICKET`.
- **A7 Prior/last-ledger.** `checkPriorTxAndLastLedger`
  (Transactor.cpp:552): `tefWRONG_PRIOR`, `tefMAX_LEDGER`,
  `tefALREADY` (tx already in ledger).
- **A8 Signature authorization.** `checkSign` (Transactor.cpp:708)
  dispatches single/multi/batch; outcomes include `tefBAD_AUTH`,
  `tefMASTER_DISABLED`, `tefBAD_AUTH_MASTER`, `tefNOT_MULTI_SIGNING`,
  `tefBAD_SIGNATURE`, `tefBAD_QUORUM`, `terNO_ACCOUNT`. This is
  authorization against ledger state, distinct from preflight2's
  cryptographic validity check.
- **A9 Fee check.** `checkFee` (Transactor.cpp:380): non-native or
  illegal fee `temBAD_FEE`; batch inner fee must be zero; on an open
  ledger, fee below the load-scaled minimum `telINSUF_FEE_P`
  (local, not forwarded); missing payer `terNO_ACCOUNT`; balance
  below fee: `tecINSUFF_FEE` only on a closed ledger with non-zero
  balance (fee claimed, capped at balance by `reset`), otherwise
  `terINSUF_FEE_B` (retry). Delegate pays when `sfDelegate` present.
- **A10 Permission + type preclaim.** `checkPermission` can return
  `tecNO_DELEGATE_PERMISSION`. The first fee-claiming `tec` point in
  preclaim is `checkFee` itself (`tecINSUFF_FEE`, A9); both are
  after signature verification.
  Per-type `T::preclaim` defaults to `tesSUCCESS`.
- **A11 likelyToClaimFee gate.** `PreclaimResult.likelyToClaimFee =
  ter == tesSUCCESS || isTecClaimHardFail(ter, flags)` where
  `isTecClaimHardFail = isTecClaim && !(flags & tapRETRY)`
  (applySteps.h:48). `doApply` (applySteps.cpp:450) returns
  not-applied immediately when the gate is false; a ledger-sequence
  mismatch returns `tefEXCEPTION`.
- **A12 Apply.** `Transactor::apply` (Transactor.cpp:671):
  `consumeSeqProxy` (sequence +1 or ticket deletion) then `payFee`
  (deduct from source/delegate balance), update AccountTxnID, then
  per-type `doApply()`. Sequence consumption and fee deduction
  happen before the transaction body runs.
- **A13 operator() post-processing.** `Transactor::operator()`
  (Transactor.cpp:1213): oversize metadata
  (`ctx_.size() > oversizeMetaDataCap`, 5200 metadata entries —
  inserted/modified/deleted entry count, Protocol.h +
  ApplyStateTable.cpp `size()`)
  forces `tecOVERSIZE`; `tec` + `tapFAIL_HARD` discards everything,
  applied=false; `tecOVERSIZE`/`tecKILLED`/`tecINCOMPLETE`/
  `tecEXPIRED`/hard-fail `tec` reset the context and re-claim only
  fee + sequence (`reset`, Transactor.cpp:1151, fee capped at
  balance), with targeted cleanup of unfunded offers, trust lines,
  expired NFToken offers/credentials — these four codes
  (`tecOVERSIZE`, `tecKILLED`, `tecINCOMPLETE`, `tecEXPIRED`) are
  reset-and-applied even under `tapRETRY` when produced during
  application; other `tec` under `tapRETRY` is not applied (soft
  failure, retryable).
- **A14 Invariants.** Applied transactions run 24 invariant checkers
  (`InvariantChecks` tuple, InvariantCheck.h:930) via
  `ApplyContext::checkInvariants`; failure -> `tecINVARIANT_FAILED`,
  reset to fee-only claim, re-check; a second failure escalates to
  `tefINVARIANT_FAILED`, which is not applied and not included in a
  ledger (ApplyContext.cpp `failInvariantCheck`).
- **A15 Metadata.** Applied transactions generate metadata only on
  a closed ledger or a dry run: `ApplyStateTable::apply`
  (ApplyStateTable.cpp:113) builds `TxMeta` iff `!to.open() ||
  isDryRun`; open-ledger application returns no metadata.
  `TxMeta` carries `sfTransactionResult`
  (the numeric TER, stored as U8 — hence `tec` values must stay
  stable and <=255 in practice), `sfTransactionIndex`,
  `sfAffectedNodes` (created/modified/deleted nodes), optional
  `sfDeliveredAmount`/`sfParentBatchID` (TxMeta.cpp `addRaw`).
  Fee is destroyed (`destroyXRP`) only on a closed ledger.
  Under `tapDRY_RUN`, metadata is generated but `applied` is forced
  false afterwards and nothing commits to the base view.
- **A16 Result classes.** Helpers in TER.h: `isTelLocal`
  [-399,-299), `isTemMalformed` [-299,-199), `isTefFailure`
  [-199,-99), `isTerRetry` [-99,0), `isTesSuccess` exact 0,
  `isTecClaim` [100, infinity) — open-ended, no upper bound.
  Values 1..99 and below -399 belong to no class. The harness
  asserts helper classification for all 188 codes plus 18 boundary
  values including 255/256 (both `tec` by the helper).
- **A17 Fee-claim rule.** A fee is claimed exactly when the
  transaction is applied: `tesSUCCESS`, or a `tec` code without
  `tapRETRY` (and without `tapFAIL_HARD`) — plus the four A13
  special `tec` codes, which apply and claim even under `tapRETRY`
  when produced during application. `tel`/`tem`/`tef`/`ter` never
  claim a fee and are never applied. The per-code harness table
  (376 cases, hard-coded expected values) encodes the preclaim-gate
  semantics: 85 codes claim a fee without `tapRETRY` (1 tes + 84
  tec); 98 codes have Retry disposition under `tapRETRY` at the
  gate (14 ter + 84 tec), with the four special-code exceptions
  scenario-tested separately.
- **A18 Retry/queue disposition.** `applyTransaction`: applied ->
  Success; `tef`/`tem`/`tel` -> Fail; everything else (all `ter`,
  and `tec` soft failures under `tapRETRY`) -> Retry; exceptions ->
  Fail. `terQUEUED` is produced by TxQ (`TxQ.cpp:1350`,
  `return {terQUEUED, false}`) when a transaction is held for fee
  reasons; queue-refusal codes are `telCAN_NOT_QUEUE*` (local,
  Fail). Only `terQUEUED` among `ter` codes indicates forwarding
  (TER.h comment).
- **A19 Exceptions.** Preflight/preclaim/doApply wrappers convert
  `std::exception` to `tefEXCEPTION` (applySteps.cpp); unknown
  transaction type is `temUNKNOWN` in unreachable paths, and
  `operator()` asserts the result is never `temUNKNOWN`.
- **A20 Description gap.** `tecHOOK_REJECTED` (153,
  `[[maybe_unused]]`) has no `MAKE_ERROR` entry, so
  `transResultInfo` returns false and `transToken`/`transHuman`
  fall back to `-` for it — the only such code among 188.

## Implemented vs assumed

Implemented and measured: complete code inventory with values,
classes, descriptions; helper ranges parsed from source; stage
order markers verified in source order by the extractor; a
deterministic Python model of classification, fee-claim, retry
disposition, and stage short-circuiting (444 cases).

Assumed / not modelled: per-transaction-type `preflight`/`preclaim`/
`doApply` bodies (only the shared pipeline is modelled); actual
signature cryptography; fee load-scaling arithmetic
(`scaleFeeLoad`); TxQ fee-level queueing policy beyond the
`terQUEUED`/`telCAN_NOT_QUEUE*` result surface; invariant checker
internals (names and escalation rule only); metadata node-level
diffing. The harness models rules extracted from the pinned source;
it does not run postfiatd.

## Open questions

- `isTecClaim` has no upper bound while metadata stores the result
  as U8: a future `tec` code above 255 would classify as claim-fee
  but could not be stored faithfully. No such code exists at the pin
  (max 198).
- `tecHOOK_REJECTED` lacks a description (A20): token rendering
  falls back to `-`, which could confuse log-based monitoring.
- Whether `telINSUF_FEE_P` on open ledgers vs `tecINSUFF_FEE` on
  closed ledgers can produce divergent fee outcomes for the same
  transaction across nodes at ledger close is a consensus-timing
  question the static model cannot settle.
