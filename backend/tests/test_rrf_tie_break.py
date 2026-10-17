"""
Hybrid 검색 RRF 동점 정렬 회귀 테스트

DB·외부 API 없이 실행한다 (vector_store.get_conn 을 가짜 커서로 대체).

실행 (backend 폴더에서):
  source venv/bin/activate
  python -m unittest discover -s tests -v

검증 내용
- RRF 점수와 0~1 정규화 값은 기존 공식 그대로다 (테스트 안의 독립 계산 + 리터럴 값과 비교)
- 점수가 같은 청크는 (filename, chunk_index, chunk_id) 순으로 고정된다
- PYTHONHASHSEED 가 달라도 결과 순서와 Top-K 구성이 같다 (서브프로세스로 확인)
- 동점이 없는 결과의 순위, 키워드 없음/키워드 오류 시 벡터만 쓰는 동작은 그대로다
"""

import json
import os
import subprocess
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import services.vector_store as vs  # noqa: E402

RRF_K = 60
MAX_RRF = 2 / (RRF_K + 1)


# ── 가짜 DB ─────────────────────────────────────────────────────────

class _FakeCursor:
    def __init__(self, vector_rows, keyword_rows, keyword_error):
        self._vector, self._keyword, self._keyword_error = vector_rows, keyword_rows, keyword_error
        self._result = []

    def execute(self, sql, params=None):
        is_keyword = "ts_rank" in sql
        if is_keyword and self._keyword_error:
            raise RuntimeError("syntax error in tsquery")
        source = self._keyword if is_keyword else self._vector
        self._result = [dict(r) for r in source[: params[-1]]]  # 마지막 파라미터 = LIMIT(top_k*3)

    def fetchall(self):
        return self._result


class _FakeConn:
    def __init__(self, *args):
        self._args = args

    def cursor(self):
        return _FakeCursor(*self._args)


def _row(doc, filename, idx):
    return {"chunk_id": f"{doc}_{idx}", "doc_id": doc, "filename": filename, "file_type": "pdf",
            "uploaded_at": "2026-01-01", "page": 1, "chunk_index": idx, "total_chunks": 99,
            "content": f"{filename}#{idx}", "score": 0.0}


def _hybrid(vector_rows, keyword_rows, top_k, query_text="alpha beta", keyword_error=False):
    @contextmanager
    def fake_get_conn():
        yield _FakeConn(vector_rows, keyword_rows, keyword_error)

    with mock.patch.object(vs, "get_conn", fake_get_conn):
        return vs.search([0.0, 0.0, 1.0], query_text=query_text, top_k=top_k,
                         mode="hybrid", include_chunk_id=True)


def rrf_norm(*ranks):
    """기존 공식의 독립 구현: 각 목록에서의 순위 → 정규화 RRF 점수 (소수 3자리)"""
    return round(min(sum(1 / (RRF_K + r) for r in ranks) / MAX_RRF, 1.0), 3)


# ── 동점이 많이 생기는 시나리오 ──────────────────────────────────────
# 벡터 순위:   a b c d e f g h
# 키워드 순위: x e y z b w u t
#   - (a,x) (c,y) (d,z) (f,w) (g,u) (h,t): 한쪽 목록에서만 r위 → 같은 점수
#   - (b,e): 벡터 2위+키워드 5위 vs 벡터 5위+키워드 2위 → 같은 점수
#   - a 와 x 는 같은 파일이고 chunk_id 문자열은 "_10" < "_2" 지만 chunk_index 는 2 < 10
A = _row("d1", "n.pdf", 10)
X = _row("d1", "n.pdf", 2)
B, E = _row("d2", "b.pdf", 1), _row("d3", "e.pdf", 1)
C, Y = _row("d4", "c.pdf", 3), _row("d5", "y.pdf", 3)
D, Z = _row("d6", "d.pdf", 4), _row("d7", "z.pdf", 4)
F, W = _row("d8", "f.pdf", 6), _row("d9", "w.pdf", 6)
G, U = _row("d10", "g.pdf", 7), _row("d11", "u.pdf", 7)
H, T = _row("d12", "h.pdf", 8), _row("d13", "t.pdf", 8)

TIE_VECTOR = [A, B, C, D, E, F, G, H]
TIE_KEYWORD = [X, E, Y, Z, B, W, U, T]

# 기대 순서: 점수 내림차순, 동점은 (filename, chunk_index, chunk_id)
TIE_EXPECTED = [B, E, X, A, C, Y, D, Z, F, W, G, U, H, T]
TIE_RANKS = {  # 청크: (벡터 순위, 키워드 순위) — 없는 쪽은 생략
    "a": (A, (1,)), "b": (B, (2, 5)), "c": (C, (3,)), "d": (D, (4,)), "e": (E, (5, 2)),
    "f": (F, (6,)), "g": (G, (7,)), "h": (H, (8,)),
    "x": (X, (1,)), "y": (Y, (3,)), "z": (Z, (4,)), "w": (W, (6,)), "u": (U, (7,)), "t": (T, (8,)),
}
EXPECTED_SCORE = {r["chunk_id"]: rrf_norm(*ranks) for r, ranks in TIE_RANKS.values()}


def _ids(results):
    return [r["chunk_id"] for r in results]


