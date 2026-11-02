"""검색 후보·RRF 진단 기록 도구 (평가 전용, 기본 비활성)

retrieval_eval.py 를 `--diagnostics-output <경로>` 와 함께 실행할 때만 쓰인다. 이 모듈은 DB·네트워크를 쓰지 않는다.

기록하는 것 (질문마다)
- Vector 후보: 상위 top_k×3 (평가 top_k=10 이면 30개)의 순위, chunk_id, 코사인 유사도
- Keyword 후보: 같은 깊이의 순위, chunk_id, ts_rank 점수, 사용한 Rewrite 질의, 분기 상태
  (ok / empty_result(정상 실행했지만 결과 없음) / sql_error(예외, 벡터만 사용) / empty_query / not_run)
- RRF 결합: 후보 전체의 vector_rank, keyword_rank, RRF 점수(정규화 전·후), 결합 후 순위, Top-K 포함 여부
- 일치 점검: Hybrid 반환 Top-K 와 RRF 상위 K, Vector-only 반환 Top-K 와 Vector 후보 상위 K

저장하지 않는 것: 청크 본문, HyDE 본문(길이와 SHA-256 만), API 키, 개인 정보.

이 모듈은 검색 결과를 바꾸지 않는다. 후보는 search(..., diagnostics=dict) 가 이미 가져온 값을 그대로 옮겨 적은 것이다.
"""

import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SCHEMA_VERSION = 1
BACKEND_DIR = Path(__file__).resolve().parent
_FORBIDDEN_KEYS = {"content", "text", "hyde", "api_key", "authorization"}


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def git_head(cwd=BACKEND_DIR) -> str | None:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(cwd), capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None
    except Exception:
        return None


def mask_message(msg: str, limit: int = 300) -> str:
    """예외 메시지에서 키처럼 보이는 문자열을 가리고 길이를 제한한다."""
    s = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-***", str(msg))
    s = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{10,}", r"\1***", s)
    return s.strip().splitlines()[0][:limit] if s.strip() else ""


def question_record(qid: str, *, rewritten_query: str, hyde: str, diag: dict,
                    hybrid_ids: list[str], vector_only_ids: list[str]) -> dict:
    """한 질문의 진단 기록을 만든다. diag 는 search(mode='hybrid', diagnostics=...) 가 채운 dict 이다."""
    top_k = diag["top_k"]
    vec = diag["vector"]["candidates"]
    rrf = diag["rrf"]
    rrf_top = [r["chunk_id"] for r in rrf["results"][:top_k]]
    kw = diag["keyword"]
    return {
        "id": qid,
        "status": "ok",
        "top_k": top_k,
        "fetch": diag["fetch"],
        "rewritten_query": rewritten_query,
        "hyde_sha256": hashlib.sha256(hyde.encode("utf-8")).hexdigest(),
        "hyde_chars": len(hyde),
        "vector": {"status": diag["vector"]["status"], "n_candidates": len(vec), "candidates": vec},
        "keyword": {
            "status": kw["status"],
            "empty_result": kw["status"] == "empty_result",
            "query_text": kw["query_text"], "keyword_query": kw["keyword_query"], "error": kw["error"],
            "n_candidates": len(kw["candidates"]), "candidates": kw["candidates"],
        },
        "rrf": rrf,
        "consistency": {
            "hybrid_top_k_equals_rrf_top_k": list(hybrid_ids) == rrf_top,
            "vector_only_top_k_equals_vector_candidates_top_k":
                list(vector_only_ids) == [c["chunk_id"] for c in vec[:top_k]],
        },
        "returned": {"hybrid_top_k": list(hybrid_ids), "vector_only_top_k": list(vector_only_ids)},
    }


def failed_question_record(qid: str, error: BaseException) -> dict:
    return {"id": qid, "status": "failed", "error": {"type": type(error).__name__, "message": mask_message(error)}}


