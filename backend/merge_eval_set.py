"""평가 질문 + 생성된 Rewrite·HyDE + Ground Truth 를 retrieval_eval.py 입력 형식으로 병합한다.

세 입력은 서로 다른 파일로 따로 관리한다(쿼리 생성 결과와 GT 판정 결과를 분리).
  --questions  eval/questions_v2_draft.json              (id, question, category, ...)
  --queries    eval/queries_v2_<model>.json              (generate_queries.py 최종 파일: rewritten_query, hyde, query_generation)
  --gt         GT 파일 (id 별 relevant_chunks; questions_gt_v1.json 과 같은 모양이면 된다)
  --output     병합 결과 (이미 있으면 덮어쓰지 않고 거부)

검증: ID·질문 문장이 세 파일에서 모두 같아야 하고, 질문마다 rewritten_query/hyde 가 비어 있지 않아야 하며,
relevant_chunks 가 비어 있지 않고 각 항목에 chunk_id, relevance(1 또는 2), filename, chunk_index 가 있어야 한다.
이 도구는 GT 를 만들거나 바꾸지 않는다. 입력 파일은 읽기만 한다.

사용 (backend 폴더에서)
  python merge_eval_set.py --queries eval/queries_v2_gpt-5.6-terra.json --gt <GT 파일> --output eval/questions_v2_eval_gpt-5.6-terra.json
  python retrieval_eval.py --questions eval/questions_v2_eval_gpt-5.6-terra.json
"""
import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
PROTECTED_NAMES = {"questions.json", "questions_gt_v1.json", "questions_v2_draft.json"}


class MergeError(Exception):
    pass


def _load_list(path, what):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise MergeError(f"{what} 파일은 배열이어야 합니다: {path}")
    by_id = {}
    for q in data:
        qid = q.get("id")
        if not isinstance(qid, str):
            raise MergeError(f"{what}: id 누락")
        if qid in by_id:
            raise MergeError(f"{what}: ID 중복 {qid}")
        by_id[qid] = q
    return data, by_id


def merge(questions_path, queries_path, gt_path):
    qs, qs_by = _load_list(questions_path, "질문")
    _, qr_by = _load_list(queries_path, "쿼리")
    _, gt_by = _load_list(gt_path, "GT")
    ids = [q["id"] for q in qs]
    for name, by in (("쿼리", qr_by), ("GT", gt_by)):
        missing, extra = [i for i in ids if i not in by], [i for i in by if i not in qs_by]
        if missing or extra:
            raise MergeError(f"{name} 파일의 ID 가 질문 파일과 다릅니다: 없음={missing}, 추가={extra}")
    out = []
    for q in qs:
        qid = q["id"]
        for name, src in (("쿼리", qr_by[qid]), ("GT", gt_by[qid])):
            if "question" in src and src["question"] != q["question"]:
                raise MergeError(f"{qid}: {name} 파일의 질문 문장이 질문 파일과 다릅니다")
        rw, hy = qr_by[qid].get("rewritten_query"), qr_by[qid].get("hyde")
        if not (isinstance(rw, str) and rw.strip() and isinstance(hy, str) and hy.strip()):
            raise MergeError(f"{qid}: rewritten_query/hyde 가 비어 있습니다")
        rel = gt_by[qid].get("relevant_chunks")
        if not isinstance(rel, list) or not rel:
            raise MergeError(f"{qid}: relevant_chunks 가 비어 있습니다")
        for c in rel:
            if not (isinstance(c.get("chunk_id"), str) and c.get("relevance") in (1, 2)
                    and isinstance(c.get("filename"), str) and isinstance(c.get("chunk_index"), int)):
                raise MergeError(f"{qid}: relevant_chunks 항목 형식 오류 {c!r:.100}")
        out.append({"id": qid, "question": q["question"], "category": q.get("category"),
                    "source_group": q.get("source_group"),
                    "rewritten_query": rw, "hyde": hy,
                    "query_generation": qr_by[qid].get("query_generation"),
                    "relevant_chunks": rel})
    return out


def write_new(out_path, data):
    out_path = Path(out_path)
    if out_path.name in PROTECTED_NAMES or out_path.name.startswith("questions_gt"):
        raise MergeError(f"보호 대상 파일 이름입니다: {out_path.name}")
    with open(out_path, "x", encoding="utf-8") as f:      # 이미 있으면 FileExistsError
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", default=str(BACKEND_DIR / "eval" / "questions_v2_draft.json"))
    ap.add_argument("--queries", required=True)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--output", required=True)
    a = ap.parse_args(argv)
    try:
        data = merge(a.questions, a.queries, a.gt)
        write_new(a.output, data)
    except (MergeError, FileExistsError) as e:
        print(f"병합 실패: {e}")
        return 1
    print(f"병합 완료: 질문 {len(data)}개 -> {a.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
