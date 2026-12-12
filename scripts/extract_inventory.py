#!/usr/bin/env python3
# extract_inventory.py - extract apply-pipeline / result-code inventory
# from pinned postfiatd source (stdlib only, deterministic).
# SPDX-License-Identifier: MIT
import argparse, hashlib, json, re, sys
from pathlib import Path

PIN = "0085a1ff885d6a446369cf73a4430f75af22be55"
FILES = {
    "TER.h": "include/xrpl/protocol/TER.h",
    "TER.cpp": "src/libxrpl/protocol/TER.cpp",
    "Transactor.cpp": "src/xrpld/app/tx/detail/Transactor.cpp",
    "Transactor.h": "src/xrpld/app/tx/detail/Transactor.h",
    "apply.cpp": "src/xrpld/app/tx/detail/apply.cpp",
    "applySteps.h": "src/xrpld/app/tx/applySteps.h",
    "applySteps.cpp": "src/xrpld/app/tx/detail/applySteps.cpp",
    "ApplyView.h": "include/xrpl/ledger/ApplyView.h",
    "ApplyContext.cpp": "src/xrpld/app/tx/detail/ApplyContext.cpp",
    "InvariantCheck.h": "src/xrpld/app/tx/detail/InvariantCheck.h",
    "TxMeta.h": "include/xrpl/protocol/TxMeta.h",
    "TxMeta.cpp": "src/libxrpl/protocol/TxMeta.cpp",
    "Protocol.h": "include/xrpl/protocol/Protocol.h",
    "TxQ.cpp": "src/xrpld/app/misc/detail/TxQ.cpp",
    "ApplyStateTable.cpp": "src/libxrpl/ledger/ApplyStateTable.cpp",
}
ENUMS = [("TELcodes", "tel", "local"), ("TEMcodes", "tem", "malformed"),
         ("TEFcodes", "tef", "failure"), ("TERcodes", "ter", "retry"),
         ("TEScodes", "tes", "success"), ("TECcodes", "tec", "claim-fee")]
ANCHORS = [
    ("preflight0", "Transactor.cpp", r"^preflight0\("),
    ("preflight1", "Transactor.cpp", r"^Transactor::preflight1\("),
    ("preflight2", "Transactor.cpp", r"^Transactor::preflight2\("),
    ("invokePreflight", "Transactor.h", r"^Transactor::invokePreflight\(PreflightContext"),
    ("checkFee", "Transactor.cpp", r"^Transactor::checkFee\("),
    ("payFee", "Transactor.cpp", r"^Transactor::payFee\("),
    ("checkSeqProxy", "Transactor.cpp", r"^Transactor::checkSeqProxy\("),
    ("checkPriorTxAndLastLedger", "Transactor.cpp", r"^Transactor::checkPriorTxAndLastLedger\("),
    ("consumeSeqProxy", "Transactor.cpp", r"^Transactor::consumeSeqProxy\("),
    ("Transactor::apply", "Transactor.cpp", r"^Transactor::apply\(\)"),
    ("checkSign", "Transactor.cpp", r"^Transactor::checkSign\($"),
    ("checkSingleSign", "Transactor.cpp", r"^Transactor::checkSingleSign\("),
    ("checkMultiSign", "Transactor.cpp", r"^Transactor::checkMultiSign\("),
    ("Transactor::reset", "Transactor.cpp", r"^Transactor::reset\("),
    ("Transactor::operator()", "Transactor.cpp", r"^Transactor::operator\(\)\(\)"),
    ("invoke_preflight", "applySteps.cpp", r"^invoke_preflight\("),
    ("invoke_preclaim", "applySteps.cpp", r"^invoke_preclaim\("),
    ("preclaim", "applySteps.cpp", r"^preclaim\($"),
    ("doApply", "applySteps.cpp", r"^doApply\("),
    ("isTecClaimHardFail", "applySteps.h", r"^isTecClaimHardFail\("),
    ("applyTransaction", "apply.cpp", r"^applyTransaction\("),
    ("checkValidity", "apply.cpp", r"^checkValidity\("),
    ("ApplyContext::checkInvariants", "ApplyContext.cpp", r"^ApplyContext::checkInvariants\("),
    ("ApplyContext::apply", "ApplyContext.cpp", r"^ApplyContext::apply\("),
    ("TxMeta::addRaw", "TxMeta.cpp", r"^TxMeta::addRaw\("),
    ("transResults", "TER.cpp", r"^transResults\(\)"),
    ("isTecClaim", "TER.h", r"^isTecClaim\("),
    ("ApplyStateTable::size", "ApplyStateTable.cpp", r"^ApplyStateTable::size\(\)"),
    ("ApplyStateTable::apply (metadata)", "ApplyStateTable.cpp", r"^ApplyStateTable::apply\($"),
]

