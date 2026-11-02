"""저장된 진단 JSON 의 Vector·Keyword 후보 순위만으로 RRF 를 오프라인에서 다시 계산하고 기존 결과와 비교한다.

DB·임베딩·LLM 을 호출하지 않는다 (입력은 모두 JSON 파일). 서비스 검색 함수(search)도 부르지 않는다.
fuse() 는 services/vector_store.py 의 RRF 와 같은 계산 순서(Vector 항 → Keyword 항, 0.0 에서 시작)와 같은 동점 규칙
(-점수, filename, chunk_index, chunk_id)을 쓴다. 기본값(k=60, 후보 깊이 30, 가중치 1.0/1.0)이면 현행 Hybrid 와 같아야 하며,
`verify` 가 그것을 30문항에서 확인한다. k·깊이·가중치 인자는 이후 오프라인 실험에서 재사용하기 위한 것이다.

사용 (현행 설정 재현 검증):
  python rrf_offline.py --diagnostics diagA.json diagB.json --questions questions_v2_eval.json \
      --baseline-result retrieval_eval_result.json --sort-keys chunk_sort_keys.json --output verify_result.json
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import retrieval_diagnostics as RD
from retrieval_eval import compute_metrics  # 지표 계산은 기존 평가 코드를 그대로 쓴다

DEFAULT_K = 60
DEFAULT_DEPTH = 30
TOP_K = 10
METRIC_KEYS = ("recall@5", "recall@10", "rr", "ndcg@5", "ndcg@10")


# ── 입력 ────────────────────────────────────────────────────────────

def load_sort_keys(path) -> dict[str, tuple[str, int]]:
    """chunk_id → (filename, chunk_index). 동점 정렬에만 쓰는 값이다 (본문 없음)."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return {c["chunk_id"]: (c["filename"], c["chunk_index"]) for c in doc["chunks"]}


def merge_diagnostics(paths) -> dict[str, dict]:
    """여러 진단 JSON 을 질문 id 기준으로 합친다. 서로 결합할 수 없으면 ValueError.

    조건: 모두 completed, 질문·GT 스냅샷 해시와 검색 파라미터가 같고, 질문 id 가 겹치지 않으며, 모든 질문 기록이 ok 이고 검증 문제가 없다."""
    docs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    if not docs:
        raise ValueError("진단 JSON 이 없습니다")
    ref = docs[0]
    for p, d in zip(paths, docs):
        if d.get("run_status") != "completed":
            raise ValueError(f"{p}: run_status={d.get('run_status')} (completed 아님)")
        for name in ("questions", "gt_snapshot"):
            if d["inputs"][name]["sha256"] != ref["inputs"][name]["sha256"]:
                raise ValueError(f"{p}: 입력 {name} 해시가 다른 진단 파일과 다름")
        if d["search_params"] != ref["search_params"]:
            raise ValueError(f"{p}: 검색 파라미터가 다른 진단 파일과 다름")
        bad = {i: v for i, v in d.get("validation", {}).items() if v}
        if bad:
            raise ValueError(f"{p}: 검증 문제 있음 {bad}")
    merged: dict[str, dict] = {}
    for p, d in zip(paths, docs):
        for rec in d["questions"]:
            if rec.get("status") != "ok":
                raise ValueError(f"{p}: {rec.get('id')} 기록 상태가 ok 가 아님")
            if rec["id"] in merged:
                raise ValueError(f"질문 {rec['id']} 가 여러 진단 파일에 중복됨")
            merged[rec["id"]] = rec
    return merged


# ── RRF 재계산 ──────────────────────────────────────────────────────

