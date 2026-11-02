"""평가용 Query Rewrite·HyDE 일괄 생성기 (OpenAI Chat Completions, 기본 모델 gpt-5.6-terra)

대상: eval/questions_v2_draft.json 의 q001~q030 (질문 문장·ID·카테고리는 읽기만 하고 바꾸지 않는다).
프롬프트: services/query_rewriter.py 의 _REWRITE_PROMPT, _HYDE_PROMPT 를 그대로 사용한다 (서비스 LLM 클래스는 쓰지 않는다:
  서비스 클래스는 max_retries/타임아웃/max_completion_tokens 를 지정하지 않고 예외를 삼켜 원 질문으로 대체하기 때문).

안전 장치
- 기본은 dry-run(API 호출 없음). 실제 호출은 --execute 를 줘야 한다.
- 요청마다 max_retries=0, 타임아웃 90초, Rewrite max_completion_tokens=512, HyDE 1500. temperature/seed/reasoning_effort 는 지정하지 않는다.
- 누적 요청 상한(기본 100회, 429·오류 요청 포함). 상한 도달 또는 API 오류(429 포함) 시 즉시 중단하고 결과를 보존한다. 자동 재시도·모델 전환 없음.
- 검증 실패(빈 응답, finish_reason != stop(길이 초과 포함), 형식 위반)는 필드당 최대 1회만 재시도한다.
- 모델별 체크포인트(<out>/queries_v2_<model>.checkpoint.json)에 필드 단위로 저장해 부분 성공 후 재개할 수 있다.
  재개 시 모델·프롬프트·토큰 한도·질문 문장이 다르면 거부한다.
- 최종 파일(<out>/queries_v2_<model>.json)은 30개 질문의 Rewrite·HyDE가 모두 성공했을 때만, 이미 있으면 덮어쓰지 않고 만든다.
- 기존 Gemini 결과(questions.json 등 보호 파일)와 GT 는 읽지도 쓰지도 않는다. 출력 경로가 보호 파일이면 거부한다.

사용
  python generate_queries.py                     # dry-run: 계획만 출력
  python generate_queries.py --execute           # 실제 생성(OPENAI_API_KEY 필요), 중단 시 같은 명령으로 재개
  python generate_queries.py --execute --limit-questions 3   # 이번 실행에서 새로 처리할 질문 수 제한
GT 병합은 merge_eval_set.py 를 쓴다.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import services.query_rewriter as qr  # noqa: E402  (프롬프트만 사용)

PROVIDER = "openai"
DEFAULT_MODEL = "gpt-5.6-terra"
FIELDS = ("rewrite", "hyde")
MAX_CALLS = 100
MAX_COMPLETION_TOKENS = {"rewrite": 512, "hyde": 1500}
TIMEOUT_S = 90.0
CONNECT_TIMEOUT_S = 5.0
MAX_VALIDATION_ATTEMPTS = 2          # 최초 1회 + 재시도 1회
EXPECTED_IDS = [f"q{n:03d}" for n in range(1, 31)]
PROTECTED_NAMES = {"questions.json", "questions_gt_v1.json", "questions_v2_draft.json"}
NOT_SET_PARAMS = ["temperature", "seed", "reasoning_effort", "max_tokens"]
SCHEMA_VERSION = 1


class CheckpointCorrupt(Exception):
    pass


class CheckpointMismatch(Exception):
    pass


class ProtectedPathError(Exception):
    pass


# ───────────────────────── 공통 도구 ─────────────────────────

def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def mask_secrets(text, secrets=()):
    s = text if isinstance(text, str) else str(text)
    for k in secrets:
        if k and len(k) >= 6:
            s = s.replace(k, "***")
    s = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-***", s)
    s = re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "***", s)
    s = re.sub(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?)[^\r\n\"',}]+", r"\1***", s)
    s = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{10,}", r"\1***", s)
    s = re.sub(r"(?i)(api[_-]?key|access[_-]?token)([\"']?\s*[:=]\s*[\"']?)([^\s\"',}]+)", r"\1\2***", s)
    return s


def extract_error(e, field, secrets=()):
    """OpenAI SDK 예외에서 확인 가능한 구조화 정보를 뽑는다(메시지는 자르지 않고 마스킹만)."""
    info = {
        "field": field,
        "exception": type(e).__name__,
        "status_code": getattr(e, "status_code", None),
        "code": getattr(e, "code", None),
        "type": getattr(e, "type", None),
        "param": getattr(e, "param", None),
        "request_id": getattr(e, "request_id", None),
        "message": getattr(e, "message", None) or str(e),
        "body": getattr(e, "body", None),
        "retry_after": None,
        "ratelimit_headers": {},
        "at_utc": now_utc().isoformat(timespec="seconds"),
    }
    try:
        h = e.response.headers
        info["retry_after"] = h.get("retry-after")
        info["ratelimit_headers"] = {k: v for k, v in h.items() if k.lower().startswith("x-ratelimit-")}
    except Exception:
        pass
    try:  # 문자열 전체에 마스킹을 적용한 뒤 구조를 복원
        return json.loads(mask_secrets(json.dumps(info, ensure_ascii=False, default=str), secrets))
    except Exception:
        return {"field": field, "exception": type(e).__name__, "message": mask_secrets(str(e), secrets)}


def save_json_atomic(path: Path, obj) -> None:
    """임시 파일에 완전히 쓰고 fsync → 기존 정상 파일을 .bak 으로 복사 → 원자적 교체."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                json.load(f)
            bak = path.with_name(path.name + ".bak")
            with open(path, "rb") as src, open(bak, "wb") as dst:
                dst.write(src.read())
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            pass  # 손상된 기존 파일로 .bak 을 덮어쓰지 않는다
    os.replace(tmp, path)


