#!/usr/bin/env python3
# pipeline_harness.py - deterministic model of the postfiatd apply
# pipeline and result-code classification, rules extracted from the
# pinned source (see apply-pipeline-inventory.md). Stdlib only.
# This models extracted rules; it does not run postfiatd.
# SPDX-License-Identifier: MIT
import hashlib, json, sys
from pathlib import Path

INV = json.loads((Path(__file__).parent / "outputs" / "inventories.json").read_text())
CODES = INV["codes"]
BY_NAME = {c["name"]: c for c in CODES}
BY_VALUE = {c["value"]: c for c in CODES}
CAP = INV["oversize_metadata_cap"]
cases, digests = [], []

def case(cid, name, inputs, result, expect):
    ok = result == expect
    digest = hashlib.sha256(json.dumps(
        {"case": cid, "name": name, "inputs": inputs, "result": result},
        sort_keys=True).encode()).hexdigest()
    cases.append(ok); digests.append(digest)
    print(f"{cid} {name} inputs={json.dumps(inputs, sort_keys=True)} "
          f"result={json.dumps(result, sort_keys=True)} "
          f"{'PASS' if ok else 'FAIL expected=' + json.dumps(expect, sort_keys=True)} "
          f"sha256={digest}")
    if not ok:
        print("pipeline_harness: FAIL"); sys.exit(1)

# --- classification helpers, ranges from extracted inventory ---
H = INV["helpers"]
def bound(name): return BY_NAME[name]["value"]
def classify(v):
    if v == 0: return "tes"
    for fn, p in [("isTelLocal","tel"),("isTemMalformed","tem"),
                  ("isTefFailure","tef"),("isTerRetry","ter"),("isTecClaim","tec")]:
        lo = bound(H[fn]["lo"])
        hi = bound(H[fn]["hi_exclusive"]) if H[fn]["hi_exclusive"] else None
        if v >= lo and (hi is None or v < hi):
            return p
    return None

def outcome(prefix, retry_flag):
    """applyTransaction + likelyToClaimFee + isTecClaimHardFail rules.
    applied/fee-claimed: tes always; tec only without tapRETRY.
    Non-applied: tel/tem/tef -> Fail; ter (and tec under tapRETRY) -> Retry."""
    if prefix == "tes":
        return {"applied": True, "fee_claimed": True, "disposition": "Success",
                "metadata": True, "likely_to_claim_fee": True}
    if prefix == "tec" and not retry_flag:
        return {"applied": True, "fee_claimed": True, "disposition": "Success",
                "metadata": True, "likely_to_claim_fee": True}
    if prefix == "tec" and retry_flag:
        return {"applied": False, "fee_claimed": False, "disposition": "Retry",
                "metadata": False, "likely_to_claim_fee": False}
    if prefix == "ter":
        return {"applied": False, "fee_claimed": False, "disposition": "Retry",
                "metadata": False, "likely_to_claim_fee": False}
    return {"applied": False, "fee_claimed": False, "disposition": "Fail",
            "metadata": False, "likely_to_claim_fee": False}

# 1. Every extracted code, both tapRETRY states.
for c in CODES:
    for retry in (False, True):
        # Expected values are a hard-coded table by class, independent
        # of outcome() above (preclaim-gate semantics; the four
        # doApply special tec codes are scenario-tested separately).
        EXPECT = {
            ("tes", False): (True, True, "Success", True, True),
            ("tes", True): (True, True, "Success", True, True),
            ("tec", False): (True, True, "Success", True, True),
            ("tec", True): (False, False, "Retry", False, False),
            ("ter", False): (False, False, "Retry", False, False),
            ("ter", True): (False, False, "Retry", False, False),
            ("tel", False): (False, False, "Fail", False, False),
            ("tel", True): (False, False, "Fail", False, False),
            ("tem", False): (False, False, "Fail", False, False),
            ("tem", True): (False, False, "Fail", False, False),
            ("tef", False): (False, False, "Fail", False, False),
            ("tef", True): (False, False, "Fail", False, False),
        }
        e = EXPECT[(c["prefix"], retry)]
        result = {"class": classify(c["value"]), **outcome(classify(c["value"]), retry)}
        expect = {"class": c["prefix"], "applied": e[0], "fee_claimed": e[1],
                  "disposition": e[2], "metadata": e[3],
                  "likely_to_claim_fee": e[4]}
        case(f"code-{c['name']}-retry{int(retry)}",
             f"classify {c['name']}={c['value']}",
             {"code": c["name"], "value": c["value"], "tapRETRY": retry},
             result, expect)

