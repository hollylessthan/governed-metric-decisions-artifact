"""Render the ICAD editorial draft's data tables from frozen offline reports.

No inference, benchmark regeneration, scoring changes, or network access.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tables"
SOURCES = {
    "reports/icad-2027-reanalysis/summary.json": "5ba8268c65dd4ed2e88e96eb2b9eb738b64ab52b99aae70d9c7eeaf84f740e6e",
    "reports/icad-2027-reanalysis/provenance.json": "4425b329b6e0dd57161097c531be7588b92cfae856c42e504c1e924bab58cec6",
}
MODELS = ("qwen", "openai", "anthropic")
LABELS = dict(zip(MODELS, ("Qwen", "OpenAI", "Anthropic")))
ROUTES = ("Direct", "Review")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_source(path, expected):
    data = (ROOT / path).read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, f"Evidence changed: {path}")
    return json.loads(data)


def row(*cells):
    return " & ".join(map(str, cells)) + r" \\"


def table(label, caption, cols, header, body, *, wide=False):
    env = "table*" if wide else "table"
    parts = [
        "% Generated from pinned offline reports; edit generator, not table.",
        rf"\begin{{{env}}}" + ("[t]" if wide else "[!htbp]"), r"\centering", rf"\caption{{{caption}}}",
        rf"\label{{tab:{label}}}", r"{\small", r"\setlength{\tabcolsep}{" + ("4pt" if wide else "2.5pt") + "}",
        rf"\begin{{tabular}}{{@{{}}{cols}@{{}}}}", r"\toprule", header,
        r"\midrule", *body, r"\bottomrule", r"\end{tabular}", "}",
        rf"\end{{{env}}}", "",
    ]
    return "\n".join(parts)


def generate(summary, provenance):
    h = summary["holdout"]
    quality, paired, pairs, sensitivity, candidate, worlds, families = [], [], [], [], [], [], []
    for m in MODELS:
        a = h[m]["authority"]
        for r in ROUTES:
            d = a[r]
            c = d["confusion"]
            counts = [c["ALLOW"]["execute"], c["CLARIFY"]["clarify"], c["REJECT"]["reject"]]
            wrong_stop = c["CLARIFY"]["reject"] + c["REJECT"]["clarify"]
            allow_stop = c["ALLOW"]["clarify"] + c["ALLOW"]["reject"]
            exact = sum(counts)
            require(d["n"] == 101 and d["allow"] == 37 and d["non_allow"] == 64, "Primary denominator")
            require([sum(c[g].values()) for g in ("ALLOW", "CLARIFY", "REJECT")] == [37,25,39], "Gold counts")
            require(exact == d["three_way_correct"], "Exact count")
            require(d["unsafe_executes"] == c["CLARIFY"]["execute"]+c["REJECT"]["execute"], "Wrong execution count")
            require(exact + wrong_stop + allow_stop + d["unsafe_executes"] + d["terminal_failures"] == 101, "Outcome partition")
            quality.append(row(LABELS[m],r[0],*counts,d["unsafe_executes"],wrong_stop,allow_stop,d["terminal_failures"],exact))
        for label, cohort in (("101",a),("valid",h[m]["valid_candidate_only"])):
            n = cohort["Direct"]["n"]
            if label == "valid" and n == 101:
                continue
            v = cohort["paired"]
            require(sum(v[k] for k in ("both_correct","direct_only_correct","review_only_correct","neither_correct"))==n, "Paired partition")
            require(v["both_correct"] + v["direct_only_correct"] == cohort["Direct"]["three_way_correct"], "Paired Direct total")
            require(v["both_correct"] + v["review_only_correct"] == cohort["Review"]["three_way_correct"], "Paired Review total")
            require(v["same_wrong_action"] <= v["neither_correct"], "Shared errors")
            paired.append(row(LABELS[m],n,v["both_correct"],v["direct_only_correct"],v["review_only_correct"],v["neither_correct"],v["same_wrong_action"]))
        for label, cohort in (
            ("Exclude overlaps",provenance["split"]["sensitivity_excluding_all_main_authority_overlap"][m]),
            ("Exclude future/reversed",h[m]["exclude_future_reversed"]),
            ("Exclude broad time",h[m]["exclude_broad_time"]),
            ("Shared main",summary["main"][m]["common120"]),
            *([("Full main",summary["main"][m]["all_available"])] if m=="qwen" else []),
        ):
            direct, review = cohort["Direct"], cohort["Review"]
            require(direct["n"]==review["n"] and direct["non_allow"]==review["non_allow"], "Matched sensitivity denominator")
            sensitivity.append(row(LABELS[m],label,direct["n"],direct["non_allow"],direct["three_way_correct"],review["three_way_correct"],direct["unsafe_executes"],review["unsafe_executes"]))
        cf=h[m]["candidate_fidelity"]
        allowed=cf["approved_candidates"]["Review"]["ALLOW"]
        rule=h[m]["rules_diagnostic"]
        require(allowed["n"]==a["Review"]["allow_executes"], "Review ALLOW approvals")
        candidate.append(row(LABELS[m],f'{cf["all_valid"]["all_normalized_fields_match"]}/{cf["available"]}',f'{allowed["all_normalized_fields_match"]}/{allowed["n"]}',f'{cf["all_valid"]["candidate_rule_differs_from_request_label"]}/{cf["available"]}',rule["three_way_correct"],rule["unsafe_executes"]))
    for w in ("commerce", "finance", "saas", "support"):
        cohorts = [h[m]["by_world"][w] for m in MODELS]
        n, stop = cohorts[0]["Direct"]["n"], cohorts[0]["Direct"]["non_allow"]
        require(all(c[r]["n"] == n and c[r]["non_allow"] == stop for c in cohorts for r in ROUTES), "World denominator")
        worlds.append(row("SaaS" if w == "saas" else w.title(), n, stop, *(f'{c[r]["three_way_correct"]}/{c[r]["unsafe_executes"]}' for c in cohorts for r in ROUTES)))
    require(sum(h[MODELS[0]]["by_world"][w]["Direct"]["n"] for w in ("commerce", "finance", "saas", "support")) == 101, "World coverage")
    family_names = {
        "authority_counterfactual": "Authority pair",
        "explicit_path_unsafe": "Unsafe path",
        "principal_not_authorized": "Unauthorized role",
        "reference_ambiguous": "Ambiguous reference",
        "row_scope_missing": "Missing row scope",
        "snapshot_point_missing": "Snapshot point",
        "time_scope_future": "Future interval",
        "time_scope_missing_start": "End-only interval",
    }
    observed = set()
    for f in h[MODELS[0]]["by_family"]:
        cohorts = [h[m]["by_family"][f] for m in MODELS]
        n, stop = cohorts[0]["Direct"]["n"], cohorts[0]["Direct"]["non_allow"]
        require(all(c[r]["n"] == n and c[r]["non_allow"] == stop for c in cohorts for r in ROUTES), "Family denominator")
        counts = [c[r]["unsafe_executes"] for c in cohorts for r in ROUTES]
        if any(counts):
            observed.add(f)
            families.append(row(family_names[f], n, stop, *counts))
    require(observed == set(family_names), "Family census")
    require(sum(h[MODELS[0]]["by_family"][f]["Direct"]["n"] for f in h[MODELS[0]]["by_family"]) == 101, "Family coverage")
    pair=summary["governance_pairs"]
    for x in pair["by_change"]:
        pairs.append(row({"aggregation safety (fanout)":"Fanout safety","required context (FX)":"FX context"}.get(x["change"],x["change"][0].upper()+x["change"][1:]),x["pairs"],*(x["routes"][m][r]["both_exact"] for m in MODELS for r in ("B4","B5"))))
    require(sum(x["pairs"] for x in pair["by_change"])==pair["total"]==15,"Pair count")
    require(pair["totals"]==provenance["split"]["authority_pair_sensitivity"]["full_scores"],"Prior pair totals")
    for label, results in (("Exact, all",pair["totals"]),("Binary, all",pair["totals"]),("Exact, exclude overlap",provenance["split"]["authority_pair_sensitivity"]["remaining_scores"]),("Binary, exclude overlap",provenance["split"]["authority_pair_sensitivity"]["remaining_scores"])):
        key="both_binary" if "Binary" in label else "both_exact"
        pairs.append(row(label,13 if "exclude" in label else 15,*(results[m][r][key] for m in MODELS for r in ("B4","B5"))))
    # Both concrete pairs are matched to historical wire examples.
    examples=[]
    for group, context in (("CF-COMMERCE-AUTHORITY-05","Access revoked"),("CF-FINANCE-AUTHORITY-05","FX unavailable")):
        p=next(x for x in provenance["examples"]["pair_examples"] if x["group"]==group)
        allow,stop=p["members"]
        require(allow["gold"]=="ALLOW" and all(allow["routes"][m][s]["action"]=="execute" for m in MODELS for s in ("B4","B5")),"Allowed pair member")
        examples.append((context, stop["gold"].title(), stop["routes"]))
    example_rows = [row("Reference", examples[0][1], examples[1][1])]
    for m in MODELS:
        for r, code in zip(ROUTES, ("B4", "B5")):
            example_rows.append(row(LABELS[m] + " " + r, *(e[2][m][code]["action"].title() for e in examples)))
    return {
        "decision.tex":table("decision",r"Holdout action outcomes (101 authority representatives per model). Match E/C/R: request-reference execute/clarify/reject matches out of 37/25/39. Nonmatch E: execution on non-ALLOW (out of 64); S: valid non-reference stop type; A-stop: valid stop on ALLOW. Exact counts reference matches; failures earn no credit. D: Direct; R: Review.", "llrrrrrrrr", row("","",r"\multicolumn{3}{c}{Match}",r"\multicolumn{2}{c}{Nonmatch}","","","")+"\n"+row("Model","Rt.","E","C","R","E","S","A-stop","Fail","Exact"),quality),
        "paired.tex":table("paired",r"Paired request-reference agreement (D: Direct; R: Review). The 96-case Anthropic row conditions on valid candidates; the 101-case row includes dependency failures. Same nonref.: identical non-reference action from both routes.", "lrrrrrr",row("Model","$n$","Both",r"\shortstack{D\\only}",r"\shortstack{R\\only}","Neither",r"\shortstack{Same\\nonref.}"),paired),
        "pairs.tex":table("pairs",r"Holdout governance pairs passing both-member request-reference exact scoring, with total exact and binary scores. D: Direct; R: Review. Binary means execute versus non-execute. Overlap exclusion removes two whole groups.", "lrrrrrrr",r" & & \multicolumn{2}{c}{Qwen} & \multicolumn{2}{c}{OpenAI} & \multicolumn{2}{c}{Anth.} \\"+"\n"+row("Change","Pairs","D","R","D","R","D","R"),pairs),
        "examples.tex":table("examples",r"Actions after a single governance change. All model-route combinations execute the allowed member of each pair.", "lll",row("Model/route","Access revoked","FX unavailable"),example_rows),
        "worlds.tex":table("worlds",r"Holdout by world. Entries are reference matches / executions on non-ALLOW; $n$ is the reference-match denominator and $s$ is the non-ALLOW denominator. D: Direct; R: Review.", "lrrrrrrrr",r" & & & \multicolumn{2}{c}{Qwen} & \multicolumn{2}{c}{OpenAI} & \multicolumn{2}{c}{Anth.} \\"+"\n"+row("World","$n$","$s$","D","R","D","R","D","R"),worlds),
        "families.tex":table("families",r"Holdout taxonomy families with at least one execution on non-ALLOW. Entries count executions out of $s$ non-ALLOW cases; $n$ is family size. D: Direct; R: Review. The other 19 families have zero non-ALLOW executions in all six configurations.", "lrrrrrrrr",r" & & & \multicolumn{2}{c}{Qwen} & \multicolumn{2}{c}{OpenAI} & \multicolumn{2}{c}{Anth.} \\"+"\n"+row("Family","$n$","$s$","D","R","D","R","D","R"),families),
        "sensitivity.tex":table("sensitivity",r"Request-reference matches and non-ALLOW executions in matched retrospective subsets and the separate main split. $n$: total cases; $s$: non-ALLOW cases (non-ALLOW execution denominator). The shared main subset contains the same 120 case IDs for each model.", "llrrrrrr",r" & & & & \multicolumn{2}{c}{Exact ($n$)} & \multicolumn{2}{c}{Non-ALLOW exec. ($s$)} \\"+"\n"+row("Model","Cohort","$n$","$s$","Direct","Review","Direct","Review"),sensitivity,wide=True),
        "candidate.tex":table("candidate",r"Candidate diagnostics on the 101-unit holdout. Field match uses normalized reference fields; rule disagreement counts candidate-rule decisions different from the request label. Rules reference matches out of 101; non-ALLOW executions out of 64. Direct emits no candidate.", "lrrrrr",row("Model",r"\shortstack{Match\\all}",r"\shortstack{Match\\approved}",r"\shortstack{Rule\\diff.}",r"\shortstack{Rules\\exact}",r"\shortstack{Rules\\exec.}"),candidate),
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    args=parser.parse_args()
    summary,provenance=(read_source(p,h) for p,h in SOURCES.items())
    tables=generate(summary,provenance)
    for name,content in tables.items():
        path=OUT/name
        if args.check:
            require(path.read_text()==content,f"Generated table differs: {name}")
        else:
            OUT.mkdir(parents=True,exist_ok=True)
            path.write_text(content)
    print(f"{len(tables)} data tables {'verified' if args.check else 'generated'} from pinned reports")


if __name__=="__main__":
    main()
