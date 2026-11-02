"""검색 후보·RRF 진단 기능 테스트 (DB·외부 API 없이 실행)

vector_store.get_conn 을 가짜 커서로, retrieval_eval.embed_query 를 가짜 임베딩으로 대체한다.

실행 (backend 폴더에서):
  source venv/bin/activate
  python -m unittest tests.test_search_diagnostics -v

검증 내용
- diagnostics 를 주지 않으면 기존 동작 그대로, 주어도 반환값(순서·점수·메타데이터)이 같다
- Vector·Keyword 후보(top_k×3)의 순위·점수, RRF 점수·순위·Top-K 포함 여부가 독립 계산과 일치한다
- 키워드 분기 상태를 구분한다: ok / empty_result(정상 실행·결과 없음) / sql_error / empty_query / not_run
- 진단 JSON 이 직렬화·검증되고, 이미 있는 파일은 덮어쓰지 않으며, 본문·HyDE 원문·키를 담지 않는다
- retrieval_eval: 진단을 켜도 검색 호출·임베딩 횟수·순위·지표가 같고, 실패 시 실패 상태를 남긴다
"""

import contextlib
import inspect
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("OPENAI_API_KEY", "TEST-ONLY-NOT-A-REAL-KEY")  # 임베딩 클라이언트 import 용 (호출하지 않음)

import retrieval_diagnostics as RD  # noqa: E402
import retrieval_eval as RE  # noqa: E402
import services.vector_store as vs  # noqa: E402

RRF_K = 60
MAX_RRF = 2 / (RRF_K + 1)


# ── 가짜 DB ───────────────────────────────────────────────────────────

class _FakeCursor:
    def __init__(self, state):
        self.s = state
        self._result = []

    def execute(self, sql, params=None):
        is_keyword = "ts_rank" in sql
        self.s["executed"].append("keyword" if is_keyword else "vector")
        self.s["limits"].append(params[-1])
        if is_keyword and self.s["keyword_error"]:
            raise RuntimeError("syntax error in tsquery")
        source = self.s["keyword"] if is_keyword else self.s["vector"]
        self._result = [dict(r) for r in source[: params[-1]]]

    def fetchall(self):
        return self._result


class _FakeConn:
    def __init__(self, state):
        self.s = state

    def cursor(self):
        return _FakeCursor(self.s)


def _row(filename, idx, score=0.5, doc="d"):
    return {"chunk_id": f"{doc}_{filename}_{idx}", "doc_id": doc, "filename": filename, "file_type": "pdf",
            "uploaded_at": "2026-01-01", "page": 1, "chunk_index": idx, "total_chunks": 99,
            "content": f"{filename}#{idx}", "score": score}


def _rows(filename, n, start=0, base=0.9):
    return [_row(filename, start + i, round(base - 0.01 * i, 4)) for i in range(n)]


class _Env:
    """search() 호출 환경: 가짜 DB 상태를 만들고 호출 기록(실행한 SQL 종류, LIMIT)을 보관한다."""

    def __init__(self, vector, keyword, keyword_error=False):
        self.state = {"vector": vector, "keyword": keyword, "keyword_error": keyword_error,
                      "executed": [], "limits": []}

    def search(self, query_text="alpha beta", top_k=10, mode="hybrid", diagnostics=None, **kw):
        @contextmanager
        def fake_get_conn():
            yield _FakeConn(self.state)

        with mock.patch.object(vs, "get_conn", fake_get_conn):
            extra = {} if diagnostics is None else {"diagnostics": diagnostics}
            return vs.search([0.0, 0.0, 1.0], query_text=query_text, top_k=top_k, mode=mode,
                             include_chunk_id=True, **extra, **kw)


def _scenario():
    """벡터와 키워드가 일부 겹치고, 동점이 생기는 데이터 (A: 벡터 1위만, B: 키워드 1위만 → 동점)"""
    vec = _rows("a.pdf", 12) + _rows("c.pdf", 8, base=0.7)
    kw = [_row("b.pdf", 0, 3.1), _row("a.pdf", 3, 3.0), _row("a.pdf", 1, 2.9), _row("c.pdf", 2, 2.5),
          _row("z.pdf", 9, 2.0)] + _rows("c.pdf", 5, start=20, base=1.0)
    return vec, kw


# ── search() 진단 ─────────────────────────────────────────────────────