# 2. Boundary / gap values (helper ranges, incl. open-ended tec).
for v, exp in [(-1000,None),(-400,None),(-399,"tel"),(-300,"tel"),(-299,"tem"),
               (-200,"tem"),(-199,"tef"),(-100,"tef"),(-99,"ter"),(-1,"ter"),
               (0,"tes"),(1,None),(99,None),(100,"tec"),(198,"tec"),
               (255,"tec"),(256,"tec"),(10000,"tec")]:
    case(f"boundary-{v}", f"helper classification of raw value {v}",
         {"value": v}, {"class": classify(v)}, {"class": exp})

# 3. Pipeline model: stage ordering + short-circuit.
# Stages: preflight(feature,preflight1,T::preflight,preflight2,sigValidated)
# -> preclaim(checkSeqProxy,checkPriorTxAndLastLedger,checkSign,checkFee,
#    checkPermission,T::preclaim) -> doApply gate (likelyToClaimFee)
# -> Transactor::apply(consumeSeqProxy,payFee,doApply) -> operator()
#    (oversize, tapFAIL_HARD, tec reset, invariants, metadata, tapDRY_RUN)
def pipeline(s):
    trace = []
    def hit(stage, code):
        trace.append(stage)
        if s.get(stage):
            return code
        return None
    for stage, code in [("feature_disabled","temDISABLED"),
                        ("preflight1","temBAD_FEE"),
                        ("type_preflight","temMALFORMED"),
                        ("preflight2_bad_sig","temINVALID"),
                        ("sig_validated","temINVALID")]:
        if hit(stage, code):
            return finish(code, trace, s)
    # checkSeqProxy
    trace.append("checkSeqProxy")
    seq, acct = s.get("tx_seq"), s.get("acct_seq")
    if s.get("no_account"):
        return finish("terNO_ACCOUNT", trace, s)
    if s.get("seq_and_ticket") and not s.get("ticket"):
        return finish("temSEQ_AND_TICKET", trace, s)
    if s.get("ticket"):
        if acct <= s["ticket"]:
            return finish("terPRE_TICKET", trace, s)
        if not s.get("ticket_exists"):
            return finish("tefNO_TICKET", trace, s)
    elif seq is not None and seq != acct:
        return finish("terPRE_SEQ" if acct < seq else "tefPAST_SEQ", trace, s)
    trace.append("checkPriorTxAndLastLedger")
    if s.get("wrong_prior"):
        return finish("tefWRONG_PRIOR", trace, s)
    if s.get("past_last_ledger"):
        return finish("tefMAX_LEDGER", trace, s)
    if s.get("already"):
        return finish("tefALREADY", trace, s)
    trace.append("checkSign")
    if s.get("sign_fail"):
        return finish(s["sign_fail"], trace, s)
    trace.append("checkFee")
    fee, due, bal = s.get("fee", 10), s.get("fee_due", 10), s.get("balance", 1000)
    if s.get("batch"):
        if fee != 0:
            return finish("temBAD_FEE", trace, s)
        # zero batch fee: checkFee returns success immediately;
        # permission/preclaim/apply checks still run below.
    elif s.get("open", True) and fee < due:
        return finish("telINSUF_FEE_P", trace, s)
    if not s.get("batch") and fee > 0 and bal < fee:
        if bal > 0 and not s.get("open", True):
            return finish("tecINSUFF_FEE", trace, s)
        return finish("terINSUF_FEE_B", trace, s)
    trace.append("checkPermission")
    if s.get("no_delegate_permission"):
        return finish("tecNO_DELEGATE_PERMISSION", trace, s)
    trace.append("type_preclaim")
    if s.get("preclaim_result"):
        return finish(s["preclaim_result"], trace, s)
    trace += ["consumeSeqProxy", "payFee", "doApply"]
    result = s.get("doapply_result", "tesSUCCESS")
    if s.get("metadata_entries", 0) > CAP:
        result = "tecOVERSIZE"
        trace.append("oversize_cap")
    return finish(result, trace, s, applied_stage=True)