def validate_record(rec: dict) -> list[str]:
    """진단 기록의 내부 일관성을 검사하고 문제 목록을 돌려준다 (빈 목록이면 통과)."""
    if rec.get("status") != "ok":
        return [] if rec.get("status") == "failed" and rec.get("error") else ["status 가 ok/failed 가 아님"]
    problems = []
    k = rec["rrf"]["k"]
    for name in ("vector", "keyword"):
        ranks = [c["rank"] for c in rec[name]["candidates"]]
        if ranks != list(range(1, len(ranks) + 1)):
            problems.append(f"{name} 순위가 1..n 연속이 아님")
        if rec[name]["n_candidates"] != len(ranks):
            problems.append(f"{name}.n_candidates 불일치")
        ids = [c["chunk_id"] for c in rec[name]["candidates"]]
        if len(ids) != len(set(ids)):
            problems.append(f"{name} chunk_id 중복")
    if len(rec["vector"]["candidates"]) > rec["fetch"] or len(rec["keyword"]["candidates"]) > rec["fetch"]:
        problems.append("후보 수가 fetch(top_k×3)를 넘음")
    vr = {c["chunk_id"]: c["rank"] for c in rec["vector"]["candidates"]}
    kr = {c["chunk_id"]: c["rank"] for c in rec["keyword"]["candidates"]}
    results = rec["rrf"]["results"]
    if [r["rank"] for r in results] != list(range(1, len(results) + 1)):
        problems.append("RRF 순위가 1..n 연속이 아님")
    if {r["chunk_id"] for r in results} != set(vr) | set(kr):
        problems.append("RRF 후보가 Vector ∪ Keyword 와 다름")
    for r in results:
        want = sum(1 / (k + x) for x in (vr.get(r["chunk_id"]), kr.get(r["chunk_id"])) if x is not None)
        if abs(r["rrf_score"] - want) > 1e-12:
            problems.append(f"RRF 점수 불일치 {r['chunk_id']}")
            break
        if r["vector_rank"] != vr.get(r["chunk_id"]) or r["keyword_rank"] != kr.get(r["chunk_id"]):
            problems.append(f"순위 불일치 {r['chunk_id']}")
            break
    if sum(1 for r in results if r["in_top_k"]) != min(rec["top_k"], len(results)):
        problems.append("in_top_k 개수가 top_k 와 다름")
    if rec["keyword"]["status"] == "ok" and not rec["keyword"]["candidates"]:
        problems.append("keyword status=ok 인데 후보 없음")
    if rec["keyword"]["status"] == "empty_result" and rec["keyword"]["candidates"]:
        problems.append("keyword status=empty_result 인데 후보 있음")
    if rec["keyword"]["status"] == "sql_error" and not rec["keyword"]["error"]:
        problems.append("keyword status=sql_error 인데 error 없음")
    if not all(rec["consistency"].values()):
        problems.append("검색 반환 Top-K 와 진단 기록이 일치하지 않음")
    problems += [f"금지 키 포함: {key}" for key in _find_forbidden(rec)]
    return problems


def _find_forbidden(obj, path="") -> list[str]:
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key.lower() in _FORBIDDEN_KEYS:
                found.append(path + "/" + key)
            found += _find_forbidden(value, path + "/" + key)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            found += _find_forbidden(value, f"{path}[{i}]")
    return found


def build_run_document(records: list[dict], *, run_status: str, questions_path, gt_snapshot_path=None,
                       search_params: dict, extra_files: dict | None = None, failure: dict | None = None) -> dict:
    """질문별 기록과 실행 메타데이터(시각, Git HEAD, 입력 파일 해시, 검색 파라미터, 상태)를 하나의 문서로 묶는다."""
    now = datetime.datetime.now().astimezone()
    files = {"questions": questions_path}
    if gt_snapshot_path:
        files["gt_snapshot"] = gt_snapshot_path
    files.update(extra_files or {})
    return {
        "schema_version": SCHEMA_VERSION,
        "purpose": "retrieval candidates and RRF diagnostics (Vector/Keyword top_k*3 candidates, RRF combination)",
        "run_status": run_status,
        "failure": failure,
        "created_at_local": now.isoformat(timespec="seconds"),
        "created_at_utc": now.astimezone(datetime.timezone.utc).isoformat(timespec="seconds"),
        "git_head": git_head(),
        "python": sys.version.split()[0],
        "inputs": {name: {"path": str(Path(p)), "sha256": sha256_file(p)} for name, p in files.items()},
        "search_params": search_params,
        "n_questions": len(records),
        "n_ok": sum(1 for r in records if r.get("status") == "ok"),
        "questions": records,
    }


def write_new_json(path, obj) -> None:
    """이미 있는 파일은 덮어쓰지 않는다 ('x' 모드)."""
    with open(path, "x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
