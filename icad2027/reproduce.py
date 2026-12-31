"""Verify frozen scored-record analysis offline; no semantic adjudication."""
from collections import Counter, defaultdict
import hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"src")]
from icad_2027_reanalysis import MODELS,MAIN,HOLDOUT,GOLD,derive,rows,require,time_related
from icad_2027_paper_tables import generate
from split_checks import split_audit,pair_score
from mia_bench.final_manifest_v3 import generate_final_manifest,preflight_manifest
from mia_bench.oracle_v3 import CanonicalRequestV3
from mia_bench.oracle_v4 import evaluate_v4,_resolve_metric
from mia_bench.expanded_serialization_v3 import world_from_dict
FIELDS=("metric_ref","dimensions","start_year","end_year","version_hint","entity_path","temporal_operation","calendar_kind","target_currency","row_scope","certification_requirement")
def read(p): return json.loads((ROOT/p).read_text())
def main():
    for p,h in read("SHA256SUMS.json").items(): require(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h,"Checksum drift: "+p)
    expected=read("reports/icad-2027-reanalysis/summary.json");actual=derive(ROOT)
    require({k:v for k,v in actual.items() if k!="input_sha256"}=={k:v for k,v in expected.items() if k!="input_sha256"},"Reanalysis differs")
    prov=read("reports/icad-2027-reanalysis/provenance.json")
    manifest=generate_final_manifest()
    require(preflight_manifest(manifest)["manifest_commitment_sha256"]==prov["manifest_commitment"],"Manifest drift")
    by_id={r["scenario_id"]:r for r in manifest}
    hold={m:{r["scenario_id"]:r for r in rows(ROOT,HOLDOUT[m],120)} for m in MODELS}
    require(split_audit(ROOT,manifest,hold)==prov["split"],"Split sensitivity differs")
    shared=dual=direct_errors=shared_dual=available=0
    for m in MODELS:
        for sid,r in hold[m].items():
            original=by_id[sid]
            require(r["gold_candidate"]==original["canonical_request"] and r["gold_reasons"]==original["gold_reasons"],"Gold drift")
            c=r["b2_candidate"]
            if c is not None:
                w=world_from_dict(original["world_payload"])
                v=evaluate_v4(w,CanonicalRequestV3(**(c|{"role":original["principal"],"dimensions":tuple(c["dimensions"]),"entity_path":tuple(c["entity_path"])})))
                require((v.decision,list(v.reasons))==(r["candidate_oracle_decision"],r["candidate_oracle_reasons"]),"Candidate rule drift")
                diff=[]
                for f in FIELDS:
                    a,b=c[f],r["gold_candidate"][f]
                    if f=="metric_ref":
                        aa,bb=_resolve_metric(w,a),_resolve_metric(w,b)
                        if aa and bb: a,b=sorted(aa),sorted(bb)
                    elif f=="dimensions": a,b=sorted(a),sorted(b)
                    if a!=b: diff.append(f)
                require(diff==r["candidate_field_differences"],"Field comparison drift")
            if not r["authority_unit"]: continue
            a,b=r["actions"]["B4"],r["actions"]["B5"];g=GOLD[r["gold_decision"]]
            available+=c is not None;direct_errors+=a!=g;shared+=a==b!=g
            hard=r["gold_decision"]==r["candidate_oracle_decision"]=="REJECT" and b=="execute"
            dual+=hard;shared_dual+=hard and a=="execute"
    require((direct_errors,shared,dual,shared_dual,available)==(28,25,11,6,298),"Paired diagnostic differs")
    expected_tests={"qwen":(7,0,0.015625),"openai":(2,0,0.5),"anthropic":(4,1,0.375)}
    for m in MODELS:
        authority=[r for r in hold[m].values() if r["authority_unit"]]
        eligible=[r for r in authority if r["b2_candidate"] is not None]
        a=sum(r["actions"]["B4"]==GOLD[r["gold_decision"]] and r["actions"]["B5"]!=GOLD[r["gold_decision"]] for r in eligible)
        b=sum(r["actions"]["B5"]==GOLD[r["gold_decision"]] and r["actions"]["B4"]!=GOLD[r["gold_decision"]] for r in eligible)
        n=a+b
        p=min(1.0,2*sum(math.comb(n,k) for k in range(min(a,b)+1))/2**n)
        require((a,b,p)==expected_tests[m],"Sign-test drift")
        require(sum(time_related(r) for r in authority)==20 and sum(time_related(r,True) for r in authority)==5,"Time subset drift")
        print(f"{m}: direct-only={a}, review-only={b}, exact two-sided nominal p={p:g}")
    groups=defaultdict(list)
    for r in manifest:
        if r["split"]=="sealed_holdout" and r["counterfactual_group"]: groups[r["counterfactual_group"]].append(r)
    for s in expected["governance_pairs"]["by_change"]:
        ps=[groups[g] for g in s["pair_ids"]]
        require(len(ps)==s["pairs"] and pair_score(ps,hold)==s["routes"],"Pair stratum drift")
    for p in prov["examples"]["pair_examples"]:
        for member in p["members"]:
            for m in MODELS:
                for s in ("B4","B5"): require(hold[m][member["id"]]["actions"][s]==member["routes"][m][s]["action"],"Example action drift")
    hist=read("evidence/historical-label-audit.json");c=Counter((r["gold_decision"],r["auditor_decision"]) for r in hist)
    agree=sum(n for (g,a),n in c.items() if g==a)
    chance=sum(sum(n for (g,a),n in c.items() if g==v)*sum(n for (g,a),n in c.items() if a==v) for v in GOLD)/len(hist)**2
    require((len(hist),agree,round((agree/len(hist)-chance)/(1-chance),3))==(60,57,.925),"Historical label audit drift")
    for name,content in generate(actual,prov).items(): require((ROOT/"tables"/name).read_text()==content,"Table differs: "+name)
    print("Verified 600-case manifest, 1,080 scored model-cases, 303 authority observations, candidate rules, split and pair sensitivities, historical audit tally and eight tables.")
    print("28 Direct errors; 25 missed by disagreement filter; 11 dual-REJECT Review executions; six shared. No candidate-conditioned correctness inferred.")
if __name__=="__main__":main()