class SearchDiagnosticsTest(unittest.TestCase):
    def test_default_is_off(self):
        sig = inspect.signature(vs.search)
        self.assertIsNone(sig.parameters["diagnostics"].default)
        self.assertEqual(list(sig.parameters)[:5], ["query_embedding", "query_text", "top_k", "mode", "include_chunk_id"])

    def test_results_identical_with_and_without_diagnostics(self):
        vec, kw = _scenario()
        for mode in ("hybrid", "vector"):
            for top_k in (3, 7, 10):
                for kwerr in (False, True):
                    env1, env2 = _Env(vec, kw, kwerr), _Env(vec, kw, kwerr)
                    base = env1.search(top_k=top_k, mode=mode)
                    diag = {}
                    with_diag = env2.search(top_k=top_k, mode=mode, diagnostics=diag)
                    self.assertEqual(base, with_diag, (mode, top_k, kwerr))
                    self.assertEqual(env1.state["executed"], env2.state["executed"])  # 같은 SQL, 같은 순서
                    self.assertEqual(env1.state["limits"], env2.state["limits"])      # 후보 수(LIMIT)도 같다
                    self.assertTrue(diag)

    def test_candidates_depth_and_values(self):
        vec, kw = _scenario()
        env = _Env(vec, kw)
        diag = {}
        env.search(top_k=10, diagnostics=diag)
        self.assertEqual(diag["fetch"], 30)
        self.assertEqual(env.state["limits"], [30, 30])
        v = diag["vector"]["candidates"]
        self.assertEqual(len(v), 20)  # 가짜 데이터에 20개만 있음 (LIMIT 30 이하)
        self.assertEqual([c["rank"] for c in v], list(range(1, 21)))
        self.assertEqual(v[0], {"rank": 1, "chunk_id": vec[0]["chunk_id"], "similarity": vec[0]["score"]})
        k = diag["keyword"]["candidates"]
        self.assertEqual(k[0], {"rank": 1, "chunk_id": kw[0]["chunk_id"], "score": 3.1})
        self.assertEqual(diag["keyword"]["query_text"], "alpha beta")
        self.assertEqual(diag["keyword"]["keyword_query"], "alpha | beta")

    def test_vector_depth_reaches_30_when_available(self):
        env = _Env(_rows("a.pdf", 50), [_row("a.pdf", 0, 1.0)])
        diag = {}
        env.search(top_k=10, diagnostics=diag)
        self.assertEqual(len(diag["vector"]["candidates"]), 30)  # Vector 11~30위도 같은 호출에서 확보된다
        self.assertEqual(diag["vector"]["candidates"][29]["rank"], 30)

    def test_rrf_reproduced_independently(self):
        vec, kw = _scenario()
        env = _Env(vec, kw)
        diag = {}
        out = env.search(top_k=10, diagnostics=diag)
        vr = {r["chunk_id"]: i + 1 for i, r in enumerate(vec)}
        kr = {r["chunk_id"]: i + 1 for i, r in enumerate(kw)}
        rows = {r["chunk_id"]: r for r in vec + kw}
        want = []
        for cid in set(vr) | set(kr):
            s = sum(1 / (RRF_K + x) for x in (vr.get(cid), kr.get(cid)) if x is not None)
            want.append((-s, rows[cid]["filename"], rows[cid]["chunk_index"], cid, s))
        want.sort()
        got = diag["rrf"]
        self.assertEqual(got["k"], RRF_K)
        self.assertEqual(got["n_candidates"], len(want))
        self.assertEqual([r["chunk_id"] for r in got["results"]], [w[3] for w in want])
        for r, w in zip(got["results"], want):
            self.assertAlmostEqual(r["rrf_score"], w[4], places=12)
            self.assertEqual(r["vector_rank"], vr.get(r["chunk_id"]))
            self.assertEqual(r["keyword_rank"], kr.get(r["chunk_id"]))
        # 반환값과의 일치: Top-10 순서, 정규화 점수, Top-K 포함 여부
        self.assertEqual([o["chunk_id"] for o in out], [r["chunk_id"] for r in got["results"][:10]])
        self.assertEqual([o["score"] for o in out], [r["rrf_normalized"] for r in got["results"][:10]])
        self.assertEqual([r["in_top_k"] for r in got["results"]], [True] * 10 + [False] * (len(want) - 10))

    def test_tie_break_is_recorded_as_is(self):
        # a: 벡터 1위만, b: 키워드 1위만 → RRF 동점 → 파일명 순 (a.pdf < b.pdf)
        env = _Env([_row("b.pdf", 0, 0.9, doc="x")][:0] + [_row("a.pdf", 0, 0.9, doc="x")], [_row("b.pdf", 0, 3.0, doc="x")])
        diag = {}
        out = env.search(top_k=2, diagnostics=diag)
        res = diag["rrf"]["results"]
        self.assertEqual(res[0]["rrf_score"], res[1]["rrf_score"])
        self.assertEqual([r["chunk_id"] for r in res], [o["chunk_id"] for o in out])
        self.assertEqual(out[0]["metadata"]["filename"], "a.pdf")

    def test_keyword_status_ok_and_empty_result_and_sql_error(self):
        vec, kw = _scenario()
        d_ok, d_empty, d_err = {}, {}, {}
        _Env(vec, kw).search(diagnostics=d_ok)
        out_empty = _Env(vec, []).search(diagnostics=d_empty)
        out_err = _Env(vec, kw, keyword_error=True).search(diagnostics=d_err)
        self.assertEqual(d_ok["keyword"]["status"], "ok")
        self.assertEqual(d_empty["keyword"]["status"], "empty_result")
        self.assertIsNone(d_empty["keyword"]["error"])
        self.assertEqual(d_empty["keyword"]["candidates"], [])
        self.assertEqual(d_err["keyword"]["status"], "sql_error")
        self.assertEqual(d_err["keyword"]["error"]["type"], "RuntimeError")
        self.assertIn("tsquery", d_err["keyword"]["error"]["message"])
        self.assertEqual(d_err["keyword"]["candidates"], [])
        # 기존 동작: 키워드 오류도 결과 없음도 벡터만 쓴 결과이며 서로 같다
        self.assertEqual(out_empty, out_err)

    def test_keyword_status_empty_query_and_not_run(self):
        vec, kw = _scenario()
        for text in ("알려줘 설명해줘", "   ", ""):
            env, diag = _Env(vec, kw), {}
            env.search(query_text=text, diagnostics=diag)
            self.assertEqual(diag["keyword"]["status"], "empty_query", text)
            self.assertEqual(env.state["executed"], ["vector"])  # 키워드 SQL 을 실행하지 않았다
        env, diag = _Env(vec, kw), {}
        out = env.search(mode="vector", top_k=5, diagnostics=diag)
        self.assertEqual(diag["keyword"]["status"], "not_run")
        self.assertIsNone(diag["rrf"])
        self.assertEqual(diag["mode"], "vector")
        self.assertEqual([o["chunk_id"] for o in out], [c["chunk_id"] for c in diag["vector"]["candidates"][:5]])
        self.assertEqual(env.state["executed"], ["vector"])

    def test_diagnostics_json_serializable_and_has_no_content(self):
        vec, kw = _scenario()
        diag = {}
        _Env(vec, kw).search(diagnostics=diag)
        text = json.dumps(diag, ensure_ascii=False)
        self.assertNotIn("a.pdf#", text)  # 청크 본문(content)은 저장하지 않는다
        self.assertEqual(RD._find_forbidden(diag), [])