def load_json_with_backup(path: Path):
    """정상 파일 → 그대로. 손상 → .bak. 둘 다 불가 → CheckpointCorrupt (파일은 건드리지 않음). 없으면 None."""
    path = Path(path)
    bak = path.with_name(path.name + ".bak")
    if not path.exists() and not bak.exists():
        return None
    for p in (path, bak):
        if p.exists():
            try:
                with open(p, encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, UnicodeDecodeError, OSError):
                continue
    raise CheckpointCorrupt(f"checkpoint unreadable: {path}")


# ───────────────────────── 입력 질문 ─────────────────────────

def load_questions(path: Path, strict_ids: bool = True):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("질문 파일은 배열이어야 합니다")
    out, seen = [], set()
    for q in data:
        qid, text = q.get("id"), q.get("question")
        if not isinstance(qid, str) or not isinstance(text, str) or not text.strip():
            raise ValueError(f"id/question 누락: {q!r:.80}")
        if qid in seen:
            raise ValueError(f"ID 중복: {qid}")
        seen.add(qid)
        out.append({"id": qid, "question": text, "category": q.get("category")})
    if strict_ids and [q["id"] for q in out] != EXPECTED_IDS:
        raise ValueError("질문 ID 가 q001~q030 연속 30개가 아닙니다")
    return out


def questions_digest(questions) -> str:
    return sha256_text("\n".join(f"{q['id']}\t{q['question']}" for q in questions))


# ───────────────────────── 출력 검증 ─────────────────────────

_PRE = re.compile(r"^(다음은|물론|네[,.]|여기|아래는|질문:|쿼리:|변환)")
_LIST = re.compile(r"(?m)^\s*([-*•]|\d+[.)]|#{1,6})\s")


def _sentences(s: str) -> int:
    return len([x for x in re.split(r"(?<=[.!?다요])\s+", s.strip()) if x])