def fail(m):
    print(f"extract_inventory: FAIL: {m}"); sys.exit(1)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    src, out = Path(a.source), Path(a.out)
    text = {}
    for k, rel in FILES.items():
        p = src / rel
        if not p.is_file():
            fail(f"missing pinned input {rel}")
        text[k] = p.read_text()
    print(f"extract_inventory: pinned commit {PIN}")
    for k in sorted(FILES):
        d = hashlib.sha256(text[k].encode()).hexdigest()
        print(f"input {FILES[k]} sha256={d}")

    # --- result codes ---
    ter_h = text["TER.h"]
    descriptions = {}
    for name, desc in re.findall(r'MAKE_ERROR\((\w+),\s*"((?:[^"\\]|\\.)*)"\)', text["TER.cpp"]):
        if name == "code":  # macro definition line
            continue
        if name in descriptions:
            fail(f"duplicate MAKE_ERROR {name}")
        descriptions[name] = desc
    codes = []
    for enum, prefix, cls in ENUMS:
        m = re.search(r"enum " + enum + r"[^}]*\{(.*?)\};", ter_h, re.S)
        if not m:
            fail(f"enum {enum} not found")
        body = re.sub(r"//.*", "", m.group(1))
        val = None
        for item in body.split(","):
            item = item.strip()
            if not item:
                continue
            mm = re.fullmatch(r"(\w+)(?:\s*\[\[maybe_unused\]\])?(?:\s*=\s*(-?\d+))?", item)
            if not mm:
                fail(f"unparsed enum item {item!r} in {enum}")
            name = mm.group(1)
            if not name.startswith(prefix):
                fail(f"{name} does not start with {prefix}")
            val = int(mm.group(2)) if mm.group(2) is not None else val + 1
            codes.append({"name": name, "value": val, "enum": enum,
                          "prefix": prefix, "class": cls,
                          "description": descriptions.get(name)})
    if len(codes) != len({c["name"] for c in codes}):
        fail("duplicate code names")
    if len(codes) != len({c["value"] for c in codes}):
        fail("duplicate code values")
    unknown_desc = sorted(set(descriptions) - {c["name"] for c in codes})
    if unknown_desc:
        fail(f"MAKE_ERROR for unknown codes {unknown_desc}")
    no_desc = [c["name"] for c in codes if c["description"] is None]

    # --- class helpers (ranges parsed, not assumed) ---
    helpers = {}
    for fn in ["isTelLocal", "isTemMalformed", "isTefFailure", "isTerRetry", "isTecClaim"]:
        m = re.search(fn + r"\(TER x\) noexcept\s*\{\s*return \(?\(?x\)? >= (\w+)(?: && x < (\w+))?\)?;",
                      ter_h)
        if not m:
            fail(f"helper {fn} not parsed")
        helpers[fn] = {"lo": m.group(1), "hi_exclusive": m.group(2)}
    if not re.search(r"isTesSuccess\(TER x\) noexcept\s*\{[^}]*return !\(x\);", ter_h):
        fail("isTesSuccess body not as expected")
    helpers["isTesSuccess"] = {"lo": "tesSUCCESS", "hi_exclusive": None, "exact_zero": True}
    by_name = {c["name"]: c["value"] for c in codes}
    def classify(v):
        if v == 0: return "tes"
        for fn, p in [("isTelLocal","tel"),("isTemMalformed","tem"),("isTefFailure","tef"),
                      ("isTerRetry","ter"),("isTecClaim","tec")]:
            lo = by_name[helpers[fn]["lo"]]
            hi = by_name[helpers[fn]["hi_exclusive"]] if helpers[fn]["hi_exclusive"] else None
            if v >= lo and (hi is None or v < hi):
                return p
        return None
    for c in codes:
        if classify(c["value"]) != c["prefix"]:
            fail(f"helper classification mismatch for {c['name']}")

    # --- ApplyFlags ---
    flags = []
    m = re.search(r"enum ApplyFlags[^{]*\{(.*?)\};", text["ApplyView.h"], re.S)
    body = re.sub(r"//.*", "", m.group(1))
    for item in body.split(","):
        item = item.strip()
        if item:
            mm = re.fullmatch(r"(\w+)\s*=\s*(0x[0-9a-fA-F]+|\d+)", item)
            if not mm:
                fail(f"unparsed ApplyFlag {item!r}")
            flags.append({"name": mm.group(1), "value": int(mm.group(2), 0)})

    # --- invariant checkers ---
    m = re.search(r"using InvariantChecks = std::tuple<(.*?)>;", text["InvariantCheck.h"], re.S)
    invariants = [x.strip() for x in m.group(1).split(",") if x.strip()]

    # --- anchors (line of function name; grep-verified pattern) ---
    anchors = []
    for label, fk, pat in ANCHORS:
        lines = text[fk].splitlines()
        hits = [i + 1 for i, ln in enumerate(lines) if re.search(pat, ln)]
        if len(hits) != 1:
            fail(f"anchor {label}: {len(hits)} hits in {fk}")
        anchors.append({"label": label, "file": FILES[fk], "line": hits[0]})

    # --- stage-order markers must appear in source order ---
    def order_check(label, fk, markers, start_marker=None):
        base = text[fk].find(start_marker) if start_marker else 0
        if base < 0:
            fail(f"{label}: start marker missing in {fk}")
        pos = []
        for mk in markers:
            i = text[fk].find(mk, base)
            if i < 0:
                fail(f"{label}: marker {mk!r} missing in {fk}")
            pos.append(i)
        if pos != sorted(pos):
            fail(f"{label}: markers out of order in {fk}")
        return markers
    stages = {
        "invokePreflight": order_check("invokePreflight", "Transactor.h",
            ["temDISABLED", "checkExtraFeatures", "preflight1(ctx", "T::preflight(ctx)",
             "preflight2(ctx)", "preflightSigValidated(ctx)"],
            start_marker="Transactor::invokePreflight(PreflightContext"),
        "invoke_preclaim": order_check("invoke_preclaim", "applySteps.cpp",
            ["checkSeqProxy", "checkPriorTxAndLastLedger", "checkSign(ctx)",
             "checkFee(", "checkPermission", "T::preclaim(ctx)"]),
        "operator()": order_check("operator", "Transactor.cpp",
            ["preclaimResult", "result = apply()", "tecOVERSIZE", "tapFAIL_HARD",
             "isTecClaimHardFail", "checkInvariants(result, fee)", "ctx_.apply(result)",
             "tapDRY_RUN"], start_marker="Transactor::operator()()"),
        "applyTransaction": order_check("applyTransaction", "apply.cpp",
            ["tapRETRY", "result.applied", "isTefFailure(result.ter)",
             "ApplyTransactionResult::Retry"], start_marker="applyTransaction("),
        "Transactor::apply": order_check("apply", "Transactor.cpp",
            ["consumeSeqProxy(sle)", "payFee()", "return doApply()"],
            start_marker="Transactor::apply()"),
    }
    cap = re.search(r"oversizeMetaDataCap = (\d+)", text["Protocol.h"])
    if not cap:
        fail("oversizeMetaDataCap not found")
    if "return {terQUEUED, false};" not in text["TxQ.cpp"]:
        fail("terQUEUED return not found in TxQ.cpp")
    if "likelyToClaimFee(ter == tesSUCCESS || isTecClaimHardFail(ter, flags))" not in text["applySteps.h"]:
        fail("likelyToClaimFee rule not found")
    if "if (!to.open() || isDryRun)" not in text["ApplyStateTable.cpp"]:
        fail("metadata closed-ledger/dry-run gate not found")
    if "sfTransactionResult" not in text["TxMeta.cpp"] or "sfAffectedNodes" not in text["TxMeta.cpp"]:
        fail("TxMeta fields not found")

    counts = {p: sum(1 for c in codes if c["prefix"] == p) for _, p, _ in ENUMS}
    inv = {"pin": PIN, "counts": counts, "total_codes": len(codes),
           "codes": codes, "helpers": helpers, "apply_flags": flags,
           "invariant_checks": invariants, "anchors": anchors, "stages": stages,
           "oversize_metadata_cap": int(cap.group(1)),
           "codes_without_description": no_desc,
           "description_count": len(descriptions)}
    out.mkdir(parents=True, exist_ok=True)
    (out / "scripts" / "outputs").mkdir(parents=True, exist_ok=True)
    js = json.dumps(inv, indent=2, sort_keys=True) + "\n"
    (out / "scripts" / "outputs" / "inventories.json").write_text(js)

    md = [f"# Apply-Pipeline and Result-Code Inventory\n",
          f"Generated by `scripts/extract_inventory.py` from postfiatd "
          f"commit `{PIN}`. Do not edit by hand; regeneration must diff empty.\n",
          "## Totals\n",
          "| class | prefix | count | value range |",
          "|---|---|---|---|"]
    for enum, p, cls in ENUMS:
        vals = [c["value"] for c in codes if c["prefix"] == p]
        md.append(f"| {cls} | {p} | {len(vals)} | {min(vals)}..{max(vals)} |")
    md += [f"\nTotal codes: {len(codes)}. Descriptions in `TER.cpp` "
           f"(`MAKE_ERROR`): {len(descriptions)}. Codes without a "
           f"description: {', '.join(no_desc) if no_desc else 'none'} "
           f"(`transResultInfo` returns false for these; token/human "
           f"fall back to `-`).\n",
           "## Class helpers (parsed from `TER.h`)\n",
           "| helper | lower bound | upper bound (exclusive) |",
           "|---|---|---|"]
    for fn in ["isTelLocal","isTemMalformed","isTefFailure","isTerRetry","isTesSuccess","isTecClaim"]:
        h = helpers[fn]
        md.append(f"| `{fn}` | `{h['lo']}` ({by_name[h['lo']]}) | "
                   f"{'`'+h['hi_exclusive']+'` ('+str(by_name[h['hi_exclusive']])+')' if h['hi_exclusive'] else 'none (open-ended)'} |")
    md += ["\nNote: `isTecClaim` is `x >= tecCLAIM` with no upper bound, "
           "and values 1..99 belong to no class. `isTesSuccess` is exact "
           "zero (`!(x)`).\n",
           "## ApplyFlags\n", "| flag | value |", "|---|---|"]
    md += [f"| `{f['name']}` | {f['value']} (0x{f['value']:x}) |" for f in flags]
    md += [f"\n`oversizeMetaDataCap` = {cap.group(1)} metadata entries "
           f"(`include/xrpl/protocol/Protocol.h`).\n",
           f"## Invariant checkers ({len(invariants)})\n",
           ", ".join(f"`{x}`" for x in invariants) + "\n",
           "## Stage order (markers verified in source order)\n"]
    for k, v in stages.items():
        md.append(f"- `{k}`: " + " -> ".join(f"`{x}`" for x in v))
    md += ["\n## Function anchors\n", "| function | file | line |", "|---|---|---|"]
    md += [f"| `{a_['label']}` | `{a_['file']}` | {a_['line']} |" for a_ in anchors]
    md += ["\n## Every result code\n",
           "| code | value | class | description (`TER.cpp`) |",
           "|---|---|---|---|"]
    for c in codes:
        desc = (c["description"] or "(none)").replace("|", "\\|")
        md.append(f"| `{c['name']}` | {c['value']} | {c['class']} | {desc} |")
    (out / "apply-pipeline-inventory.md").write_text("\n".join(md) + "\n")

    print(f"counts {counts} total={len(codes)} descriptions={len(descriptions)} "
          f"no_description={no_desc}")
    print(f"apply_flags={len(flags)} invariants={len(invariants)} anchors={len(anchors)}")
    print("inventories.json sha256=" + hashlib.sha256(js.encode()).hexdigest())
    print("extract_inventory: ALL CHECKS PASSED")

if __name__ == "__main__":
    main()