def fuse(vector_ids: list[str], keyword_ids: list[str], sort_keys: dict, *,
         k: int = DEFAULT_K, w_vector: float = 1.0, w_keyword: float = 1.0,
         depth: int | None = DEFAULT_DEPTH) -> list[tuple[str, float]]:
    """순위 목록(앞이 1위)으로 RRF 를 계산해 [(chunk_id, 점수)] 를 점수 내림차순으로 돌려준다.

    depth 는 각 목록에서 쓸 앞쪽 후보 수 (None 이면 전부). 점수는 정규화 전 값이다."""
    vec = {cid: r for r, cid in enumerate(vector_ids[:depth], 1)}
    kw = {cid: r for r, cid in enumerate(keyword_ids[:depth], 1)}
    scored = []
    for cid in set(vec) | set(kw):
        rrf = 0.0
        if cid in vec:
            rrf += w_vector / (k + vec[cid])
        if cid in kw:
            rrf += w_keyword / (k + kw[cid])
        scored.append((rrf, cid))
    try:
        scored.sort(key=lambda x: (-x[0], sort_keys[x[1]][0], sort_keys[x[1]][1], x[1]))
    except KeyError as e:
        raise KeyError(f"동점 정렬 키가 없는 chunk_id: {e}") from None
    return [(cid, s) for s, cid in scored]


def recompute_question(rec: dict, sort_keys: dict, **params) -> list[tuple[str, float]]:
    return fuse([c["chunk_id"] for c in rec["vector"]["candidates"]],
                [c["chunk_id"] for c in rec["keyword"]["candidates"]], sort_keys, **params)


# ── 비교 ────────────────────────────────────────────────────────────

def first_diff(expected: list[str], actual: list[str]) -> dict | None:
    """두 순위 목록이 다르면 처음 달라지는 위치를 돌려준다 (같으면 None)."""
    for i in range(max(len(expected), len(actual))):
        e = expected[i] if i < len(expected) else None
        a = actual[i] if i < len(actual) else None
        if e != a:
            return {"rank": i + 1, "expected": e, "offline": a}
    return None


def verify(records: dict[str, dict], questions: list[dict], baseline: dict, sort_keys: dict) -> dict:
    """현행 설정(k=60, 깊이 30, 가중치 1.0/1.0)으로 다시 계산한 Hybrid 를 세 가지 기준과 비교한다.

    ① 진단 JSON 이 기록한 RRF 전체 순서·점수·Top-10, ② 기존 Baseline Hybrid Top-10, ③ 기존 Baseline 지표."""
    base = {q["id"]: q for q in baseline["questions"]}
    per_q, mismatches = [], []
    for q in questions:
        qid = q["id"]
        rec, bq = records[qid], base[qid]
        qrels = {c["chunk_id"]: c["relevance"] for c in q["relevant_chunks"]}
        fused = recompute_question(rec, sort_keys)
        ids = [cid for cid, _ in fused]
        top10 = ids[:TOP_K]
        diag_all = [r["chunk_id"] for r in rec["rrf"]["results"]]
        diag_scores = {r["chunk_id"]: r["rrf_score"] for r in rec["rrf"]["results"]}
        checks = {
            "diag_rrf_full_order": first_diff(diag_all, ids),
            "diag_rrf_scores": next(({"chunk_id": cid, "expected": diag_scores.get(cid), "offline": s}
                                     for cid, s in fused if diag_scores.get(cid) != s), None),
            "diag_hybrid_top10": first_diff(rec["returned"]["hybrid_top_k"], top10),
            "baseline_hybrid_top10": first_diff(bq["ranking_top10"]["hybrid"], top10),
            # 참고: 이번 진단 실행의 Vector 후보 Top-10 이 Baseline Vector-only 와 같은지 (입력 데이터 일치 확인)
            "baseline_vector_top10_vs_diag_vector": first_diff(
                bq["ranking_top10"]["vector"], [c["chunk_id"] for c in rec["vector"]["candidates"]][:TOP_K]),
        }
        metrics = compute_metrics(top10, qrels)
        metric_diff = {key: metrics[key] - bq["metrics"]["hybrid"][key] for key in METRIC_KEYS}
        checks["baseline_metrics"] = (None if all(metrics[key] == bq["metrics"]["hybrid"][key] for key in METRIC_KEYS)
                                      else {"offline": metrics, "baseline": bq["metrics"]["hybrid"]})
        for name, diff in checks.items():
            if diff is not None:
                mismatches.append({"id": qid, "check": name, "detail": diff})
        per_q.append({"id": qid, "n_candidates": len(ids), "offline_top10": top10, "metrics": metrics,
                      "max_abs_metric_diff": max(abs(v) for v in metric_diff.values()),
                      "ok": all(v is None for v in checks.values())})
    n = len(questions)
    # 기존 평가 코드와 같은 방식(내장 sum / 개수)으로 평균을 낸다
    macro = {key: sum(p["metrics"][key] for p in per_q) / n for key in METRIC_KEYS}
    macro_diff = {key: macro[key] - baseline["macro_average"]["hybrid"][key] for key in METRIC_KEYS}
    return {
        "settings": {"k": DEFAULT_K, "depth": DEFAULT_DEPTH, "w_vector": 1.0, "w_keyword": 1.0, "top_k": TOP_K,
                     "tie_break": "(-score, filename, chunk_index, chunk_id)"},
        "n_questions": n,
        "n_top10_identical": sum(1 for p in per_q if p["ok"]),
        "all_identical": not mismatches,
        "macro_offline": macro,
        "macro_baseline": baseline["macro_average"]["hybrid"],
        "macro_max_abs_diff": max(abs(v) for v in macro_diff.values()),
        "mismatches": mismatches,
        "questions": per_q,
    }