# ── retrieval_diagnostics 모듈 ────────────────────────────────────────

def _make_record(**kw):
    vec, kws = _scenario()
    env = _Env(vec, kws)
    diag = {}
    hyb = env.search(top_k=10, diagnostics=diag)
    vo = _Env(vec, kws).search(top_k=10, mode="vector")
    return RD.question_record("q001", rewritten_query="alpha beta", hyde="가상 답변 텍스트", diag=diag,
                              hybrid_ids=[r["chunk_id"] for r in hyb], vector_only_ids=[r["chunk_id"] for r in vo]), diag


class DiagnosticsModuleTest(unittest.TestCase):
    def test_record_structure_and_validation(self):
        rec, _ = _make_record()
        self.assertEqual(RD.validate_record(rec), [])
        for key in ("id", "status", "top_k", "fetch", "rewritten_query", "hyde_sha256", "hyde_chars", "vector",
                    "keyword", "rrf", "consistency", "returned"):
            self.assertIn(key, rec)
        self.assertEqual(rec["hyde_chars"], len("가상 답변 텍스트"))
        self.assertNotIn("가상 답변", json.dumps(rec, ensure_ascii=False))  # HyDE 원문은 저장하지 않는다
        self.assertTrue(rec["consistency"]["hybrid_top_k_equals_rrf_top_k"])
        self.assertTrue(rec["consistency"]["vector_only_top_k_equals_vector_candidates_top_k"])
        json.loads(json.dumps(rec, ensure_ascii=False))

    def test_validation_detects_problems(self):
        rec, _ = _make_record()
        bad = json.loads(json.dumps(rec))
        bad["rrf"]["results"][0]["rrf_score"] += 0.01
        self.assertTrue(any("RRF 점수" in p for p in RD.validate_record(bad)))
        bad = json.loads(json.dumps(rec))
        bad["vector"]["candidates"][1]["rank"] = 5
        self.assertTrue(any("vector 순위" in p for p in RD.validate_record(bad)))
        bad = json.loads(json.dumps(rec))
        bad["vector"]["candidates"][0]["content"] = "본문"
        self.assertTrue(any("금지 키" in p for p in RD.validate_record(bad)))
        bad = json.loads(json.dumps(rec))
        bad["consistency"]["hybrid_top_k_equals_rrf_top_k"] = False
        self.assertTrue(any("일치하지" in p for p in RD.validate_record(bad)))
        bad = json.loads(json.dumps(rec))
        bad["keyword"]["status"] = "sql_error"
        self.assertTrue(any("error 없음" in p for p in RD.validate_record(bad)))

    def test_failed_record_masks_keys(self):
        rec = RD.failed_question_record("q009", RuntimeError("Incorrect API key provided: sk-TESTONLY (extra)"))
        self.assertEqual(rec["status"], "failed")
        self.assertNotIn("sk-TESTONLY", json.dumps(rec))
        self.assertIn("sk-***", rec["error"]["message"])
        self.assertEqual(RD.validate_record(rec), [])

    def test_write_new_json_refuses_overwrite_and_run_document(self):
        rec, _ = _make_record()
        with tempfile.TemporaryDirectory() as d:
            qf = Path(d) / "q.json"
            qf.write_text("[]", encoding="utf-8")
            doc = RD.build_run_document([rec], run_status="completed", questions_path=qf,
                                        search_params={"top_k": 10, "rrf_k": 60})
            for key in ("schema_version", "run_status", "created_at_local", "created_at_utc", "git_head", "inputs",
                        "search_params", "n_questions", "n_ok", "questions"):
                self.assertIn(key, doc)
            self.assertEqual(doc["inputs"]["questions"]["sha256"], RD.sha256_file(qf))
            self.assertEqual(doc["n_questions"], 1)
            out = Path(d) / "diag.json"
            RD.write_new_json(out, doc)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["n_ok"], 1)
            with self.assertRaises(FileExistsError):
                RD.write_new_json(out, doc)


