from collections import defaultdict
import hashlib,json
from icad_2027_reanalysis import MODELS, MAIN, GOLD, PAIR_REPORT, compare, require, rows
from mia_bench.analysis_plan_v3 import authority_unit_id,primary_authority_rows
WORLDS=("commerce","finance","saas","support")
def sha(b):
    return hashlib.sha256(b).hexdigest()

def hs(s):
    return sha(s.encode("utf-8"))

def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def read_json(root, p):
    return json.loads((root / p).read_text())

def replication_ids(main):
    # Independent implementation of the frozen v3.2 selection algorithm.
    subset=[]
    for w in WORLDS:
        wr=[r for r in main if r["world"]==w]
        groups=defaultdict(list)
        for r in wr:
            if r["counterfactual_group"]:
                groups[r["counterfactual_group"]].append(r)
        for g in sorted((g for g,p in groups.items() if len(p)==2),key=lambda g:hs(f"replication-v3.2|{w}|cf|{g}"))[:6]:
            subset.extend(r["scenario_id"] for r in groups[g])
        for d in ("ALLOW","REJECT","CLARIFY"):
            base=[r for r in wr if not r["counterfactual_group"] and r["gold_decision"]==d]
            subset.extend(r["scenario_id"] for r in sorted(base,key=lambda r:hs(f"replication-v3.2|{w}|base|{d}|{r['scenario_id']}"))[:6])
    require(len(subset)==len(set(subset))==120,"Replication subset size drift")
    return set(subset)

def public_world(row):
    return json.loads(canonical({k:v for k,v in row["world_payload"].items() if k!="unsupported_by_mia"}))

def visible_key(row):
    # Scenario ID excluded: this tests equality of semantically visible facts,
    # not byte-identical provider envelopes that carry different IDs.
    return canonical([public_world(row),row["surface"],row["principal"]])

def pair_score(groups,cases):
    return {m:{s:{"both_exact":sum(all(cases[m][r["scenario_id"]]["actions"][s]==GOLD[r["gold_decision"]] for r in p) for p in groups),
                   "both_binary":sum(all((cases[m][r["scenario_id"]]["actions"][s]=="execute")== (r["gold_decision"]=="ALLOW") for r in p) for p in groups)}
               for s in ("B4","B5")} for m in MODELS}

def split_audit(root, manifest, cases):
    main=[r for r in manifest if r["split"]=="main"]
    hold=[r for r in manifest if r["split"]=="sealed_holdout"]
    auth=list(primary_authority_rows(hold))
    require(len(main)==480 and len(hold)==120 and len(auth)==101, "Manifest partition size drift")
    expected_ids={r["scenario_id"] for r in auth}
    common=replication_ids(main)
    observed={m:rows(root,MAIN[m],480 if m=="qwen" else 120) for m in MODELS}
    m_by_id={r["scenario_id"]:r for r in main}
    for m in MODELS:
        require(set(cases[m])=={r["scenario_id"] for r in hold}, "Holdout model IDs drift")
        require({r["scenario_id"] for r in observed[m]}==(set(m_by_id) if m=="qwen" else common), "Main model subset drift")
        require(all(r["gold_decision"]==m_by_id[r["scenario_id"]]["gold_decision"] for r in observed[m]),"Main gold drift")
        require({k for k,r in cases[m].items() if r["authority_unit"]}==expected_ids, "Authority membership drift")
        require(all((cases[m][r["scenario_id"]]["gold_decision"],cases[m][r["scenario_id"]]["surface"])==
                    (r["gold_decision"],r["surface"]) for r in hold),"Holdout gold/surface drift")
    require(not set(m_by_id)&{r["scenario_id"] for r in hold}, "Scenario ID overlap")
    pg=defaultdict(list)
    for r in manifest:
        if r["counterfactual_group"]: pg[r["counterfactual_group"]].append(r)
    require(all(len(p)==2 and p[0]["split"]==p[1]["split"] for p in pg.values()),"Counterfactual group crosses splits")
    all_main_units={authority_unit_id(r) for r in main}
    dup={r["scenario_id"] for r in auth if authority_unit_id(r) in all_main_units}
    held_pairs=[p for p in pg.values() if p[0]["split"]=="sealed_holdout" and p[0]["taxonomy_family"]=="authority_counterfactual"]
    require(len(held_pairs)==15,"Held authority pair count")
    no_overlap_pairs=[p for p in held_pairs if all(authority_unit_id(r) not in all_main_units for r in p)]
    def counts(key):
        a={key(r) for r in main}; b={key(r) for r in hold}
        return {"distinct_shared_keys":len(a&b),"holdout_rows_matching_main":sum(key(r) in a for r in hold),
                "authority_representatives_matching_main":sum(key(r) in a for r in auth)}
    model_main_units={m:{authority_unit_id(m_by_id[x["scenario_id"]]) for x in observed[m]} for m in MODELS}
    out={"manifest_rows_by_split":{s:{w:{"n":sum(r["world"]==w for r in rs),
              "counterfactual_rows":sum(r["world"]==w and bool(r["counterfactual_group"]) for r in rs),
              "base_gold":{g:sum(r["world"]==w and not r["counterfactual_group"] and r["gold_decision"]==g for r in rs) for g in GOLD}}
              for w in WORLDS} for s,rs in (("main",main),("holdout",hold))},
         "shared_main_subset": {"n":len(common),"selection_matches_both_replications":True,"ids_sha256":hs(canonical(sorted(common)))},
         "overlap":{k:counts(f) for k,f in (("taxonomy_family",lambda r:r["taxonomy_family"]),
             ("surface_style",lambda r:r["surface_style"]),("canonical_request_hash",lambda r:r["request_hash"]),
             ("surface_text",lambda r:r["surface"]),("world_hash_plus_request_hash",lambda r:(r["world_hash"],r["request_hash"])),
             ("semantic_authority_unit",authority_unit_id),("visible_facts_surface_principal",visible_key))},
         "overlapping_authority_representatives":[{"holdout_id":r["scenario_id"],"gold":r["gold_decision"],"surface":r["surface"],
             "counterfactual_group":r["counterfactual_group"],"main_ids":sorted(x["scenario_id"] for x in main if authority_unit_id(x)==authority_unit_id(r))}
             for r in auth if r["scenario_id"] in dup],
         "sensitivity_excluding_all_main_authority_overlap":{m:compare([cases[m][r["scenario_id"]] for r in auth if r["scenario_id"] not in dup]) for m in MODELS},
         "model_specific_main_seen_authority":{m:sum(authority_unit_id(r) in model_main_units[m] for r in auth) for m in MODELS},
         "authority_pair_sensitivity":{"full_n":len(held_pairs),"remaining_n":len(no_overlap_pairs),
             "excluded_groups":sorted(p[0]["counterfactual_group"] for p in held_pairs if p not in no_overlap_pairs),
             "full_scores":pair_score(held_pairs,cases),"remaining_scores":pair_score(no_overlap_pairs,cases)}}
    require(out["authority_pair_sensitivity"]["full_scores"]==read_json(root,PAIR_REPORT)["authority_pairs"]["totals"],"Original authority-pair totals drift")
    require(len(dup)==7,"Cross-split overlap drift")
    return out