def validate_output(field: str, question: str, text: str, finish_reason):
    """검증 실패 사유 목록(빈 목록이면 통과). 서비스 조건(query_rewriter)보다 엄격하다."""
    f = []
    if finish_reason != "stop":
        f.append("truncated(finish_reason=length)" if finish_reason == "length" else f"finish_reason={finish_reason}")
    t = text or ""
    if not t.strip():
        f.append("empty")
        return f
    if t == question:
        f.append("equals_question")
    if field == "rewrite":
        if not (2 <= len(t) <= 150):
            f.append(f"len={len(t)}")
        if "\n" in t:
            f.append("multi_line")
    else:
        if len(t) <= 20:
            f.append(f"len={len(t)}")
        if "\n\n" in t.strip():
            f.append("multi_paragraph")
        if _LIST.search(t):
            f.append("list_or_heading_markup")
        n = _sentences(t)
        if not (2 <= n <= 8):
            f.append(f"sentences={n}")
    if _PRE.search(t):
        f.append("preamble")
    return f


def output_warnings(field: str, text: str):
    if field == "rewrite":
        return ["rewrite>60chars"] if len(text) > 60 else []
    n = _sentences(text)
    return [] if 3 <= n <= 5 else [f"hyde_sentences={n}(prompt: 3~5)"]


# ───────────────────────── OpenAI 호출 ─────────────────────────

def make_client(api_key: str):
    import httpx
    import openai
    return openai.OpenAI(api_key=api_key, max_retries=0,
                         timeout=httpx.Timeout(TIMEOUT_S, connect=CONNECT_TIMEOUT_S))


def consume_stream(stream) -> dict:
    """스트리밍 응답을 모은다. include_usage 의 마지막 청크처럼 choices 가 빈 청크는 안전하게 건너뛴다."""
    parts, finish, usage, model, rid, n, empty = [], None, None, None, None, 0, 0
    for chunk in stream:
        n += 1
        model = model or getattr(chunk, "model", None)
        rid = rid or getattr(chunk, "id", None)
        u = getattr(chunk, "usage", None)
        if u is not None:
            usage = u.model_dump() if hasattr(u, "model_dump") else dict(u)
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            empty += 1
            continue
        c = choices[0]
        delta = getattr(c, "delta", None)
        content = getattr(delta, "content", None) if delta is not None else None
        if content:
            parts.append(content)
        fr = getattr(c, "finish_reason", None)
        if fr:
            finish = fr
    request_id = None
    try:
        request_id = stream.response.headers.get("x-request-id")
    except Exception:
        pass
    return {"text": "".join(parts).strip(), "finish_reason": finish, "usage": usage, "response_model": model,
            "response_id": rid, "request_id": request_id, "chunks": n, "empty_choices_chunks": empty}


def usage_summary(usage) -> dict:
    u = usage or {}
    d = u.get("completion_tokens_details") or {}
    p = u.get("prompt_tokens_details") or {}
    return {"input": u.get("prompt_tokens"), "output_total": u.get("completion_tokens"),
            "reasoning": d.get("reasoning_tokens"), "cached_input": p.get("cached_tokens"),
            "total": u.get("total_tokens")}


# ───────────────────────── 생성기 ─────────────────────────

