"""RRF k 값 오프라인 비교 실험. 저장된 Vector·Keyword 후보 순위와 GT 만 쓴다 (DB·임베딩·LLM 호출 없음, 서비스 코드 미변경).

k 이외(가중치 1.0/1.0, 후보 깊이 30, Top-10, 동점 규칙)는 고정한다. 먼저 k=60 이 30문항 Top-10·지표를 재현하는지 확인하고 실패하면 중단한다.
지표는 retrieval_eval.compute_metrics, 순위 계산은 rrf_offline.fuse 를 그대로 쓴다.

사용: python rrf_k_experiment.py --diagnostics A.json B.json --questions Q.json --baseline-result R.json --sort-keys K.json --output-dir <새 폴더>
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import retrieval_diagnostics as RD
import rrf_offline as RO
from retrieval_eval import compute_metrics
from rrf_weight_experiment import composition

K_VALUES = [10, 20, 40, 60, 80]  # 지정된 값만. 추가 탐색 금지
BASE_K = 60
EPS = 1e-12
FOCUS = ("q009", "q029")


def counts(deltas):
    return {"improved": sum(1 for x in deltas if x > EPS), "same": sum(1 for x in deltas if abs(x) <= EPS),
            "worse": sum(1 for x in deltas if x < -EPS)}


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

    ver = RO.verify(records, questions, baseline, sort_keys)
    print(f"사전 재현(k=60, 1.0/1.0, 깊이 30): Top-10 {ver['n_top10_identical']}/{ver['n_questions']}, macro 최대 차이 {ver['macro_max_abs_diff']}")
    if not ver["all_identical"]:
        print("재현 실패. 실험하지 않고 중단:", json.dumps(ver["mismatches"][:3], ensure_ascii=False))
        sys.exit(1)

    qrels = {q["id"]: {c["chunk_id"]: c["relevance"] for c in q["relevant_chunks"]} for q in questions}
    ranks = {k: {q["id"]: [c for c, _ in RO.recompute_question(records[q["id"]], sort_keys, k=k, depth=RO.DEFAULT_DEPTH,
                                                              w_vector=1.0, w_keyword=1.0)] for q in questions} for k in K_VALUES}
    base_by_id = {b["id"]: b for b in baseline["questions"]}
    for q in questions:  # k=60 경로가 Baseline Top-10 과 같은지 한 번 더
        assert ranks[BASE_K][q["id"]][:10] == base_by_id[q["id"]]["ranking_top10"]["hybrid"]

    n = len(questions)
    per_q = {k: {q["id"]: compute_metrics(ranks[k][q["id"]][:10], qrels[q["id"]]) for q in questions} for k in K_VALUES}
    summary = {}
    for k in K_VALUES:
        macro = {key: sum(per_q[k][q["id"]][key] for q in questions) / n for key in RO.METRIC_KEYS}
        summary[k] = {"macro": macro}
    for k in K_VALUES:
        summary[k]["macro_delta_vs_k60"] = {key: summary[k]["macro"][key] - summary[BASE_K]["macro"][key] for key in RO.METRIC_KEYS}
        for key, label in (("ndcg@10", "ndcg10"), ("recall@10", "recall10"), ("rr", "mrr")):
            summary[k][f"{label}_vs_k60_questions"] = counts([per_q[k][q["id"]][key] - per_q[BASE_K][q["id"]][key] for q in questions])

    questions_out = []
    for q in questions:
        qid, rel, rec = q["id"], qrels[q["id"]], records[q["id"]]
        base_top = ranks[BASE_K][qid][:10]
        row = {"id": qid, "settings": {}}
        for k in K_VALUES:
            top = ranks[k][qid][:10]
            row["settings"][str(k)] = {
                "metrics": per_q[k][qid], "ndcg10_delta": per_q[k][qid]["ndcg@10"] - per_q[BASE_K][qid]["ndcg@10"],
                "top10": top, "composition": composition(rec, top),
                "entered_vs_k60": [{"chunk_id": c, "relevance": rel.get(c, 0)} for c in top if c not in base_top],
                "left_vs_k60": [{"chunk_id": c, "relevance": rel.get(c, 0)} for c in base_top if c not in top],
            }
        questions_out.append(row)
    for k in K_VALUES:
        rows = [r["settings"][str(k)] for r in questions_out]
        tot = {key: sum(r["composition"][key] for r in rows) for key in ("both", "vector_only", "keyword_only")}
        summary[k]["top10_composition_total"] = {**tot, "both_ratio_macro": sum(r["composition"]["both_ratio"] for r in rows) / n,
                                                  "questions_with_single_list_chunk": sum(1 for r in rows if r["composition"]["both"] < 10)}
        ent = [e for r in rows for e in r["entered_vs_k60"]]
        lft = [e for r in rows for e in r["left_vs_k60"]]
        summary[k]["gt_membership_vs_k60"] = {
            "gt2_entered": sum(1 for e in ent if e["relevance"] == 2), "gt2_left": sum(1 for e in lft if e["relevance"] == 2),
            "gt1_entered": sum(1 for e in ent if e["relevance"] == 1), "gt1_left": sum(1 for e in lft if e["relevance"] == 1),
            "nongt_entered": sum(1 for e in ent if e["relevance"] == 0),
            "questions_top10_changed": sum(1 for r in rows if r["entered_vs_k60"])}
        # 구성 비율이 k=60 과 달라진 질문에서 성능이 어떻게 달랐는지 (관찰용, 인과 아님)
        ch = [(r, r["composition"]["both_ratio"] - questions_out[i]["settings"][str(BASE_K)]["composition"]["both_ratio"])
              for i, r in enumerate(rows)]
        ch = [(r, d) for r, d in ch if abs(d) > EPS]
        summary[k]["both_ratio_change_vs_ndcg"] = {
            "n_questions_ratio_changed": len(ch),
            "mean_ndcg10_delta_where_changed": (sum(r["ndcg10_delta"] for r, _ in ch) / len(ch)) if ch else None,
            "ratio_down": counts([r["ndcg10_delta"] for r, d in ch if d < 0]),
            "ratio_up": counts([r["ndcg10_delta"] for r, d in ch if d > 0])}

    focus = {}
    for qid in FOCUS:
        rec = records[qid]
        vr = {c["chunk_id"]: c["rank"] for c in rec["vector"]["candidates"]}
        kr = {c["chunk_id"]: c["rank"] for c in rec["keyword"]["candidates"]}
        gt = qrels[qid]
        focus[qid] = {
            "gt_chunks": [{"chunk_id": c, "relevance": gt[c], "vector_rank": vr.get(c), "keyword_rank": kr.get(c),
                           "rrf_rank": {str(k): (ranks[k][qid].index(c) + 1 if c in ranks[k][qid] else None) for k in K_VALUES}}
                          for c in sorted(gt, key=lambda c: (-gt[c], c))],
            "metrics": {str(k): per_q[k][qid] for k in K_VALUES},
            "composition": {str(k): composition(rec, ranks[k][qid][:10]) for k in K_VALUES}}

    args.output_dir.mkdir(parents=True)
    here = Path(__file__).parent
    meta = {
        "purpose": "RRF k offline comparison. Saved candidates and GT only; no DB/embedding/LLM calls.",
        "git_head": RD.git_head(),
        "git_note": "working tree contains uncommitted code; hashes below",
        "code_sha256": {f: RD.sha256_file(here / f) for f in ("rrf_offline.py", "rrf_k_experiment.py", "rrf_weight_experiment.py", "retrieval_eval.py", "retrieval_diagnostics.py")},
        "fixed": {"w_vector": 1.0, "w_keyword": 1.0, "depth": RO.DEFAULT_DEPTH, "top_k": RO.TOP_K, "tie_break": "(-score, filename, chunk_index, chunk_id)", "n_questions": n},
        "k_values": K_VALUES, "baseline_k": BASE_K,
        "precheck": {"k60_top10_identical": f"{ver['n_top10_identical']}/{ver['n_questions']}", "macro_max_abs_diff": ver["macro_max_abs_diff"]},
        "inputs": {**{f"diagnostics_{i}": {"path": str(p), "sha256": RD.sha256_file(p)} for i, p in enumerate(args.diagnostics)},
                   "questions": {"path": str(args.questions), "sha256": RD.sha256_file(args.questions)},
                   "baseline_result": {"path": str(args.baseline_result), "sha256": RD.sha256_file(args.baseline_result)},
                   "sort_keys": {"path": str(args.sort_keys), "sha256": RD.sha256_file(args.sort_keys)}},
        "command": "python rrf_k_experiment.py " + " ".join(sys.argv[1:]),
    }
    RD.write_new_json(args.output_dir / "k_metrics.json", {"meta": meta, "summary": {str(k): v for k, v in summary.items()}})
    RD.write_new_json(args.output_dir / "per_question_comparison.json", {"questions": questions_out})
    RD.write_new_json(args.output_dir / "q009_q029_detail.json", focus)
    for k in K_VALUES:
        m, d = summary[k]["macro"], summary[k]["macro_delta_vs_k60"]
        print(f"k={k:<3d} " + " ".join(f"{m[x]:.4f}({d[x]:+.4f})" for x in RO.METRIC_KEYS), summary[k]["ndcg10_vs_k60_questions"], summary[k]["top10_composition_total"])
    print("저장:", args.output_dir)


if __name__ == "__main__":
    main()