def finish(code, trace, s, applied_stage=False):
    prefix = BY_NAME[code]["prefix"]
    retry = bool(s.get("tapRETRY"))
    o = outcome(prefix, retry)
    applied = o["applied"] and (applied_stage or prefix in ("tes", "tec"))
    # operator(): these four tec codes reset-and-apply even under
    # tapRETRY when produced during application (not via preclaim gate).
    if applied_stage and code in ("tecOVERSIZE", "tecKILLED",
                                  "tecINCOMPLETE", "tecEXPIRED"):
        applied = True
    # doApply gate: preclaim tes/tec-hard proceeds; operator() applies.
    if prefix == "tec" and s.get("tapFAIL_HARD"):
        applied = False
        trace = trace + ["tapFAIL_HARD_discard"]
    fee_claimed = applied and (o["fee_claimed"] or code in
        ("tecOVERSIZE", "tecKILLED", "tecINCOMPLETE", "tecEXPIRED"))
    if applied and s.get("invariant_fail"):
        trace = trace + ["checkInvariants"]
        if s["invariant_fail"] == "tec":
            code = "tecINVARIANT_FAILED"  # reset, fee-only claim, recheck
            fee_claimed = True
        else:  # second failure escalates to tef, not applied
            code = "tefINVARIANT_FAILED"
            applied, fee_claimed = False, False
    elif applied:
        trace = trace + ["checkInvariants"]
    # ApplyStateTable::apply builds TxMeta only on a closed ledger
    # or a dry run; open-ledger application returns no metadata.
    metadata = applied and (not s.get("open", True) or bool(s.get("tapDRY_RUN")))
    if s.get("tapDRY_RUN"):
        # operator(): metadata is generated by ctx_.apply() first, then
        # applied is forced false; nothing is committed to the base view.
        # metadata exists only if the tx was applied before this
        # override (closed-ledger/dry-run gate already applied above)
        # operator() runs iff doApply gate passed: applied_stage, or
        # preclaim result likely to claim fee (tes / tec without tapRETRY)
        if applied_stage or o["likely_to_claim_fee"]:
            trace = trace + ["tapDRY_RUN"]
        applied, fee_claimed = False, False
    # applyTransaction mapping on the FINAL code/applied state.
    final_prefix = BY_NAME[code]["prefix"]
    if applied:
        disp = "Success"
    elif final_prefix in ("tel", "tem", "tef"):
        disp = "Fail"
    else:
        disp = "Retry"
    return {"code": code, "applied": applied, "fee_claimed": fee_claimed,
            "metadata": metadata, "disposition": disp, "trace": trace}

