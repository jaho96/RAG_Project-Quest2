"""generate_queries.py / merge_eval_set.py Mock 테스트

실제 OpenAI API·DB 를 호출하지 않는다 (가짜 클라이언트 사용). 질문 입력은 eval/questions_v2_draft.json(읽기 전용)을 쓴다.

실행 (backend 폴더에서):
  source venv/bin/activate
  python -m unittest tests.test_generate_queries -v
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx
import openai

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import generate_queries as G  # noqa: E402
import merge_eval_set as M    # noqa: E402
import services.query_rewriter as qr  # noqa: E402

DRAFT = BACKEND_DIR / "eval" / "questions_v2_draft.json"
PROTECTED = [BACKEND_DIR / "eval" / n for n in ("questions.json", "questions_gt_v1.json", "questions_v2_draft.json")]
FAKE_KEY = "TEST-ONLY-NOT-A-REAL-KEY-0123456789"  # 실제 API 키 형식이 아닌 마스킹 테스트용 문자열


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ── 가짜 OpenAI 클라이언트 ────────────────────────────────────

class _Usage:
    def __init__(self, i, o, r):
        self.d = {"prompt_tokens": i, "completion_tokens": o, "total_tokens": i + o,
                  "completion_tokens_details": {"reasoning_tokens": r},
                  "prompt_tokens_details": {"cached_tokens": 0}}

    def model_dump(self):
        return self.d


class _Delta:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content=None, finish=None):
        self.delta = _Delta(content)
        self.finish_reason = finish


class _Chunk:
    def __init__(self, model, cid, choices, usage=None):
        self.model, self.id, self.choices, self.usage = model, cid, choices, usage


class _Stream:
    def __init__(self, chunks, request_id):
        self.chunks = chunks
        self.response = mock.Mock(headers={"x-request-id": request_id})

    def __iter__(self):
        return iter(self.chunks)


def good_text(field, question):
    if field == "rewrite":
        return f"{question[:6].strip()} 개념 원리"
    return (f"{question[:8].strip()}에 대한 설명 단락이다. 핵심 개념과 원리를 정리한다. "
            f"구체적인 절차와 사례를 함께 설명한다.")


class FakeCompletions:
    def __init__(self, script):
        self.script = script
        self.calls = []

    def create(self, **kw):
        sysmsg = kw["messages"][0]["content"]
        field = "rewrite" if sysmsg == qr._REWRITE_PROMPT else "hyde"
        user = kw["messages"][1]["content"]
        question = user.replace("질문: ", "", 1) if field == "rewrite" else user
        n = len(self.calls) + 1
        self.calls.append({"n": n, "field": field, "question": question, "kw": kw})
        out = self.script(n, field, question) if self.script else {}
        if isinstance(out, BaseException):
            raise out
        text = out.get("text", good_text(field, question))
        finish = out.get("finish", "stop")
        chunks = [_Chunk("gpt-5.6-terra", f"chatcmpl-{n}", [_Choice("", None)])]
        mid = max(1, len(text) // 2)
        for part in (text[:mid], text[mid:]):
            if part:
                chunks.append(_Chunk("gpt-5.6-terra", f"chatcmpl-{n}", [_Choice(part, None)]))
        chunks.append(_Chunk("gpt-5.6-terra", f"chatcmpl-{n}", [_Choice(None, finish)]))
        chunks.append(_Chunk("gpt-5.6-terra", f"chatcmpl-{n}", [], _Usage(100 + n, 20 + n, out.get("reasoning", 0))))  # 빈 choices
        return _Stream(chunks, f"req_{n:04d}")


class FakeClient:
    def __init__(self, script=None):
        self.completions = FakeCompletions(script)
        self.chat = mock.Mock(completions=self.completions)

    @property
    def calls(self):
        return self.completions.calls


def api_error(cls, status, code, msg="boom", headers=None):
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    h = {"x-request-id": "req_err", "retry-after": "7", "x-ratelimit-remaining-requests": "0"}
    h.update(headers or {})
    resp = httpx.Response(status, request=req, headers=h)
    return cls(msg, response=resp, body={"message": msg, "type": "x", "code": code, "param": None})


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.protected_before = {str(p): sha(p) for p in PROTECTED}
        cls.questions = G.load_questions(DRAFT)

    @classmethod
    def tearDownClass(cls):
        for p in PROTECTED:
            assert sha(p) == cls.protected_before[str(p)], f"보호 파일이 바뀜: {p.name}"

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.dir = Path(self._td.name)
        self.ckpt, self.final = G.default_paths("gpt-5.6-terra", self.dir, self.dir)

    def tearDown(self):
        self._td.cleanup()

    def gen(self, script=None, **kw):
        client = FakeClient(script)
        g = G.Generator(self.questions, "gpt-5.6-terra", self.ckpt, self.final, client, secrets=[FAKE_KEY],
                        sdk_version="test", **kw)
        return g, client


class T(Base):
    # 1) 30문항 전체 처리, 저장, 형식, 메타데이터
    def test_01_full_run_30_questions(self):
        g, c = self.gen()
        self.assertEqual(g.run(), "complete")
        self.assertEqual(len(c.calls), 60)
        self.assertEqual(g.ck["calls_total"], 60)
        self.assertEqual([x["field"] for x in c.calls[:4]], ["rewrite", "hyde", "rewrite", "hyde"])
        data = json.loads(self.final.read_text(encoding="utf-8"))
        self.assertEqual([d["id"] for d in data], G.EXPECTED_IDS)
        draft = json.loads(DRAFT.read_text(encoding="utf-8"))
        for d, s in zip(data, draft):
            self.assertEqual((d["id"], d["question"], d["category"]), (s["id"], s["question"], s["category"]))
            self.assertTrue(d["rewritten_query"].strip() and d["hyde"].strip())
            qg = d["query_generation"]
            self.assertEqual((qg["provider"], qg["model"]), ("openai", "gpt-5.6-terra"))
            self.assertEqual(qg["prompt_sha256"], {"rewrite": hashlib.sha256(qr._REWRITE_PROMPT.encode()).hexdigest(),
                                                   "hyde": hashlib.sha256(qr._HYDE_PROMPT.encode()).hexdigest()})
            self.assertEqual(qg["max_completion_tokens"], {"rewrite": 512, "hyde": 1500})
            for f in G.FIELDS:
                self.assertTrue(qg["request_id"][f].startswith("req_"))
                self.assertEqual(qg["response_model"][f], "gpt-5.6-terra")
                self.assertIn("reasoning", qg["usage"][f])
                self.assertIsNotNone(qg["usage"][f]["input"])
                self.assertEqual(qg["finish_reason"][f], "stop")
            self.assertRegex(qg["generated_at"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertEqual(set(d) , {"id", "question", "category", "rewritten_query", "hyde", "query_generation"})

    # 2) 요청 파라미터: 지정하지 않기로 한 값은 전달하지 않는다
    def test_02_request_parameters(self):
        g, c = self.gen()
        g.run(limit_questions=1)
        for call in c.calls:
            kw = call["kw"]
            self.assertEqual(kw["model"], "gpt-5.6-terra")
            self.assertTrue(kw["stream"])
            for banned in G.NOT_SET_PARAMS:
                self.assertNotIn(banned, kw)
            self.assertEqual(kw["max_completion_tokens"], 512 if call["field"] == "rewrite" else 1500)
            self.assertEqual(kw["messages"][0]["content"], qr._REWRITE_PROMPT if call["field"] == "rewrite" else qr._HYDE_PROMPT)
            q = self.questions[0]["question"]
            self.assertEqual(kw["messages"][1]["content"], f"질문: {q}" if call["field"] == "rewrite" else q)

    # 3) 429 → 즉시 중단, 재시도 없음, 부분 성공 보존, 키 노출 없음
    def test_03_429_stops_and_keeps_partial(self):
        err = api_error(openai.RateLimitError, 429, "rate_limit_exceeded",
                        msg=f"Rate limit reached for key {FAKE_KEY}", headers={"authorization": f"Bearer {FAKE_KEY}"})
        g, c = self.gen(lambda n, f, q: err if n == 8 else {})     # q004 HyDE 에서 429
        self.assertEqual(g.run(), "abort_api_error")
        self.assertEqual(len(c.calls), 8)                           # 자동 재시도 없음
        self.assertEqual(g.ck["calls_total"], 8)
        it = g.ck["items"]["q004"]
        self.assertEqual(it["rewrite"]["status"], "ok")             # 부분 성공 보존
        self.assertEqual(it["hyde"]["status"], "error")
        self.assertEqual(g.ck["items"]["q001"]["hyde"]["status"], "ok")
        self.assertFalse(self.final.exists())
        e = g.last_error
        self.assertEqual((e["status_code"], e["code"], e["retry_after"]), (429, "rate_limit_exceeded", "7"))
        self.assertIn("x-ratelimit-remaining-requests", e["ratelimit_headers"])
        text = self.ckpt.read_text(encoding="utf-8")
        self.assertNotIn(FAKE_KEY, text)
        self.assertNotIn(FAKE_KEY, json.dumps(e, ensure_ascii=False))
        self.assertNotIn("authorization", json.dumps(e).lower().replace("authorization***", ""))  # 헤더 값 미저장

    # 4) 중단 후 재개: 완료된 요청은 다시 보내지 않는다
    def test_04_resume_after_abort(self):
        err = api_error(openai.RateLimitError, 429, "rate_limit_exceeded")
        g1, c1 = self.gen(lambda n, f, q: err if n == 8 else {})
        g1.run()
        g2, c2 = self.gen()
        self.assertEqual(g2.run(), "complete")
        self.assertEqual((c2.calls[0]["field"], c2.calls[0]["question"]), ("hyde", self.questions[3]["question"]))
        asked = {(x["field"], x["question"]) for x in c2.calls}
        for q in self.questions[:3]:
            self.assertNotIn(("rewrite", q["question"]), asked)
            self.assertNotIn(("hyde", q["question"]), asked)
        self.assertNotIn(("rewrite", self.questions[3]["question"]), asked)   # q004 Rewrite 재호출 없음
        self.assertEqual(len(c2.calls), 1 + 26 * 2)
        self.assertEqual(g2.ck["calls_total"], 8 + 53)
        self.assertEqual(len(json.loads(self.final.read_text(encoding="utf-8"))), 30)

    # 5) 프로세스가 요청 중에 죽은 경우(in_progress)도 재개 가능
    def test_05_resume_from_in_progress(self):
        g1, _ = self.gen()
        g1.run(limit_questions=2)
        g1.ck["items"]["q003"]["rewrite"]["status"] = "in_progress"     # 강제로 중단 흉내
        g1.ck["calls_total"] += 1
        g1.ck["items"]["q003"]["rewrite"]["attempts"] += 1
        g1.save()
        g2, c2 = self.gen()
        self.assertEqual(g2.run(limit_questions=1), "limit")
        self.assertEqual(c2.calls[0]["question"], self.questions[2]["question"])
        self.assertEqual(g2.ck["items"]["q003"]["rewrite"]["status"], "ok")

    # 6) 누적 상한: 검증 재시도까지 포함해 100회를 넘지 않는다
    def test_06_call_cap_100(self):
        seen = {}

        def script(n, f, q):                       # 모든 필드가 첫 요청에서 검증 실패 → 총 120회 필요
            seen[(f, q)] = seen.get((f, q), 0) + 1
            return {"text": ""} if seen[(f, q)] == 1 else {}
        g, c = self.gen(script)
        self.assertEqual(g.run(), "abort_cap")
        self.assertEqual(len(c.calls), 100)
        self.assertEqual(g.ck["calls_total"], 100)
        self.assertEqual(G.MAX_CALLS, 100)
        g2, c2 = self.gen(script)                  # 재개해도 누적 상한 유지
        self.assertEqual(g2.run(), "abort_cap")
        self.assertEqual(len(c2.calls), 0)
        self.assertEqual(g2.ck["calls_total"], 100)

    # 7) 빈 응답·잘린 응답: 필드당 1회만 재시도, 2회 연속 실패하면 중단
    def test_07_empty_and_truncated_responses(self):
        cases = [("empty", {"text": ""}), ("length", {"text": "랜덤 포레스트 개념 원리", "finish": "length"}),
                 ("content_filter", {"text": "랜덤 포레스트 개념", "finish": "content_filter"})]
        for name, bad in cases:
            with self.subTest(name):
                self._td.cleanup(); self.setUp()
                first = {"done": False}

                def script(n, f, q):
                    if n == 1 and not first["done"]:
                        first["done"] = True
                        return bad
                    return {}
                g, c = self.gen(script)
                self.assertEqual(g.run(limit_questions=1), "limit")
                fld = g.ck["items"]["q001"]["rewrite"]
                self.assertEqual((fld["status"], fld["validation_failures"], fld["attempts"]), ("ok", 1, 2))
                self.assertEqual(fld["history"][0]["outcome"], "rejected")
                self.assertEqual(len(c.calls), 3)         # Rewrite 2회 + HyDE 1회
                if name == "length":
                    self.assertIn("truncated(finish_reason=length)", fld["history"][0]["validation_failures"])
        # 2회 연속 실패
        self._td.cleanup(); self.setUp()
        g, c = self.gen(lambda n, f, q: {"text": "x", "finish": "length"} if f == "rewrite" else {})
        self.assertEqual(g.run(), "failed_validation")
        self.assertEqual(len(c.calls), 2)
        self.assertEqual(g.ck["items"]["q001"]["rewrite"]["status"], "failed")
        g2, c2 = self.gen()                              # 재개해도 한도를 넘는 세 번째 시도는 하지 않음
        self.assertEqual(g2.run(), "failed_validation")
        self.assertEqual(len(c2.calls), 0)

    # 8) 인증 오류도 즉시 중단(다음 필드·질문 요청 없음)
    def test_08_auth_error_stops(self):
        err = api_error(openai.AuthenticationError, 401, "invalid_api_key", msg=f"Incorrect API key provided: {FAKE_KEY}")
        g, c = self.gen(lambda n, f, q: err)
        self.assertEqual(g.run(), "abort_api_error")
        self.assertEqual(len(c.calls), 1)
        self.assertNotIn(FAKE_KEY, self.ckpt.read_text(encoding="utf-8"))
        self.assertEqual(g.ck["errors"][0]["status_code"], 401)

    # 9) 질문 원문 불변 + 체크포인트와 다른 질문이면 재개 거부
    def test_09_question_text_guard(self):
        g, _ = self.gen()
        g.run(limit_questions=1)
        altered = [dict(q) for q in self.questions]
        altered[5]["question"] += " (수정)"
        with self.assertRaises(G.CheckpointMismatch):
            G.Generator(altered, "gpt-5.6-terra", self.ckpt, self.final, FakeClient(), sdk_version="t")
        for q, orig in zip(g.questions, self.questions):
            self.assertEqual(g.ck["items"][q["id"]]["question"], orig["question"])

    # 10) 모델별 체크포인트 분리, 다른 모델 체크포인트와 섞이지 않는다
    def test_10_model_separation(self):
        c1, f1 = G.default_paths("gpt-5.6-terra", self.dir, self.dir)
        c2, f2 = G.default_paths("gpt-5-mini", self.dir, self.dir)
        self.assertNotEqual(c1, c2)
        self.assertNotEqual(f1, f2)
        g, _ = self.gen()
        g.run(limit_questions=1)
        with self.assertRaises(G.CheckpointMismatch):    # 같은 파일을 다른 모델로 열려 하면 거부
            G.Generator(self.questions, "gpt-5-mini", self.ckpt, self.final, FakeClient(), sdk_version="t")

    # 11) 기존 Gemini·GT 파일 보호
    def test_11_protected_files(self):
        for name in ("questions.json", "questions_gt_v1.json", "questions_v2_draft.json"):
            with self.assertRaises(G.ProtectedPathError):
                G.Generator(self.questions, "m", self.dir / "ck.json", self.dir / name, FakeClient(), sdk_version="t")
            with self.assertRaises(G.ProtectedPathError):
                G.Generator(self.questions, "m", self.dir / name, self.dir / "x.json", FakeClient(), sdk_version="t")
        g, _ = self.gen()
        g.run()
        for p in PROTECTED:                              # 실행 전후 해시 동일(tearDownClass 에서도 한 번 더 확인)
            self.assertEqual(sha(p), self.protected_before[str(p)])

    # 12) 최종 파일 덮어쓰기 방지
    def test_12_final_not_overwritten(self):
        self.final.write_text('{"sentinel": 1}', encoding="utf-8")
        g, _ = self.gen()
        self.assertEqual(g.run(), "final_exists")
        self.assertEqual(self.final.read_text(encoding="utf-8"), '{"sentinel": 1}')
        self.assertTrue(g.is_complete())                  # 체크포인트에는 결과가 보존됨

    # 13) 체크포인트 손상 방지
    def test_13_checkpoint_integrity(self):
        g, _ = self.gen()
        g.run(limit_questions=2)
        good = self.ckpt.read_bytes()
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                G.save_json_atomic(self.ckpt, {"x": 1})
        self.assertEqual(self.ckpt.read_bytes(), good)
        self.ckpt.write_text('{"items": {"q0', encoding="utf-8")        # 본 파일 손상 → .bak 복구
        g2, _ = self.gen()
        self.assertEqual(g2.ck["items"]["q001"]["rewrite"]["status"], "ok")
        self.ckpt.write_text("{broken", encoding="utf-8")
        self.ckpt.with_name(self.ckpt.name + ".bak").write_text("{broken2", encoding="utf-8")
        with self.assertRaises(G.CheckpointCorrupt):
            self.gen()
        self.assertEqual(self.ckpt.read_text(encoding="utf-8"), "{broken")

    # 14) 스트림 처리: 빈 choices 청크, usage 수집
    def test_14_consume_stream(self):
        c = FakeClient()
        res = G.consume_stream(c.completions.create(messages=[{"role": "system", "content": qr._HYDE_PROMPT},
                                                              {"role": "user", "content": "질문"}]))
        self.assertEqual(res["empty_choices_chunks"], 1)
        self.assertTrue(res["text"])
        self.assertEqual(res["finish_reason"], "stop")
        self.assertEqual(res["usage"]["completion_tokens_details"]["reasoning_tokens"], 0)
        self.assertEqual(res["request_id"], "req_0001")

    # 15) 토큰·추론 토큰 사용량 기록
    def test_15_usage_recorded(self):
        g, _ = self.gen(lambda n, f, q: {"reasoning": 33})
        g.run(limit_questions=1)
        h = g.ck["items"]["q001"]["hyde"]["history"][-1]
        self.assertEqual(h["usage"]["reasoning"], 33)
        self.assertEqual(h["usage"]["output_total"], 20 + 2)
        self.assertTrue(h["request_id"].startswith("req_"))

    # 16) dry-run 은 API 를 호출하지 않는다 / --execute 에 키가 없으면 중단
    def test_16_cli_dry_run_and_missing_key(self):
        with mock.patch.object(G, "make_client", side_effect=AssertionError("API 클라이언트를 만들면 안 됨")):
            rc = G.main(["--work-dir", str(self.dir), "--out-dir", str(self.dir)])
        self.assertEqual(rc, 0)
        self.assertEqual(list(self.dir.iterdir()), [])
        import config
        with mock.patch.object(config, "OPENAI_API_KEY", ""), \
                mock.patch.object(G, "make_client", side_effect=AssertionError("키 없이 클라이언트 생성 금지")):
            rc = G.main(["--work-dir", str(self.dir), "--out-dir", str(self.dir), "--execute"])
        self.assertEqual(rc, 2)

    # 17) 질문 파일 검증
    def test_17_question_file_validation(self):
        bad = self.dir / "bad.json"
        data = json.loads(DRAFT.read_text(encoding="utf-8"))[:29]
        bad.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ValueError):
            G.load_questions(bad)
        data = json.loads(DRAFT.read_text(encoding="utf-8"))
        data[1]["id"] = "q001"
        bad.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ValueError):
            G.load_questions(bad)

    # 18) 재시도 규칙: 형식 위반(서두 문구·목록)도 검증 실패 사유로 기록
    def test_18_validation_rules(self):
        self.assertIn("equals_question", G.validate_output("rewrite", "질문", "질문", "stop"))
        self.assertIn("multi_line", G.validate_output("rewrite", "질문", "가\n나", "stop"))
        self.assertIn("preamble", G.validate_output("rewrite", "질문", "물론입니다 키워드", "stop"))
        self.assertTrue(G.validate_output("hyde", "q", "짧다", "stop"))
        self.assertIn("list_or_heading_markup", G.validate_output("hyde", "q", "- 항목입니다. 두 번째 문장입니다. 세 번째입니다.", "stop"))
        self.assertEqual(G.validate_output("rewrite", "랜덤 포레스트가 무엇인지 알려줘", "랜덤 포레스트 개념 원리 정의", "stop"), [])
        self.assertEqual(G.validate_output("hyde", "q", good_text("hyde", "랜덤 포레스트"), "stop"), [])


class MergeTests(Base):
    def _completed_queries(self):
        g, _ = self.gen()
        g.run()
        return self.final

    def _gt(self, path, drop=None, alter=None):
        draft = json.loads(DRAFT.read_text(encoding="utf-8"))
        gt = []
        for q in draft:
            if drop == q["id"]:
                continue
            gt.append({"id": q["id"], "question": q["question"] + (" x" if alter == q["id"] else ""),
                       "relevant_chunks": [{"chunk_id": f"doc_{q['id']}_0", "relevance": 2, "filename": "a.pdf", "page": 1,
                                            "chunk_index": 0, "note": "mock"}]})
        Path(path).write_text(json.dumps(gt, ensure_ascii=False), encoding="utf-8")

    def test_merge_ok_and_retrieval_eval_fields(self):
        qfile = self._completed_queries()
        gt = self.dir / "gt.json"
        self._gt(gt)
        data = M.merge(DRAFT, qfile, gt)
        self.assertEqual([d["id"] for d in data], G.EXPECTED_IDS)
        for d in data:       # retrieval_eval.py 가 읽는 필드
            self.assertTrue(d["question"] and d["rewritten_query"].strip() and d["hyde"].strip())
            for c in d["relevant_chunks"]:
                self.assertIn(c["relevance"], (1, 2))
                self.assertTrue(c["chunk_id"] and c["filename"] is not None and isinstance(c["chunk_index"], int))
        out = self.dir / "eval_set.json"
        M.write_new(out, data)
        with self.assertRaises(FileExistsError):
            M.write_new(out, data)                     # 덮어쓰기 거부
        with self.assertRaises(M.MergeError):
            M.write_new(self.dir / "questions_gt_v1.json", data)

    def test_merge_rejects_mismatches(self):
        qfile = self._completed_queries()
        gt = self.dir / "gt.json"
        self._gt(gt, drop="q010")
        with self.assertRaises(M.MergeError):
            M.merge(DRAFT, qfile, gt)                  # GT 에 없는 ID
        self._gt(gt, alter="q005")
        with self.assertRaises(M.MergeError):
            M.merge(DRAFT, qfile, gt)                  # 질문 문장 불일치
        data = json.loads(qfile.read_text(encoding="utf-8"))
        data[0]["hyde"] = "  "
        bad = self.dir / "bad_queries.json"
        bad.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self._gt(gt)
        with self.assertRaises(M.MergeError):
            M.merge(DRAFT, bad, gt)                    # 빈 HyDE
        self.assertEqual(M.main(["--queries", str(bad), "--gt", str(gt), "--output", str(self.dir / "o.json")]), 1)
        self.assertFalse((self.dir / "o.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