def main():
    ap = argparse.ArgumentParser(description="저장된 진단 JSON 으로 현행 RRF 를 오프라인 재현하고 Baseline 과 비교 (DB·API 호출 없음)")
    ap.add_argument("--diagnostics", nargs="+", required=True, type=Path, help="진단 JSON (여러 개면 질문을 합침)")
    ap.add_argument("--questions", required=True, type=Path, help="평가 질문·GT JSON (Baseline 입력)")
    ap.add_argument("--baseline-result", required=True, type=Path, help="기존 Baseline retrieval_eval_result.json")
    ap.add_argument("--sort-keys", required=True, type=Path, help="chunk_id/filename/chunk_index JSON")
    ap.add_argument("--output", type=Path, help="검증 결과를 저장할 새 JSON 경로 (이미 있으면 거부)")
    args = ap.parse_args()

    records = merge_diagnostics(args.diagnostics)
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    missing = [q["id"] for q in questions if q["id"] not in records]
    extra = [i for i in records if i not in {q["id"] for q in questions}]
    if missing or extra:
        print(f"진단 데이터와 질문 목록이 맞지 않습니다. 누락 {missing} / 불필요 {extra}")
        sys.exit(2)
    baseline = json.loads(args.baseline_result.read_text(encoding="utf-8"))
    result = verify(records, questions, baseline, load_sort_keys(args.sort_keys))
    result["inputs"] = {name: {"path": str(p), "sha256": RD.sha256_file(p)} for name, p in
                        [(f"diagnostics_{i}", p) for i, p in enumerate(args.diagnostics)] +
                        [("questions", args.questions), ("baseline_result", args.baseline_result),
                         ("sort_keys", args.sort_keys)]}

    print(f"오프라인 RRF 재현 | 질문 {result['n_questions']}개 | k=60, 깊이 30, 가중치 1.0/1.0")
    print(f"Top-10 완전 일치(진단·Baseline·지표 모두): {result['n_top10_identical']}/{result['n_questions']}")
    print(f"macro 지표 최대 차이: {result['macro_max_abs_diff']:.3e}")
    for m in result["mismatches"]:
        print("불일치:", json.dumps(m, ensure_ascii=False))
    if args.output:
        RD.write_new_json(args.output, result)
        print(f"저장: {args.output}")
    sys.exit(0 if result["all_identical"] else 1)


if __name__ == "__main__":
    main()
