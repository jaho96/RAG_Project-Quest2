# RI-002-E1 — Vector-only vs Hybrid 5문항 오프라인 평가 (GT v0 / GT v1)

관련 문제: [RI-002](../improvement-history.md#ri-002--hybrid가-vector-only보다-낮은-평가-점수) · 실험 목록: [README](README.md)

## 1. 실험 ID 및 제목
RI-002-E1 — 같은 입력으로 Vector-only와 Hybrid(Vector + Keyword + RRF)의 Top-10을 얻고, 두 가지 정답 기준(GT v0, GT v1)으로 채점해 비교

## 2. 실험 날짜
- 검색 실행(Top-10 ranking 생성): 2026-10-16 (로컬 결과 `retrieval_eval_after-tiebreak.json`, 12:27)
- GT v1 오프라인 재채점: 2026-10-17 (`offline_eval_results.json`, 02:12; 검색 재실행 없음)

## 3. 실험 목적
- Hybrid가 Vector-only보다 나은지/나쁜지를 정답 기준과 질문별로 확인한다.

## 4. 발견한 문제
- GT v1 기준으로 Hybrid가 Vector-only보다 5개 지표 모두 낮고, GT v0 기준에서는 우열이 다르다([RI-002](../improvement-history.md#ri-002--hybrid가-vector-only보다-낮은-평가-점수)).

## 5. 검증할 가설
- 없음(측정 실험). 사전에 Hybrid 우위를 가정하지 않았다.

## 6. 실험 환경
- `backend/retrieval_eval.py`, WSL Ubuntu Python 3.12.3 venv, PostgreSQL(14문서·187청크), OpenAI 임베딩(HyDE 텍스트), LLM 호출 없음
- 코드 상태: A = 현재 코드(RRF·키워드 동점 정렬 수정 후), C = 수정 전 HEAD(`2fa05ef`) 코드의 순위 (비교용)

## 7. 평가 데이터셋 및 버전
- GT v0: `eval/questions.json` (5문항, 정답 32개: 관련도 2가 22 / 1이 10)
- GT v1: `eval/questions_gt_v1.json` (5문항, 정답 51개: 관련도 2가 28 / 1이 23)
- 저장된 `rewritten_query`/`hyde`: gemini-2.5-flash, 2026-10-05 생성 (두 파일 동일)

## 8. 변경한 변수
- 검색 방식(`mode="vector"` vs `"hybrid"`), 정답 기준(GT v0 vs GT v1)

## 9. 고정한 변수
- 질문 5개, 저장 쿼리·HyDE 임베딩, DB, 코드(A), 질문·방식별 `search(top_k=10)` 1회 후 K=5/10 cutoff, 지표 정의(Recall@K·MRR은 관련도 2만 정답, nDCG는 0/1/2 linear gain)

## 10. 사용한 평가 지표
- Recall@5, Recall@10, MRR, nDCG@5, nDCG@10 (macro = 질문 5개의 산술평균)

## 11. 실험 결과

**macro 평균** (Recall@5 / Recall@10 / MRR / nDCG@5 / nDCG@10)

| 방식 | GT v1 | GT v0 |
|---|---|---|
| Vector-only | 0.555 / 0.676 / 0.750 / 0.637 / 0.678 | 0.536 / 0.743 / 0.900 / 0.631 / 0.666 |
| Hybrid + RRF | 0.526 / 0.650 / 0.600 / 0.586 / 0.645 | 0.607 / 0.764 / 0.850 / 0.643 / 0.690 |
| 차이 (Hybrid − Vector) | −0.029 / −0.026 / −0.150 / −0.051 / −0.033 | +0.071 / +0.021 / −0.050 / +0.012 / +0.024 |

**질문별, GT v1** (관련도 2 정답 수)

| 질문 | rel2 | Vector | Hybrid |
|---|---:|---|---|
| q001 | 1 | 1.000 / 1.000 / 1.000 / 0.562 / 0.643 | 1.000 / 1.000 / 0.500 / 0.635 / 0.735 |
| q002 | 6 | 0.333 / 0.500 / 1.000 / 0.626 / 0.634 | 0.333 / 0.667 / 1.000 / 0.553 / 0.668 |
| q003 | 7 | 0.286 / 0.571 / 0.250 / 0.554 / 0.678 | 0.143 / 0.429 / 0.250 / 0.466 / 0.571 |
| q004 | 13 | 0.154 / 0.308 / 0.500 / 0.445 / 0.437 | 0.154 / 0.154 / 0.250 / 0.277 / 0.251 |
| q005 | 1 | 1.000 (전 지표) | 1.000 (전 지표) |

**질문별, GT v0** (관련도 2 정답 수: q001 2, q002 4, q003 7, q004 8, q005 1)

| 질문 | Vector | Hybrid |
|---|---|---|
| q001 | 0.500 / 1.000 / 1.000 / 0.477 / 0.615 | 1.000 / 1.000 / 1.000 / 0.778 / 0.863 |
| q002 | 0.500 / 0.500 / 1.000 / 0.592 / 0.617 | 0.500 / 1.000 / 1.000 / 0.592 / 0.791 |
| q003 | 0.429 / 0.714 / 1.000 / 0.723 / 0.690 | 0.286 / 0.571 / 1.000 / 0.570 / 0.605 |
| q004 | 0.250 / 0.500 / 0.500 / 0.360 / 0.408 | 0.250 / 0.250 / 0.250 / 0.277 / 0.192 |
| q005 | 1.000 (전 지표) | 1.000 (전 지표) |

**q004 순위 관찰** (현재 코드, 저장 순위): Vector Top-10과 Hybrid Top-10의 공통 청크 7개, 각각에만 3개. Vector는 `#15`(2위), `#16`(4위)를 포함하나 Hybrid Top-10에는 없음. 자세한 내용은 [RI-001-E1](RI-001-E1-q004-keyword-diagnosis.md).

## 12. 결과 해석
- **확인된 사실**: 같은 검색 순위라도 GT 기준에 따라 Vector/Hybrid의 우열이 바뀐다(GT v1: Vector 우위, GT v0: Hybrid가 Recall·nDCG 우위·MRR 열세).
- q003·q004의 차이가 평균을 크게 좌우한다. q004는 정답이 13개(GT v1)라 Recall@5의 이론적 상한이 5/13≈0.385이다.
- **q003에서 Hybrid가 낮아진 원인은 분석하지 않았다(확인되지 않음).**
- **한계**: 질문 5개, 모델 판정 GT, 정답 개수가 질문마다 1~13으로 다름, 코퍼스가 187청크라 Top-10이 전체의 약 5%. GT v0와 v1 사이의 점수는 정답 기준이 달라 성능 변화로 해석하지 않는다. 검색 품질 지표이며 최종 답변 품질이 아니다.

## 13. 실제 코드 적용 여부
- 해당 없음(평가 실험). 검색 코드·평가 코드·GT 변경 없음.

## 14. 남은 문제 및 후속 작업
- 30문항 Baseline 평가([RI-011](../improvement-history.md#ri-011--평가셋-30문항-확장과-baseline-측정)) — **아직 실행되지 않음, 결과 없음**
- 서비스 설정(`top_k=7`)에서의 평가 ([RI-010](../improvement-history.md#ri-010--평가-조건과-서비스-조건의-차이))

## 15. 근거 자료 위치
- **[Git]** `backend/retrieval_eval.py`, `backend/eval/questions.json`, `backend/eval/questions_gt_v1.json`, `backend/eval/README.md`
- **[로컬 전용]** `C:\Users\jaho3\rag_eval_results\2026-10-16\gt_v1_offline_eval\offline_eval_results.json`, `offline_eval_summary.md`, `offline_eval_details.csv`, `offline_eval.py`; `retrieval_eval_after-tiebreak.json`, `before_head-code.json`; `q004_retrieval_comparison.md`
- 수치 확인 상태: `offline_eval_results.json`의 macro·질문별 값을 직접 읽어 대조함(차이 열은 이 문서 작성 시 계산). 저장소만으로는 재확인 불가.
