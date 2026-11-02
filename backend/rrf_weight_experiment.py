"""RRF 가중치 오프라인 비교 실험 (RI 4단계). 저장된 Vector·Keyword 후보 순위와 GT 만 쓴다.

DB·임베딩·LLM 을 호출하지 않고 서비스 검색 코드를 바꾸지 않는다. 가중치 이외(k=60, 후보 깊이 30, Top-10, 동점 규칙)는 고정한다.
먼저 현행 1.0/1.0 이 30문항 Top-10·지표를 재현하는지 rrf_offline.verify 로 확인하고, 실패하면 실험하지 않고 중단한다.
지표는 retrieval_eval.compute_metrics 를 그대로 쓴다.

사용:
  python rrf_weight_experiment.py --diagnostics A.json B.json --questions Q.json --baseline-result R.json \
      --sort-keys K.json --output-dir <새 폴더>
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import retrieval_diagnostics as RD
import rrf_offline as RO
from retrieval_eval import compute_metrics

SETTINGS = {  # 지정된 네 가지만. 추가 탐색 금지
    "Baseline": {"w_vector": 1.0, "w_keyword": 1.0},
    "A": {"w_vector": 1.5, "w_keyword": 1.0},
    "B": {"w_vector": 2.0, "w_keyword": 1.0},
    "C": {"w_vector": 1.0, "w_keyword": 1.5},
}
FIXED = {"k": RO.DEFAULT_K, "depth": RO.DEFAULT_DEPTH, "top_k": RO.TOP_K}
EPS = 1e-12
FOCUS = {"q009": "q009", "q029": "q029"}


def run_setting(records, questions, sort_keys, w):
    out = {}
    for q in questions:
        fused = RO.recompute_question(records[q["id"]], sort_keys, **FIXED_FUSE, **w)
        out[q["id"]] = [cid for cid, _ in fused]
    return out  # 전체 순위 (Top-10 은 앞 10개)


FIXED_FUSE = {"k": FIXED["k"], "depth": FIXED["depth"]}


def composition(rec, top10):
    vr = {c["chunk_id"]: c["rank"] for c in rec["vector"]["candidates"]}
    kr = {c["chunk_id"]: c["rank"] for c in rec["keyword"]["candidates"]}
    both = sum(1 for c in top10 if c in vr and c in kr)
    v_only = sum(1 for c in top10 if c in vr and c not in kr)
    k_only = sum(1 for c in top10 if c in kr and c not in vr)
    return {"both": both, "vector_only": v_only, "keyword_only": k_only, "both_ratio": both / len(top10)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--diagnostics", nargs="+", required=True, type=Path)
    ap.add_argument("--questions", required=True, type=Path)
    ap.add_argument("--baseline-result", required=True, type=Path)
    ap.add_argument("--sort-keys", required=True, type=Path)
    ap.add_argument("--output-dir", required=True, type=Path)
    args = ap.parse_args()
    if args.output_dir.exists():
        print(f"출력 폴더가 이미 있습니다. 덮어쓰지 않고 중단: {args.output_dir}")
        sys.exit(3)

    records = RO.merge_diagnostics(args.diagnostics)
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    baseline = json.loads(args.baseline_result.read_text(encoding="utf-8"))
    sort_keys = RO.load_sort_keys(args.sort_keys)
    if [q["id"] for q in questions] != [q["id"] for q in baseline["questions"]] or set(records) != {q["id"] for q in questions}:
        print("질문 목록이 Baseline·진단 데이터와 다릅니다. 중단")
        sys.exit(2)

    # 사전 재현 확인 (실패 시 중단)
    ver = RO.verify(records, questions, baseline, sort_keys)
    print(f"사전 재현: Top-10 {ver['n_top10_identical']}/{ver['n_questions']} 일치, macro 최대 차이 {ver['macro_max_abs_diff']}")
    if not ver["all_identical"]:
        print("현행 1.0/1.0 재현 실패. 실험하지 않고 중단합니다:", json.dumps(ver["mismatches"][:3], ensure_ascii=False))
        sys.exit(1)

    qrels = {q["id"]: {c["chunk_id"]: c["relevance"] for c in q["relevant_chunks"]} for q in questions}
    ranks = {name: run_setting(records, questions, sort_keys, w) for name, w in SETTINGS.items()}
    # Baseline 설정이 현행 재현과 같은 Top-10 인지 한 번 더 (재현 경로와 이 스크립트 경로의 일치)
    for q in questions:
        assert ranks["Baseline"][q["id"]][:10] == baseline["questions"][[b["id"] for b in baseline["questions"]].index(q["id"])]["ranking_top10"]["hybrid"]

    per_q, summary = {}, {}
    for name in SETTINGS:
        ms = {q["id"]: compute_metrics(ranks[name][q["id"]][:10], qrels[q["id"]]) for q in questions}
        macro = {key: sum(ms[q["id"]][key] for q in questions) / len(questions) for key in RO.METRIC_KEYS}
        summary[name] = {"weights": SETTINGS[name], "macro": macro}
        per_q[name] = ms
    base_macro = summary["Baseline"]["macro"]
    for name in SETTINGS:
        summary[name]["macro_delta_vs_baseline"] = {key: summary[name]["macro"][key] - base_macro[key] for key in RO.METRIC_KEYS}
        d = [per_q[name][q["id"]]["ndcg@10"] - per_q["Baseline"][q["id"]]["ndcg@10"] for q in questions]
        summary[name]["ndcg10_vs_baseline_questions"] = {
            "improved": sum(1 for x in d if x > EPS), "same": sum(1 for x in d if abs(x) <= EPS), "worse": sum(1 for x in d if x < -EPS)}
        for key in ("recall@10", "rr"):
            dk = [per_q[name][q["id"]][key] - per_q["Baseline"][q["id"]][key] for q in questions]
            summary[name][f"{key}_vs_baseline_questions"] = {
                "improved": sum(1 for x in dk if x > EPS), "same": sum(1 for x in dk if abs(x) <= EPS), "worse": sum(1 for x in dk if x < -EPS)}

    # 질문별 비교 + 진입·이탈 + 구성(교집합)
    comp_sum = {name: {"both": 0, "vector_only": 0, "keyword_only": 0} for name in SETTINGS}
    questions_out = []
    for q in questions:
        qid, rel = q["id"], qrels[q["id"]]
        rec = records[qid]
        row = {"id": qid, "n_gt2": sum(1 for r in rel.values() if r == 2), "n_gt1": sum(1 for r in rel.values() if r == 1), "settings": {}}
        base_top = ranks["Baseline"][qid][:10]
        for name in SETTINGS:
            top = ranks[name][qid][:10]
            comp = composition(rec, top)
            for key in ("both", "vector_only", "keyword_only"):
                comp_sum[name][key] += comp[key]
            entered = [c for c in top if c not in base_top]
            left = [c for c in base_top if c not in top]
            row["settings"][name] = {
                "metrics": per_q[name][qid],
                "ndcg10_delta": per_q[name][qid]["ndcg@10"] - per_q["Baseline"][qid]["ndcg@10"],
                "top10": top, "composition": comp,
                "entered_vs_baseline": [{"chunk_id": c, "relevance": rel.get(c, 0)} for c in entered],
                "left_vs_baseline": [{"chunk_id": c, "relevance": rel.get(c, 0)} for c in left],
            }
        questions_out.append(row)
    n = len(questions)
    for name in SETTINGS:
        cs = comp_sum[name]
        summary[name]["top10_composition_total"] = {**cs, "both_ratio_macro": sum(r["settings"][name]["composition"]["both_ratio"] for r in questions_out) / n,
                                                     "avg_vector_only_per_question": cs["vector_only"] / n,
                                                     "avg_keyword_only_per_question": cs["keyword_only"] / n}
        ent2 = sum(1 for r in questions_out for e in r["settings"][name]["entered_vs_baseline"] if e["relevance"] == 2)
        left2 = sum(1 for r in questions_out for e in r["settings"][name]["left_vs_baseline"] if e["relevance"] == 2)
        ent1 = sum(1 for r in questions_out for e in r["settings"][name]["entered_vs_baseline"] if e["relevance"] == 1)
        left1 = sum(1 for r in questions_out for e in r["settings"][name]["left_vs_baseline"] if e["relevance"] == 1)
        summary[name]["gt_membership_vs_baseline"] = {"gt2_entered": ent2, "gt2_left": left2, "gt1_entered": ent1, "gt1_left": left1,
                                                      "nongt_entered": sum(len(r["settings"][name]["entered_vs_baseline"]) for r in questions_out) - ent2 - ent1}
        # 교집합 비율 변화와 nDCG@10 변화의 관계 (관찰용, 인과 아님)
        changed = [r for r in questions_out if abs(r["settings"][name]["composition"]["both_ratio"] - r["settings"]["Baseline"]["composition"]["both_ratio"]) > EPS]
        summary[name]["both_ratio_change_vs_ndcg"] = {
            "n_questions_ratio_changed": len(changed),
            "mean_ndcg10_delta_where_ratio_changed": (sum(r["settings"][name]["ndcg10_delta"] for r in changed) / len(changed)) if changed else None,
            "ratio_down_improved_worse_same": [
                sum(1 for r in changed if r["settings"][name]["composition"]["both_ratio"] < r["settings"]["Baseline"]["composition"]["both_ratio"] and r["settings"][name]["ndcg10_delta"] > EPS),
                sum(1 for r in changed if r["settings"][name]["composition"]["both_ratio"] < r["settings"]["Baseline"]["composition"]["both_ratio"] and r["settings"][name]["ndcg10_delta"] < -EPS),
                sum(1 for r in changed if r["settings"][name]["composition"]["both_ratio"] < r["settings"]["Baseline"]["composition"]["both_ratio"] and abs(r["settings"][name]["ndcg10_delta"]) <= EPS)],
        }

    # q009·q029 상세
    focus = {}
    for qid in FOCUS:
        rec = records[qid]
        vr = {c["chunk_id"]: c["rank"] for c in rec["vector"]["candidates"]}
        kr = {c["chunk_id"]: c["rank"] for c in rec["keyword"]["candidates"]}
        gt = qrels[qid]
        gts = sorted(gt, key=lambda c: (-gt[c], c))
        chunks = []
        for c in gts:
            chunks.append({"chunk_id": c, "relevance": gt[c], "vector_rank": vr.get(c), "keyword_rank": kr.get(c),
                           "rrf_rank": {name: (ranks[name][qid].index(c) + 1 if c in ranks[name][qid] else None) for name in SETTINGS}})
        focus[qid] = {"gt_chunks": chunks,
                      "ndcg@10": {name: per_q[name][qid]["ndcg@10"] for name in SETTINGS},
                      "metrics": {name: per_q[name][qid] for name in SETTINGS},
                      "composition": {name: composition(rec, ranks[name][qid][:10]) for name in SETTINGS}}

    args.output_dir.mkdir(parents=True)
    here = Path(__file__).parent
    meta = {
        "purpose": "RRF weight offline comparison (RI step 4). Saved candidates and GT only; no DB/embedding/LLM calls.",
        "created_at_local": RD.build_run_document([], run_status="n/a", questions_path=args.questions, search_params={})["created_at_local"],
        "git_head": RD.git_head(),
        "git_note": "working tree contains uncommitted code (retrieval_eval.py, services/vector_store.py, retrieval_diagnostics.py, rrf_offline.py, rrf_weight_experiment.py); hashes below",
        "code_sha256": {f: RD.sha256_file(here / f) for f in ("rrf_offline.py", "rrf_weight_experiment.py", "retrieval_eval.py", "retrieval_diagnostics.py")},
        "fixed": {**FIXED, "tie_break": "(-score, filename, chunk_index, chunk_id)", "n_questions": n},
        "settings": SETTINGS,
        "precheck": {"baseline_reproduction_top10_identical": f"{ver['n_top10_identical']}/{ver['n_questions']}", "macro_max_abs_diff": ver["macro_max_abs_diff"]},
        "inputs": {**{f"diagnostics_{i}": {"path": str(p), "sha256": RD.sha256_file(p)} for i, p in enumerate(args.diagnostics)},
                   "questions": {"path": str(args.questions), "sha256": RD.sha256_file(args.questions)},
                   "baseline_result": {"path": str(args.baseline_result), "sha256": RD.sha256_file(args.baseline_result)},
                   "sort_keys": {"path": str(args.sort_keys), "sha256": RD.sha256_file(args.sort_keys)}},
        "command": "python rrf_weight_experiment.py " + " ".join(sys.argv[1:]),
    }
    RD.write_new_json(args.output_dir / "settings_metrics.json", {"meta": meta, "summary": summary})
    RD.write_new_json(args.output_dir / "per_question_comparison.json", {"questions": questions_out})
    RD.write_new_json(args.output_dir / "q009_q029_detail.json", focus)

    for name in SETTINGS:
        m, d = summary[name]["macro"], summary[name]["macro_delta_vs_baseline"]
        print(f"{name:9s} " + " ".join(f"{m[k]:.4f}({d[k]:+.4f})" for k in RO.METRIC_KEYS), summary[name]["ndcg10_vs_baseline_questions"])
    print("저장:", args.output_dir)


if __name__ == "__main__":
    main()