class Generator:
    def __init__(self, questions, model, ckpt_path, final_path, client, secrets=(), max_calls=MAX_CALLS,
                 pause=0.0, sleep=time.sleep, strict_ids=True, sdk_version=None):
        self.questions = questions
        self.model = model
        self.ckpt_path, self.final_path = Path(ckpt_path), Path(final_path)
        self.client = client
        self.secrets = tuple(s for s in secrets if s)
        self.max_calls, self.pause, self.sleep = max_calls, pause, sleep
        self.sdk_version = sdk_version
        self.status = None
        self.last_error = None
        self.calls_this_run = 0
        self.prompts = {"rewrite": qr._REWRITE_PROMPT, "hyde": qr._HYDE_PROMPT}
        self.prompt_sha = {k: sha256_text(v) for k, v in self.prompts.items()}
        for p in (self.ckpt_path, self.final_path):
            assert_not_protected(p)
        self.ck = self._load_or_init()

    # --- 체크포인트 ---
    def _expected_meta(self):
        return {"provider": PROVIDER, "model": self.model, "prompt_sha256": self.prompt_sha,
                "max_completion_tokens": MAX_COMPLETION_TOKENS, "timeout_s": TIMEOUT_S, "max_retries": 0,
                "params_not_set": NOT_SET_PARAMS, "questions_sha256": questions_digest(self.questions)}

    def _load_or_init(self):
        exp = self._expected_meta()
        ck = load_json_with_backup(self.ckpt_path)
        if ck is None:
            items = {}
            for q in self.questions:
                items[q["id"]] = {"question": q["question"], "category": q["category"],
                                  **{f: self._new_field() for f in FIELDS}}
            return {"schema_version": SCHEMA_VERSION, "meta": {**exp, "created_at_utc": now_utc().isoformat(timespec="seconds"),
                                                                "sdk_version": self.sdk_version},
                    "calls_total": 0, "items": items, "errors": [], "log": []}
        for k, v in exp.items():
            if ck.get("meta", {}).get(k) != v:
                raise CheckpointMismatch(f"체크포인트의 meta.{k} 가 현재 설정과 다릅니다. 다른 모델/프롬프트/질문의 결과와 섞지 않기 위해 중단합니다.")
        for q in self.questions:
            it = ck["items"].get(q["id"])
            if not it or it["question"] != q["question"]:
                raise CheckpointMismatch(f"{q['id']} 질문 문장이 체크포인트와 다릅니다.")
        return ck

    @staticmethod
    def _new_field():
        return {"status": "pending", "value": None, "attempts": 0, "validation_failures": 0,
                "last_failure": None, "history": []}

    def save(self):
        save_json_atomic(self.ckpt_path, self.ck)

    # --- 한 필드 ---
    def _user_content(self, field, question):
        return f"질문: {question}" if field == "rewrite" else question   # query_rewriter 와 같은 입력 형식

    def _call(self, field, question):
        stream = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": self.prompts[field]},
                      {"role": "user", "content": self._user_content(field, question)}],
            stream=True, stream_options={"include_usage": True},
            max_completion_tokens=MAX_COMPLETION_TOKENS[field])
        return consume_stream(stream)

    def _run_field(self, qid, field):
        item = self.ck["items"][qid]
        f = item[field]
        if f["status"] == "ok":
            return "ok"
        while True:
            if f["validation_failures"] >= MAX_VALIDATION_ATTEMPTS:
                f["status"] = "failed"
                self.ck["log"].append({"id": qid, "field": field, "stop": "validation_failed",
                                       "failures": f["last_failure"], "at_utc": now_utc().isoformat(timespec="seconds")})
                self.save()
                return "failed_validation"
            if self.ck["calls_total"] >= self.max_calls:
                self.ck["log"].append({"id": qid, "field": field, "stop": "call_cap", "max_calls": self.max_calls,
                                       "at_utc": now_utc().isoformat(timespec="seconds")})
                self.save()
                return "abort_cap"
            self.ck["calls_total"] += 1          # 요청 직전에 센다(오류·검증 실패 요청도 포함)
            self.calls_this_run += 1
            f["attempts"] += 1
            f["status"] = "in_progress"
            self.save()
            requested = now_utc()
            t0 = time.time()
            try:
                res = self._call(field, item["question"])
            except Exception as e:               # 429·인증·결제·타임아웃·5xx 등 모든 API 오류: 재시도 없이 중단
                rec = extract_error(e, field, self.secrets)
                rec.update({"id": qid, "request_no": self.ck["calls_total"],
                            "requested_at_utc": requested.isoformat(timespec="seconds"),
                            "elapsed_s": round(time.time() - t0, 2)})
                self.ck["errors"].append(rec)
                f["status"] = "error"
                f["last_error"] = {"exception": rec.get("exception"), "status_code": rec.get("status_code"),
                                   "code": rec.get("code")}
                self.save()
                self.last_error = rec
                return "abort_api_error"
            fails = validate_output(field, item["question"], res["text"], res["finish_reason"])
            hist = {"request_no": self.ck["calls_total"], "requested_at_utc": requested.isoformat(timespec="seconds"),
                    "elapsed_s": round(time.time() - t0, 2), "finish_reason": res["finish_reason"],
                    "response_model": res["response_model"], "response_id": res["response_id"],
                    "request_id": res["request_id"], "usage": usage_summary(res["usage"]),
                    "text_chars": len(res["text"]), "validation_failures": fails,
                    "outcome": "rejected" if fails else "accepted"}
            if fails:
                hist["rejected_text"] = res["text"]       # 분석용으로 거부된 응답만 원문 보관
                f["validation_failures"] += 1
                f["last_failure"] = fails
                f["status"] = "pending"
                f["history"].append(hist)
                self.save()
                continue
            f["value"] = res["text"]
            f["status"] = "ok"
            f["last_failure"] = None
            f["warnings"] = output_warnings(field, res["text"])
            f["history"].append(hist)
            self.save()
            return "ok"

    # --- 전체 실행 ---
    def run(self, limit_questions=None):
        processed = 0
        for q in self.questions:
            item = self.ck["items"][q["id"]]
            if all(item[f]["status"] == "ok" for f in FIELDS):
                continue
            if limit_questions is not None and processed >= limit_questions:
                self.status = "limit"
                return self.status
            for field in FIELDS:
                st = self._run_field(q["id"], field)
                if st != "ok":
                    self.status = st
                    return st
            processed += 1
            if self.pause:
                self.sleep(self.pause)
        self.status = self.finalize()
        return self.status

    def is_complete(self):
        return all(self.ck["items"][q["id"]][f]["status"] == "ok" for q in self.questions for f in FIELDS)

    def progress(self):
        done = {f: sum(1 for q in self.questions if self.ck["items"][q["id"]][f]["status"] == "ok") for f in FIELDS}
        return {"questions": len(self.questions), **done, "calls_total": self.ck["calls_total"]}

    # --- 최종 파일 ---
    def build_final(self):
        out = []
        for q in self.questions:
            it = self.ck["items"][q["id"]]
            last = {f: it[f]["history"][-1] for f in FIELDS}
            out.append({
                "id": q["id"], "question": it["question"], "category": it["category"],
                "rewritten_query": it["rewrite"]["value"], "hyde": it["hyde"]["value"],
                "query_generation": {
                    "provider": PROVIDER, "model": self.model,
                    "generated_at": max(last[f]["requested_at_utc"] for f in FIELDS)[:10],
                    "generated_at_utc": {f: last[f]["requested_at_utc"] for f in FIELDS},
                    "attempts": {f: it[f]["attempts"] for f in FIELDS},
                    "response_model": {f: last[f]["response_model"] for f in FIELDS},
                    "response_id": {f: last[f]["response_id"] for f in FIELDS},
                    "request_id": {f: last[f]["request_id"] for f in FIELDS},
                    "usage": {f: last[f]["usage"] for f in FIELDS},
                    "finish_reason": {f: last[f]["finish_reason"] for f in FIELDS},
                    "max_completion_tokens": MAX_COMPLETION_TOKENS,
                    "prompt_sha256": self.prompt_sha,
                    "params_not_set": NOT_SET_PARAMS,
                    "api": "chat.completions(stream, include_usage)",
                    "sdk_version": self.ck["meta"].get("sdk_version"),
                }})
        return out

    def finalize(self):
        if not self.is_complete():
            return "incomplete"
        if self.final_path.exists():
            self.ck["log"].append({"stop": "final_exists_not_overwritten", "path": str(self.final_path.name),
                                   "at_utc": now_utc().isoformat(timespec="seconds")})
            self.save()
            return "final_exists"
        data = json.dumps(self.build_final(), ensure_ascii=False, indent=2) + "\n"
        with open(self.final_path, "x", encoding="utf-8") as f:     # 이미 있으면 FileExistsError (덮어쓰기 방지)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        self.ck["log"].append({"done": "final_written", "path": str(self.final_path.name),
                               "at_utc": now_utc().isoformat(timespec="seconds")})
        self.save()
        return "complete"