def _tie_dump():
    return {f"top{k}": [[r["chunk_id"], r["score"]] for r in _hybrid(TIE_VECTOR, TIE_KEYWORD, k)]
            for k in (4, 7, 14)}


class RrfTieBreakTest(unittest.TestCase):
    def test_tie_scenario_really_has_ties(self):
        scores = [EXPECTED_SCORE[r["chunk_id"]] for r in TIE_EXPECTED]
        self.assertEqual(len(scores) - len(set(scores)), 7)  # 7개 동점 쌍

    def test_tied_chunks_ordered_by_filename_then_numeric_chunk_index(self):
        got = _hybrid(TIE_VECTOR, TIE_KEYWORD, 14)
        self.assertEqual(_ids(got), _ids(TIE_EXPECTED))
        # "_10" 이 문자열로는 "_2" 보다 앞서지만 chunk_index 숫자 순서(2 → 10)를 따라야 한다
        self.assertLess(_ids(got).index(X["chunk_id"]), _ids(got).index(A["chunk_id"]))

    def test_top_k_boundary_tie_is_resolved_deterministically(self):
        # top_k=7 경계에서 (d, z) 동점 → d 만 포함
        self.assertEqual(_ids(_hybrid(TIE_VECTOR, TIE_KEYWORD, 7)), _ids(TIE_EXPECTED[:7]))
        self.assertNotIn(Z["chunk_id"], _ids(_hybrid(TIE_VECTOR, TIE_KEYWORD, 7)))

    def test_rrf_scores_unchanged(self):
        for r in _hybrid(TIE_VECTOR, TIE_KEYWORD, 14):
            self.assertEqual(r["score"], EXPECTED_SCORE[r["chunk_id"]], r["chunk_id"])
        by_id = {r["chunk_id"]: r["score"] for r in _hybrid(TIE_VECTOR, TIE_KEYWORD, 14)}
        self.assertEqual(by_id[A["chunk_id"]], 0.5)       # 한쪽 목록 1위만
        self.assertEqual(by_id[B["chunk_id"]], 0.961)     # 벡터 2위 + 키워드 5위

    def test_result_is_identical_across_hash_seeds(self):
        runs = {}
        for seed in range(6):
            env = dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONDONTWRITEBYTECODE="1")
            proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--dump"],
                                  cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            runs[seed] = json.loads(proc.stdout.strip().splitlines()[-1])
        first = runs[0]
        for seed, dump in runs.items():
            self.assertEqual(dump, first, f"PYTHONHASHSEED={seed} 결과가 seed=0 과 다름")
        self.assertEqual([c for c, _ in first["top7"]], _ids(TIE_EXPECTED[:7]))


class RrfNoTieTest(unittest.TestCase):
    # 벡터: p q r s / 키워드: q t p → 모든 RRF 점수가 서로 다름
    P, Q, R, S, T_ = (_row("e1", "p.pdf", 1), _row("e2", "q.pdf", 1), _row("e3", "r.pdf", 1),
                      _row("e4", "s.pdf", 1), _row("e5", "t.pdf", 1))

    def test_order_and_scores_without_ties(self):
        got = _hybrid([self.P, self.Q, self.R, self.S], [self.Q, self.T_, self.P], 5)
        self.assertEqual(_ids(got), _ids([self.Q, self.P, self.T_, self.R, self.S]))
        self.assertEqual([r["score"] for r in got],
                         [rrf_norm(2, 1), rrf_norm(1, 3), rrf_norm(2), rrf_norm(3), rrf_norm(4)])
        self.assertEqual([got[0]["score"], got[1]["score"]], [0.992, 0.984])  # 리터럴 고정

    def test_first_in_both_lists_is_one(self):
        m = _row("f1", "m.pdf", 1)
        got = _hybrid([m, _row("f2", "n.pdf", 1)], [m, _row("f3", "o.pdf", 1)], 3)
        self.assertEqual(got[0]["chunk_id"], m["chunk_id"])
        self.assertEqual(got[0]["score"], 1.0)

    def test_no_duplicate_chunk_ids(self):
        got = _hybrid(TIE_VECTOR, TIE_KEYWORD, 14)
        self.assertEqual(len(_ids(got)), len(set(_ids(got))))


class VectorOnlyFallbackTest(unittest.TestCase):
    ROWS = [_row("g1", "a.pdf", 1), _row("g2", "b.pdf", 1), _row("g3", "c.pdf", 1)]

    def test_no_keyword_text_uses_vector_only(self):
        got = _hybrid(self.ROWS, [], 3, query_text="")
        self.assertEqual(_ids(got), _ids(self.ROWS))
        self.assertEqual([r["score"] for r in got], [0.5, 0.492, 0.484])

    def test_keyword_query_error_falls_back_to_vector_only(self):
        got = _hybrid(self.ROWS, [_row("g9", "z.pdf", 9)], 3, keyword_error=True)
        self.assertEqual(_ids(got), _ids(self.ROWS))
        self.assertEqual([r["score"] for r in got], [0.5, 0.492, 0.484])


if __name__ == "__main__":
    if "--dump" in sys.argv:
        print(json.dumps(_tie_dump()))
    else:
        unittest.main()