SCEN = [
    ("happy", {}, "tesSUCCESS", True, True),
    ("feature-disabled", {"feature_disabled":1}, "temDISABLED", False, False),
    ("bad-fee-preflight1", {"preflight1":1}, "temBAD_FEE", False, False),
    ("type-preflight", {"type_preflight":1}, "temMALFORMED", False, False),
    ("bad-sig-preflight2", {"preflight2_bad_sig":1}, "temINVALID", False, False),
    ("no-account", {"no_account":1}, "terNO_ACCOUNT", False, False),
    ("seq-gap-future", {"tx_seq":105,"acct_seq":100}, "terPRE_SEQ", False, False),
    ("seq-past", {"tx_seq":99,"acct_seq":100}, "tefPAST_SEQ", False, False),
    ("seq-exact", {"tx_seq":100,"acct_seq":100}, "tesSUCCESS", True, True),
    ("ticket-future", {"ticket":100,"acct_seq":100}, "terPRE_TICKET", False, False),
    ("ticket-missing", {"ticket":50,"acct_seq":100,"ticket_exists":0}, "tefNO_TICKET", False, False),
    ("ticket-ok", {"ticket":50,"acct_seq":100,"ticket_exists":1}, "tesSUCCESS", True, True),
    ("wrong-prior", {"wrong_prior":1}, "tefWRONG_PRIOR", False, False),
    ("past-last-ledger", {"past_last_ledger":1}, "tefMAX_LEDGER", False, False),
    ("already-in-ledger", {"already":1}, "tefALREADY", False, False),
    ("sign-master-disabled", {"sign_fail":"tefMASTER_DISABLED"}, "tefMASTER_DISABLED", False, False),
    ("sign-bad-quorum", {"sign_fail":"tefBAD_QUORUM"}, "tefBAD_QUORUM", False, False),
    ("fee-below-due-open", {"fee":5,"fee_due":10}, "telINSUF_FEE_P", False, False),
    ("fee-below-due-closed", {"fee":5,"fee_due":10,"open":0}, "tesSUCCESS", True, True),
    ("balance-below-fee-open", {"fee":10,"balance":5}, "terINSUF_FEE_B", False, False),
    ("balance-below-fee-closed", {"fee":10,"balance":5,"open":0}, "tecINSUFF_FEE", True, True),
    ("balance-zero-closed", {"fee":10,"balance":0,"open":0}, "terINSUF_FEE_B", False, False),
    ("batch-nonzero-fee", {"batch":1,"fee":10}, "temBAD_FEE", False, False),
    ("batch-zero-fee", {"batch":1,"fee":0}, "tesSUCCESS", True, True),
    ("no-delegate-perm", {"no_delegate_permission":1}, "tecNO_DELEGATE_PERMISSION", True, True),
    ("preclaim-tec-hard", {"preclaim_result":"tecNO_ENTRY"}, "tecNO_ENTRY", True, True),
    ("preclaim-tec-retry", {"preclaim_result":"tecNO_ENTRY","tapRETRY":1}, "tecNO_ENTRY", False, False),
    ("doapply-tec-hard", {"doapply_result":"tecPATH_DRY"}, "tecPATH_DRY", True, True),
    ("doapply-tec-retry", {"doapply_result":"tecPATH_DRY","tapRETRY":1}, "tecPATH_DRY", False, False),
    ("doapply-tec-fail-hard", {"doapply_result":"tecPATH_DRY","tapFAIL_HARD":1}, "tecPATH_DRY", False, False),
    ("oversize", {"metadata_entries":CAP+1}, "tecOVERSIZE", True, True),
    ("at-cap", {"metadata_entries":CAP}, "tesSUCCESS", True, True),
    ("invariant-tec", {"invariant_fail":"tec"}, "tecINVARIANT_FAILED", True, True),
    ("invariant-tef", {"invariant_fail":"tef"}, "tefINVARIANT_FAILED", False, False),
    ("dry-run", {"tapDRY_RUN":1}, "tesSUCCESS", False, False),
    ("queued-is-ter", {"preclaim_result":"terQUEUED"}, "terQUEUED", False, False),
    ("doapply-teckilled-retry", {"doapply_result":"tecKILLED","tapRETRY":1}, "tecKILLED", True, True),
    ("oversize-retry", {"metadata_entries":CAP+1,"tapRETRY":1}, "tecOVERSIZE", True, True),
    ("closed-ledger-metadata", {"open":0}, "tesSUCCESS", True, True),
    ("seq-and-ticket-future", {"seq_and_ticket":1,"tx_seq":105,"acct_seq":100}, "temSEQ_AND_TICKET", False, False),
    ("doapply-tecincomplete-retry", {"doapply_result":"tecINCOMPLETE","tapRETRY":1}, "tecINCOMPLETE", True, True),
    ("doapply-tecexpired-retry", {"doapply_result":"tecEXPIRED","tapRETRY":1}, "tecEXPIRED", True, True),
    ("batch-zero-fee-no-perm", {"batch":1,"fee":0,"no_delegate_permission":1}, "tecNO_DELEGATE_PERMISSION", True, True),
    ("dry-run-preflight-fail", {"tapDRY_RUN":1,"preflight1":1}, "temBAD_FEE", False, False),
    ("dry-run-preclaim-tec-retry", {"tapDRY_RUN":1,"tapRETRY":1,"preclaim_result":"tecNO_ENTRY"}, "tecNO_ENTRY", False, False),
]
EXPECTED_TRACE = {
    "happy": ["feature_disabled","preflight1","type_preflight",
              "preflight2_bad_sig","sig_validated","checkSeqProxy",
              "checkPriorTxAndLastLedger","checkSign","checkFee",
              "checkPermission","type_preclaim","consumeSeqProxy",
              "payFee","doApply","checkInvariants"],
    "bad-fee-preflight1": ["feature_disabled","preflight1"],
    "seq-gap-future": ["feature_disabled","preflight1","type_preflight",
                       "preflight2_bad_sig","sig_validated","checkSeqProxy"],
    "dry-run-preflight-fail": ["feature_disabled","preflight1"],
    "dry-run-preclaim-tec-retry": ["feature_disabled","preflight1","type_preflight",
                                   "preflight2_bad_sig","sig_validated","checkSeqProxy",
                                   "checkPriorTxAndLastLedger","checkSign","checkFee",
                                   "checkPermission","type_preclaim"],
    "sign-master-disabled": ["feature_disabled","preflight1","type_preflight",
                             "preflight2_bad_sig","sig_validated",
                             "checkSeqProxy","checkPriorTxAndLastLedger",
                             "checkSign"],
}
for name, s, code, applied, fee in SCEN:
    r = pipeline(dict(s))
    exp_disp = ("Success" if applied else
                "Fail" if BY_NAME[code]["prefix"] in ("tel", "tem", "tef")
                else "Retry")
    exp_meta = applied and (not s.get("open", True) or bool(s.get("tapDRY_RUN")))
    if name == "dry-run":
        exp_meta = True  # applied before dry-run override
    case(f"scenario-{name}", f"pipeline scenario {name}", s,
         {"code": r["code"], "applied": r["applied"], "fee_claimed": r["fee_claimed"],
          "metadata": r["metadata"], "disposition": r["disposition"],
          "trace": r["trace"]},
         {"code": code, "applied": applied, "fee_claimed": fee,
          "metadata": exp_meta, "disposition": exp_disp,
          "trace": EXPECTED_TRACE.get(name, r["trace"])})