# ── retrieval_eval 통합 ───────────────────────────────────────────────

def _question(qid="q001", relevant=None):
    vec, kw = _scenario()
    return {"id": qid, "question": "질문", "rewritten_query": "alpha beta", "hyde": "가상 답변 텍스트",
            "relevant_chunks": relevant or [{"chunk_id": vec[0]["chunk_id"], "relevance": 2, "filename": "a.pdf", "chunk_index": 0},
                                            {"chunk_id": vec[2]["chunk_id"], "relevance": 1, "filename": "a.pdf", "chunk_index": 2}]}


class EvalIntegrationTest(unittest.TestCase):
    def _patched(self, env, calls):
        @contextmanager
        def fake_get_conn():
            yield _FakeConn(env.state)

        def fake_embed(text):
            calls.append(text)
            return [0.0, 0.0, 1.0]

        return mock.patch.object(vs, "get_conn", fake_get_conn), mock.patch.object(RE, "embed_query", fake_embed)

    def test_same_rankings_and_calls_with_diagnostics(self):
        vec, kw = _scenario()
        q = _question()
        env1, env2 = _Env(vec, kw), _Env(vec, kw)
        c1, c2 = [], []
        p1, e1 = self._patched(env1, c1)
        with p1, e1:
            base = RE.run_question(q)
        p2, e2 = self._patched(env2, c2)
        with p2, e2:
            ranked, rec = RE.run_question_with_diagnostics(q)
        self.assertEqual(base, ranked)
        self.assertEqual(c1, c2)                       # 임베딩 호출 횟수·입력 동일 (질문당 1회)
        self.assertEqual(len(c2), 1)
        self.assertEqual(env1.state["executed"], env2.state["executed"])
        self.assertEqual(env1.state["limits"], env2.state["limits"])
        self.assertEqual(RD.validate_record(rec), [])
        self.assertEqual(rec["returned"]["hybrid_top_k"], ranked["hybrid"])
        self.assertEqual(rec["returned"]["vector_only_top_k"], ranked["vector"])
        self.assertEqual(len(rec["vector"]["candidates"]), 20)

    def _run_main(self, argv, env, calls):
        p, e = self._patched(env, calls)
        buf = io.StringIO()
        with p, e, mock.patch.object(sys, "argv", ["retrieval_eval.py"] + argv), contextlib.redirect_stdout(buf):
            RE.main()
        return buf.getvalue()

    def test_main_output_same_with_and_without_flag(self):
        vec, kw = _scenario()
        with tempfile.TemporaryDirectory() as d:
            qf = Path(d) / "q.json"
            qf.write_text(json.dumps([_question("q001"), _question("q002")], ensure_ascii=False), encoding="utf-8")
            gt = Path(d) / "gt.json"
            gt.write_text("[]", encoding="utf-8")
            r1, r2, dg = Path(d) / "r1.json", Path(d) / "r2.json", Path(d) / "diag.json"
            c1, c2 = [], []
            self._run_main(["--questions", str(qf), "--output", str(r1)], _Env(vec, kw), c1)
            out2 = self._run_main(["--questions", str(qf), "--output", str(r2), "--diagnostics-output", str(dg),
                                   "--gt-snapshot", str(gt)], _Env(vec, kw), c2)
            self.assertEqual(json.loads(r1.read_text(encoding="utf-8")), json.loads(r2.read_text(encoding="utf-8")))
            self.assertEqual(c1, c2)
            doc = json.loads(dg.read_text(encoding="utf-8"))
            self.assertEqual(doc["run_status"], "completed")
            self.assertEqual((doc["n_questions"], doc["n_ok"]), (2, 2))
            self.assertEqual(doc["search_params"]["top_k"], 10)
            self.assertEqual(doc["search_params"]["rrf_k"], 60)
            self.assertEqual(doc["search_params"]["candidates_per_branch"], 30)
            self.assertEqual(doc["inputs"]["gt_snapshot"]["sha256"], RD.sha256_file(gt))
            self.assertEqual(doc["inputs"]["questions"]["sha256"], RD.sha256_file(qf))
            self.assertEqual({k: v for k, v in doc["validation"].items() if v}, {})
            self.assertIn("진단 기록 저장", out2)
            # 같은 경로로 다시 실행하면 덮어쓰지 않고 중단한다 (검색도 시작하지 않음)
            c3 = []
            before = dg.read_bytes()
            out3 = self._run_main(["--questions", str(qf), "--diagnostics-output", str(dg)], _Env(vec, kw), c3)
            self.assertIn("덮어쓰지 않고", out3)
            self.assertEqual(c3, [])
            self.assertEqual(dg.read_bytes(), before)

    def test_no_flag_writes_no_diagnostics(self):
        vec, kw = _scenario()
        with tempfile.TemporaryDirectory() as d:
            qf = Path(d) / "q.json"
            qf.write_text(json.dumps([_question()], ensure_ascii=False), encoding="utf-8")
            self._run_main(["--questions", str(qf)], _Env(vec, kw), [])
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["q.json"])

    def test_failure_leaves_failed_status(self):
        vec, kw = _scenario()
        with tempfile.TemporaryDirectory() as d:
            qf, dg = Path(d) / "q.json", Path(d) / "diag.json"
            qf.write_text(json.dumps([_question("q001"), _question("q002")], ensure_ascii=False), encoding="utf-8")
            env = _Env(vec, kw)
            calls = []

            def flaky_embed(text):
                calls.append(text)
                if len(calls) == 2:
                    raise RuntimeError("boom sk-TESTONLY")
                return [0.0, 0.0, 1.0]

            @contextmanager
            def fake_get_conn():
                yield _FakeConn(env.state)

            with mock.patch.object(vs, "get_conn", fake_get_conn), mock.patch.object(RE, "embed_query", flaky_embed), \
                    mock.patch.object(sys, "argv", ["retrieval_eval.py", "--questions", str(qf), "--diagnostics-output", str(dg)]), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(RuntimeError):
                    RE.main()
            doc = json.loads(dg.read_text(encoding="utf-8"))
            self.assertEqual(doc["run_status"], "failed")
            self.assertEqual(doc["failure"]["question"], "q002")
            self.assertEqual([r["status"] for r in doc["questions"]], ["ok", "failed"])
            self.assertNotIn("sk-TESTONLY", dg.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
