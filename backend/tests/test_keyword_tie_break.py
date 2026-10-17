"""
Keyword Search(ts_rank) 동점 정렬 회귀 테스트

search() 가 실제로 실행하는 키워드 SQL 을 가로채서(읽기 전용 SELECT) 로컬 Postgres 의 기존 데이터에
다시 실행한다. DB 에 쓰지 않고 외부 API 도 호출하지 않는다. DB 가 없거나 비어 있으면 건너뛴다.

실행 (backend 폴더에서):
  source venv/bin/activate
  python -m unittest discover -s tests -v

검증 내용
- 같은 질의를 반복해도, LIMIT 이 달라도(21/30/전체), 입력 행 순서가 달라져도 결과 순서가 같다
- 정렬 기준은 ts_rank 내림차순 → filename → chunk_index → chunk_id 이다
- 매칭 결과와 ts_rank 점수는 수정 전 SQL(ORDER BY score DESC 만 사용)과 같다
"""

import json
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import services.vector_store as vs  # noqa: E402
from services.db import get_conn  # noqa: E402

# 수정 전 키워드 SQL (보조 정렬 키 없음) — 점수/매칭 결과 비교 기준
OLD_KEYWORD_SQL = """
    SELECT chunk_id, doc_id, filename, file_type, uploaded_at,
           page, chunk_index, total_chunks, content,
           ts_rank(content_tsv, to_tsquery('simple', %s)) AS score
    FROM document_chunks
    WHERE content_tsv @@ to_tsquery('simple', %s)
    ORDER BY score DESC
    LIMIT %s
"""

# 평가 질문 5개의 저장된 rewritten_query + 동점 그룹이 큰 단일 용어
QUERY_TEXTS = [q["rewritten_query"] for q in
               json.loads((BACKEND_DIR / "eval" / "questions.json").read_text(encoding="utf-8"))]
QUERY_TEXTS += ["정의", "에이전트"]

# 같은 데이터를 다른 물리 순서로 읽는 상황을 모사 (서브쿼리 ORDER BY 로 입력 행 순서를 바꿈)
INPUT_ORDERS = ["id DESC", "md5(chunk_id || 'a')", "md5(chunk_id || 'b')", "md5(chunk_id || 'c')"]
FULL = 1000

CASES = []  # (words, 실제 코드의 키워드 SQL)


def _query(sql, params=None):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


class _RecordingCursor:
    def __init__(self, real, calls):
        self._real, self._calls = real, calls

    def execute(self, sql, params=None):
        self._calls.append((sql, params))
        return self._real.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._real, name)


class _RecordingConn:
    def __init__(self, real, calls):
        self._real, self._calls = real, calls

    def cursor(self):
        return _RecordingCursor(self._real.cursor(), self._calls)


def _capture_keyword_sql(embedding, query_text):
    """search() 를 실제로 한 번 실행해 키워드 SQL 과 파라미터를 가로챈다."""
    calls, real_get_conn = [], vs.get_conn

    @contextmanager
    def recording_get_conn():
        with real_get_conn() as conn:
            yield _RecordingConn(conn, calls)

    with mock.patch.object(vs, "get_conn", recording_get_conn):
        vs.search(embedding, query_text=query_text, top_k=10, mode="hybrid")
    keyword = [c for c in calls if "ts_rank" in c[0]]
    return keyword[0] if keyword else None


def _run(sql, words, limit, input_order=None):
    if input_order:
        assert "FROM document_chunks" in sql
        sql = sql.replace("FROM document_chunks",
                          f"FROM (SELECT * FROM document_chunks ORDER BY {input_order}) document_chunks", 1)
    return _query(sql, (words, words, limit))


def _ids(rows):
    return [r["chunk_id"] for r in rows]


def setUpModule():
    try:
        rows = _query("SELECT embedding FROM document_chunks ORDER BY id LIMIT 1")
    except Exception as e:  # DB 미실행 등
        raise unittest.SkipTest(f"로컬 Postgres 를 사용할 수 없어 건너뜀: {e}")
    if not rows:
        raise unittest.SkipTest("document_chunks 가 비어 있어 건너뜀")
    for text in QUERY_TEXTS:
        captured = _capture_keyword_sql(rows[0]["embedding"], text)
        if captured:
            CASES.append((captured[1][0], captured[0]))


class KeywordTieBreakTest(unittest.TestCase):
    def test_data_has_ts_rank_ties(self):
        """전제 조건: 기존 데이터의 상위 30위 안에 ts_rank 동점이 있어야 아래 테스트가 의미가 있다."""
        tied = 0
        for words, sql in CASES:
            scores = [r["score"] for r in _run(sql, words, 30)]
            tied += len(scores) != len(set(scores))
        self.assertGreater(tied, 0)

    def test_repeated_runs_are_identical(self):
        for words, sql in CASES:
            first = _ids(_run(sql, words, 30))
            for _ in range(4):
                self.assertEqual(_ids(_run(sql, words, 30)), first, words)

    def test_limit_results_are_prefixes_of_full_ordering(self):
        for words, sql in CASES:
            full = _ids(_run(sql, words, FULL))
            for limit in (21, 30):
                self.assertEqual(_ids(_run(sql, words, limit)), full[:limit], f"{words} LIMIT {limit}")

    def test_input_row_order_does_not_change_result(self):
        for words, sql in CASES:
            for limit in (21, 30, FULL):
                base = _ids(_run(sql, words, limit))
                for order in INPUT_ORDERS:
                    self.assertEqual(_ids(_run(sql, words, limit, order)), base,
                                     f"{words} LIMIT {limit} 입력순서={order}")

    def test_order_is_score_desc_then_filename_chunk_index_chunk_id(self):
        for words, sql in CASES:
            rows = _run(sql, words, FULL)
            keys = [(-r["score"], r["filename"], r["chunk_index"], r["chunk_id"]) for r in rows]
            self.assertEqual(keys, sorted(keys), words)

    def test_scores_and_matches_unchanged_from_old_sql(self):
        for words, sql in CASES:
            new = _run(sql, words, FULL)
            old = _run(OLD_KEYWORD_SQL, words, FULL)
            self.assertEqual({r["chunk_id"]: r["score"] for r in new},
                             {r["chunk_id"]: r["score"] for r in old}, words)
            self.assertEqual([r["score"] for r in new], [r["score"] for r in old], words)  # 점수열(내림차순)도 동일


if __name__ == "__main__":
    unittest.main()
