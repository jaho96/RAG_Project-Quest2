"""rrf_offline.py 테스트: DB·API 없이 실행한다.

- fuse() 가 vector_store 의 RRF 와 같은 점수·동점 규칙을 쓰는지 (독립 계산과 비교)
- 진단 JSON 결합 검증이 잘못된 입력을 거부하는지
- 불일치가 질문 id·순위·청크 id 로 보고되는지
- 환경 변수 RAG_EVAL_RESULTS_DIR(외부 실험 결과 폴더)가 설정되면 30/30 재현을 확인한다 (미설정이면 건너뜀, 경로가 틀리면 실패)
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import rrf_offline as RO

SORT_KEYS = {
    "a_0": ("a.pdf", 0), "a_1": ("a.pdf", 1), "b_0": ("b.pdf", 0), "c_0": ("c.pdf", 0), "d_0": ("d.pdf", 0),
}


def independent_rrf(vec, kw, k=60):
    """vector_store.search 의 계산을 따로 옮겨 쓴 기준 구현"""
    ranks = {}
    for lst, name in ((vec, "v"), (kw, "k")):
        for r, cid in enumerate(lst, 1):
            ranks.setdefault(cid, {})[name] = r
    out = {}
    for cid, rk in ranks.items():
        s = 0.0
        if "v" in rk:
            s += 1 / (k + rk["v"])
        if "k" in rk:
            s += 1 / (k + rk["k"])
        out[cid] = s
    return out


class FuseTests(unittest.TestCase):
    def test_scores_match_independent_formula(self):
        vec, kw = ["a_0", "b_0", "c_0"], ["b_0", "d_0", "a_0"]
        fused = RO.fuse(vec, kw, SORT_KEYS)
        want = independent_rrf(vec, kw)
        self.assertEqual({c: s for c, s in fused}, want)
        self.assertEqual([c for c, _ in fused][0], "b_0")  # 1/62 + 1/61 이 가장 큼

    def test_intersection_beats_single_list_leader(self):
        vec = ["a_0"] + [f"x{i}" for i in range(28)] + ["b_0"]
        kw = [f"y{i}" for i in range(29)] + ["b_0"]
        keys = {**SORT_KEYS, **{f"x{i}": ("x.pdf", i) for i in range(28)}, **{f"y{i}": ("y.pdf", i) for i in range(29)}}
        order = [c for c, _ in RO.fuse(vec, kw, keys)]
        self.assertEqual(order[0], "b_0")  # 양쪽 30위 합(0.0222)이 한쪽 1위(0.0164)보다 크다

    def test_tie_break_filename_chunk_index_chunk_id(self):
        # 같은 점수: 서로 다른 목록의 같은 순위
        fused = RO.fuse(["c_0", "a_1"], ["b_0", "a_0"], SORT_KEYS)
        ids = [c for c, _ in fused]
        scores = dict(fused)
        self.assertEqual(scores["c_0"], scores["b_0"])
        self.assertLess(ids.index("b_0"), ids.index("c_0"))  # b.pdf < c.pdf
        self.assertEqual(scores["a_1"], scores["a_0"])
        self.assertLess(ids.index("a_0"), ids.index("a_1"))  # 같은 파일은 chunk_index 순

    def test_missing_sort_key_is_reported(self):
        with self.assertRaises(KeyError):
            RO.fuse(["zzz_0"], ["a_0"], SORT_KEYS)

    def test_depth_truncates_candidates(self):
        fused = RO.fuse(["a_0", "b_0", "c_0"], [], SORT_KEYS, depth=2)
        self.assertEqual([c for c, _ in fused], ["a_0", "b_0"])

    def test_weights_default_equal_unweighted_and_change_order_when_set(self):
        vec, kw = ["a_0", "b_0"], ["b_0", "c_0"]
        self.assertEqual(RO.fuse(vec, kw, SORT_KEYS), RO.fuse(vec, kw, SORT_KEYS, w_vector=1.0, w_keyword=1.0))
        weighted = RO.fuse(["a_0"], ["c_0"], SORT_KEYS, w_vector=0.5, w_keyword=1.0)
        self.assertEqual(weighted[0][0], "c_0")


def make_record(qid="q1", vec=("a_0", "b_0"), kw=("b_0", "c_0")):
    fused = RO.fuse(list(vec), list(kw), SORT_KEYS)
    return {
        "id": qid, "status": "ok",
        "vector": {"candidates": [{"rank": i, "chunk_id": c} for i, c in enumerate(vec, 1)]},
        "keyword": {"candidates": [{"rank": i, "chunk_id": c} for i, c in enumerate(kw, 1)]},
        "rrf": {"results": [{"rank": i, "chunk_id": c, "rrf_score": s} for i, (c, s) in enumerate(fused, 1)]},
        "returned": {"hybrid_top_k": [c for c, _ in fused][:10]},
    }


def make_doc(records, q_hash="h1", gt_hash="g1", status="completed", params=None):
    return {"run_status": status, "inputs": {"questions": {"sha256": q_hash}, "gt_snapshot": {"sha256": gt_hash}},
            "search_params": params or {"top_k": 10}, "questions": records, "validation": {r["id"]: [] for r in records}}


class MergeTests(unittest.TestCase):
    def write(self, tmp, name, doc):
        p = Path(tmp) / name
        p.write_text(json.dumps(doc), encoding="utf-8")
        return p

    def test_merge_ok_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.write(tmp, "a.json", make_doc([make_record("q1")]))
            b = self.write(tmp, "b.json", make_doc([make_record("q2")]))
            self.assertEqual(sorted(RO.merge_diagnostics([a, b])), ["q1", "q2"])

            dup = self.write(tmp, "dup.json", make_doc([make_record("q1")]))
            with self.assertRaises(ValueError):
                RO.merge_diagnostics([a, dup])
            other_hash = self.write(tmp, "h.json", make_doc([make_record("q3")], q_hash="other"))
            with self.assertRaises(ValueError):
                RO.merge_diagnostics([a, other_hash])
            other_params = self.write(tmp, "p.json", make_doc([make_record("q4")], params={"top_k": 5}))
            with self.assertRaises(ValueError):
                RO.merge_diagnostics([a, other_params])
            failed = self.write(tmp, "f.json", make_doc([make_record("q5")], status="failed"))
            with self.assertRaises(ValueError):
                RO.merge_diagnostics([a, failed])
            bad_val = make_doc([make_record("q6")])
            bad_val["validation"]["q6"] = ["문제"]
            with self.assertRaises(ValueError):
                RO.merge_diagnostics([a, self.write(tmp, "v.json", bad_val)])


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.rec = make_record("q1", ("a_0", "b_0", "c_0"), ("b_0", "d_0"))
        self.question = {"id": "q1", "relevant_chunks": [{"chunk_id": "b_0", "relevance": 2}, {"chunk_id": "c_0", "relevance": 1}]}
        top10 = self.rec["returned"]["hybrid_top_k"]
        from retrieval_eval import compute_metrics
        qrels = {"b_0": 2, "c_0": 1}
        self.baseline = {
            "questions": [{"id": "q1", "ranking_top10": {"hybrid": list(top10), "vector": ["a_0", "b_0", "c_0"]},
                           "metrics": {"hybrid": compute_metrics(top10, qrels), "vector": compute_metrics(["a_0", "b_0", "c_0"], qrels)}}],
            "macro_average": {"hybrid": compute_metrics(top10, qrels)},
        }

    def test_identical_passes(self):
        res = RO.verify({"q1": self.rec}, [self.question], self.baseline, SORT_KEYS)
        self.assertTrue(res["all_identical"], res["mismatches"])
        self.assertEqual(res["n_top10_identical"], 1)
        self.assertEqual(res["macro_max_abs_diff"], 0.0)

    def test_baseline_top10_mismatch_reports_id_rank_chunk(self):
        bad = copy.deepcopy(self.baseline)
        h = bad["questions"][0]["ranking_top10"]["hybrid"]
        h[0], h[1] = h[1], h[0]
        res = RO.verify({"q1": self.rec}, [self.question], bad, SORT_KEYS)
        self.assertFalse(res["all_identical"])
        m = [x for x in res["mismatches"] if x["check"] == "baseline_hybrid_top10"][0]
        self.assertEqual(m["id"], "q1")
        self.assertEqual(m["detail"]["rank"], 1)
        self.assertEqual({m["detail"]["expected"], m["detail"]["offline"]}, {h[0], h[1]})

    def test_metric_mismatch_detected(self):
        bad = copy.deepcopy(self.baseline)
        bad["questions"][0]["metrics"]["hybrid"]["ndcg@10"] += 0.01
        res = RO.verify({"q1": self.rec}, [self.question], bad, SORT_KEYS)
        self.assertTrue(any(x["check"] == "baseline_metrics" for x in res["mismatches"]))

    def test_diag_score_mismatch_detected(self):
        bad = copy.deepcopy(self.rec)
        bad["rrf"]["results"][0]["rrf_score"] += 1e-9
        res = RO.verify({"q1": bad}, [self.question], self.baseline, SORT_KEYS)
        self.assertTrue(any(x["check"] == "diag_rrf_scores" for x in res["mismatches"]))


# 외부(저장소 밖) 30문항 실험 결과 폴더. 환경 변수 RAG_EVAL_RESULTS_DIR 로 지정한다.
# 설정하지 않으면 이 테스트는 건너뛰고, 설정했는데 경로나 파일이 없으면 오류로 실패한다.
RESULTS_ENV = "RAG_EVAL_RESULTS_DIR"
_RESULTS_DIR = os.environ.get(RESULTS_ENV, "").strip()
_RESULTS = Path(_RESULTS_DIR) if _RESULTS_DIR else None
_REAL_REL = {
    "diag_a": ("2026-11-02-diag-q009-q029", "retrieval_diagnostics_v2.json"),
    "diag_b": ("2026-11-02-diag-28q-rrf-repro", "retrieval_diagnostics_28q.json"),
    "questions": ("2026-11-02-baseline-gtv2-provisional", "questions_v2_eval.json"),
    "baseline": ("2026-11-02-baseline-gtv2-provisional", "retrieval_eval_result.json"),
    "keys": ("2026-11-02-diag-28q-rrf-repro", "chunk_sort_keys.json"),
}
REAL = {name: _RESULTS.joinpath(*rel) for name, rel in _REAL_REL.items()} if _RESULTS else {}


@unittest.skipUnless(_RESULTS, f"{RESULTS_ENV} 가 설정되지 않아 외부 30문항 결과 의존 테스트를 건너뜀")
class RealDataTests(unittest.TestCase):
    def test_30_questions_reproduced(self):
        missing = [str(p) for p in REAL.values() if not p.exists()]
        if missing:
            self.fail(f"{RESULTS_ENV}={_RESULTS_DIR!r} 에서 필요한 파일을 찾지 못했습니다: {missing}")
        records = RO.merge_diagnostics([REAL["diag_a"], REAL["diag_b"]])
        questions = json.loads(REAL["questions"].read_text(encoding="utf-8"))
        baseline = json.loads(REAL["baseline"].read_text(encoding="utf-8"))
        res = RO.verify(records, questions, baseline, RO.load_sort_keys(REAL["keys"]))
        self.assertEqual(len(questions), 30)
        self.assertTrue(res["all_identical"], res["mismatches"][:3])
        self.assertEqual(res["n_top10_identical"], 30)


if __name__ == "__main__":
    unittest.main()