def assert_not_protected(path: Path):
    p = Path(path).resolve()
    if p.name in PROTECTED_NAMES or p.name.startswith("questions_gt"):
        raise ProtectedPathError(f"보호 대상 파일이므로 쓰지 않습니다: {p.name}")


def default_paths(model: str, work_dir: Path, out_dir: Path):
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", model)
    return (Path(work_dir) / f"queries_v2_{safe}.checkpoint.json", Path(out_dir) / f"queries_v2_{safe}.json")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rewrite·HyDE 일괄 생성 (기본 dry-run, 실제 호출은 --execute)")
    ap.add_argument("--questions", default=str(BACKEND_DIR / "eval" / "questions_v2_draft.json"))
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--work-dir", default=str(BACKEND_DIR / "eval"), help="체크포인트 폴더")
    ap.add_argument("--out-dir", default=str(BACKEND_DIR / "eval"), help="최종 결과 폴더")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS)
    ap.add_argument("--pause", type=float, default=0.5, help="질문 사이 대기 초")
    ap.add_argument("--limit-questions", type=int, default=None)
    ap.add_argument("--execute", action="store_true", help="실제 OpenAI API 호출")
    a = ap.parse_args(argv)

    questions = load_questions(Path(a.questions))
    ckpt, final = default_paths(a.model, a.work_dir, a.out_dir)
    for p in (ckpt, final):
        assert_not_protected(p)
    prompt_sha = {"rewrite": sha256_text(qr._REWRITE_PROMPT), "hyde": sha256_text(qr._HYDE_PROMPT)}
    print(f"모델: {a.model} ({PROVIDER}) | 질문 {len(questions)}개 | 최소 요청 {len(questions) * 2}회 | 누적 상한 {a.max_calls}회")
    print(f"체크포인트: {ckpt}\n최종 파일: {final} ({'이미 있음 - 덮어쓰지 않음' if final.exists() else '없음'})")
    print(f"프롬프트 해시: {prompt_sha} | max_completion_tokens: {MAX_COMPLETION_TOKENS} | 타임아웃 {TIMEOUT_S}s | max_retries=0")
    if not a.execute:
        print("dry-run: API 를 호출하지 않았습니다. 실제 생성은 --execute 를 추가하세요.")
        return 0

    import config
    key = config.OPENAI_API_KEY or ""
    if not key:
        print("OPENAI_API_KEY 가 설정되지 않아 중단합니다.")
        return 2
    import openai
    gen = Generator(questions, a.model, ckpt, final, make_client(key), secrets=[key], max_calls=a.max_calls,
                    pause=a.pause, sdk_version=openai.__version__)
    before = gen.ck["calls_total"]
    status = gen.run(limit_questions=a.limit_questions)
    print(f"상태: {status} | 이번 실행 요청 {gen.ck['calls_total'] - before}회 | 누적 {gen.ck['calls_total']}회 | 진행 {gen.progress()}")
    if status == "abort_api_error":
        e = gen.last_error
        print("API 오류:", {k: e.get(k) for k in ("exception", "status_code", "code", "type", "retry_after")})
    return 0 if status in ("complete", "limit", "final_exists") else 1


if __name__ == "__main__":
    sys.exit(main())