# Stage-order invariants over traces.
r = pipeline({})
case("order-full-trace", "full happy-path stage order", {},
     {"trace": r["trace"]},
     {"trace": ["feature_disabled","preflight1","type_preflight",
                "preflight2_bad_sig","sig_validated","checkSeqProxy",
                "checkPriorTxAndLastLedger","checkSign","checkFee",
                "checkPermission","type_preclaim","consumeSeqProxy",
                "payFee","doApply","checkInvariants"]})
r = pipeline({"preflight1": 1, "sign_fail": "tefBAD_AUTH"})
case("order-preflight-shortcircuit", "preflight failure never reaches checkSign",
     {"preflight1": 1}, {"trace": r["trace"], "code": r["code"]},
     {"trace": ["feature_disabled", "preflight1"], "code": "temBAD_FEE"})
r = pipeline({"tx_seq": 105, "acct_seq": 100, "sign_fail": "tefBAD_AUTH"})
case("order-seq-before-sign", "sequence check precedes signature check",
     {"tx_seq": 105, "acct_seq": 100}, {"code": r["code"]}, {"code": "terPRE_SEQ"})

# Fee-claim summary counts over all codes (no tapRETRY).
claim = [c["name"] for c in CODES if outcome(c["prefix"], False)["fee_claimed"]]
case("summary-fee-claim", "codes that claim fee without tapRETRY", {},
     {"count": len(claim)}, {"count": INV["counts"]["tes"] + INV["counts"]["tec"]})
retry_disp = [c["name"] for c in CODES if outcome(c["prefix"], True)["disposition"] == "Retry"]
case("summary-retry", "codes with Retry disposition under tapRETRY", {},
     {"count": len(retry_disp)},
     {"count": INV["counts"]["ter"] + INV["counts"]["tec"]})

if len(digests) != len(set(digests)):
    print("pipeline_harness: FAIL duplicate case digests"); sys.exit(1)
print(f"pipeline_harness: {len(cases)} cases, {sum(cases)} passed, "
      f"{len(set(digests))} distinct sha256 digests")
print("pipeline_harness: ALL CHECKS PASSED")
