# RI-004-E1 — RRF·키워드 동점 정렬 결정화

관련 문제: [RI-004](../improvement-history.md#ri-004--rrf키워드-동점-정렬의-비결정성) · 실험 목록: [README](README.md)

## 1. 실험 ID 및 제목
RI-004-E1 — RRF 결합과 키워드 SQL의 동점 정렬을 결정적으로 고정하고, 수정 전후의 Hybrid 평가 결과를 비교

## 2. 실험 날짜
- 평가 실행·비교: 2026-10-16 (로컬 결과 파일 시각 12:26~12:29)
- 커밋: 2026-10-17 (`4afa92c`), 테스트 재실행 2026-10-17

## 3. 실험 목적
- 동점 청크의 순서가 실행 환경(해시 시드)에 따라 달라지지 않게 하고, 이 수정이 평가 지표를 바꾸는지 확인한다.

## 4. 발견한 문제
- RRF 후보 id를 `set`으로 순회하고 점수만으로 정렬하며, 키워드 SQL이 `ORDER BY score DESC`만 사용 → 동점 순서가 불안정한 **구조**(코드 분석으로 확인).

## 5. 검증할 가설
- (확인) 정렬 키를 완전하게 지정하면 같은 입력의 결과가 해시 시드와 입력 순서에 관계없이 같다.
- (확인) 점수 계산식을 바꾸지 않으면 점수와 매칭은 수정 전과 같다.
- (측정) 평균 지표 변화는 작을 것이다 — 가설이라기보다 측정 대상이다.

## 6. 실험 환경
- WSL Ubuntu의 Python 3.12.3 venv, PostgreSQL(pgvector 컨테이너 `ragdb`), 문서 14개 / 청크 187개(수정 전후 동일: 로컬 전용 `db_counts_before.txt`, `db_counts_after.txt`)
- 평가 스크립트 `retrieval_eval.py`(`search(top_k=10)` 1회 후 K=5/10), 저장된 `rewritten_query`/`hyde`, 임베딩은 OpenAI `text-embedding-3-small`

## 7. 평가 데이터셋 및 버전
- GT v0 (`eval/questions.json`, 5문항) — 2026-10-16 비교
- GT v1 (`eval/questions_gt_v1.json`) — 2026-10-17 저장 순위 재채점(검색 재실행 없음)

## 8. 변경한 변수
- `vector_store.py`의 정렬 규칙만 변경(RRF: `(−점수, filename, chunk_index, chunk_id)`, 키워드 SQL: `ts_rank DESC, filename COLLATE "C", chunk_index, chunk_id COLLATE "C"`).
- 비교한 세 가지 코드 상태: ① 수정 전(HEAD `2fa05ef`) ② RRF만 수정 ③ RRF + 키워드 수정(최종)

## 9. 고정한 변수
- 점수 계산식(RRF `1/(60+순위)`, 정규화), 후보 수 `top_k×3`, 저장된 쿼리·HyDE 임베딩 입력, DB 내용, 평가 지표, 질문 5개

## 10. 사용한 평가 지표
- Recall@5, Recall@10, MRR, nDCG@5, nDCG@10 (macro 평균, 질문별), Top-10 구성·순서 비교, 단위 테스트

## 11. 실험 결과

**단위 테스트**: 16개 통과(`test_rrf_tie_break.py`, `test_keyword_tie_break.py`), 건너뜀 없음. 해시 시드 간 동일성, 입력 행 순서·LIMIT 변경 불변, 점수·매칭이 수정 전 SQL과 동일함을 포함한다. 2026-10-16 로컬 실행(6.6초)과 2026-10-17 재실행 모두 통과.

**GT v0, macro 평균** (Recall@5 / Recall@10 / MRR / nDCG@5 / nDCG@10, 소수 6자리 원값 반올림)

| 코드 상태 | 방식 | 값 |
|---|---|---|
| ① 수정 전 | vector | 0.536 / 0.743 / 0.900 / 0.631 / 0.666 |
| ① 수정 전 | hybrid | 0.607 / 0.764 / 0.850 / 0.643 / 0.691 (nDCG@10 0.691196) |
| ② RRF만 수정 | hybrid | ①과 동일 |
| ③ 최종 | vector | ①과 동일 |
| ③ 최종 | hybrid | 0.607 / 0.764 / 0.850 / 0.643 / 0.690 (nDCG@10 0.690323) |

- 질문별 차이(절댓값 > 1e-9): q003 hybrid nDCG@10 0.609454 → 0.605086 (−0.004368) 한 건뿐.
- Top-10 순위: ② 대비 ① — q001 9·10위 교체, q002 9·10위 교체. ③ 대비 ① — q001 9·10위 교체, q002 구성 변동 1개·순서 5곳, q003 7·8위 교체(GT 관련도 2 청크 포함), q004 구성 변동 1개·순서 3곳, q005 4·5위 교체.

**GT v1, Hybrid nDCG@10**: 수정 전 코드 0.654, 최종 0.645, 나머지 지표 동일 (GT v1 재채점, 2026-10-17).

## 12. 결과 해석
- **확인된 사실**: 정렬 결정화로 순서 안정성이 확보되었고 점수 계산은 바뀌지 않았다. 평균 지표 변화는 하위 순위(주로 7~10위) 교체와 q003 한 건에 한정된다.
- 이것은 **재현성 개선**이며 검색 성능 향상이 아니다. 5문항 평가의 소규모 한계가 있고, 수정 전 서비스에서 실제로 순서가 얼마나 자주 바뀌었는지는 측정하지 않았다.

## 13. 실제 코드 적용 여부
- **적용됨** — 커밋 `4afa92c` ("fix: make hybrid retrieval ranking deterministic"), `backend/tests/` 추가.

## 14. 남은 문제 및 후속 작업
- 동점 우선순위는 파일명 기준이라 의미적 우선순위가 아니다(후속 필요성 판단 보류).
- 이후 `search()`를 변경할 때 이 테스트를 유지한다.

## 15. 근거 자료 위치
- **[Git]** `backend/services/vector_store.py`, `backend/tests/test_rrf_tie_break.py`, `backend/tests/test_keyword_tie_break.py`, 커밋 `4afa92c`
- **[로컬 전용]** `C:\Users\jaho3\rag_eval_results\2026-10-16\` 의 `comparison_summary.txt`, `regression_tests.txt`, `before_head-code.json`, `rrf-fix-only.json`, `retrieval_eval_after-tiebreak.json`, `code_state.diff`, `db_counts_before.txt`, `db_counts_after.txt`, `gt_v1_offline_eval\offline_eval_results.json`(GT v1 값)
- 수치 확인 상태: 위 파일을 직접 읽어 대조함. 저장소만으로는 재확인할 수 없다.
