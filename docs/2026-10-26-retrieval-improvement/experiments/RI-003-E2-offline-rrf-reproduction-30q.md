# RI-003-E2 — 30문항 진단 데이터 확보와 오프라인 RRF 재현 검증

> 이 문서는 **성능 개선 실험이 아니라 재현 검증**이다. 저장된 Vector·Keyword 후보 순위만으로 현행 RRF를 다시 계산해 실제 Hybrid 결과와 같은지 확인했다. 이 검증이 통과해야 이후 가중치·k 실험([E3](RI-003-E3-rrf-weights-offline.md), [E4](RI-003-E4-rrf-k-offline.md))을 신뢰할 수 있다.

## 1. 실험 ID 및 제목
RI-003-E2 — 나머지 28문항 진단 실행과 30문항 오프라인 RRF 재현 검증

## 2. 실험 날짜
2026-11-02

## 3. 실험 목적
(1) q009·q029를 제외한 28문항의 Vector·Keyword 후보를 확보해 30문항 진단 데이터를 완성한다. (2) 저장된 후보 순위만으로 현행 RRF(k=60, 깊이 30, 가중치 1.0/1.0, 기존 동점 규칙)를 오프라인에서 재계산해 Baseline Hybrid Top-10과 5개 지표를 정확히 재현할 수 있는지 검증한다.

## 4. 발견한 문제
Baseline 평가 로그에는 벡터 11~30위와 키워드 후보가 없어 RRF 변형 실험이 불가능했다([RI-011-E1](RI-011-E1-gt-v2-30q-provisional-baseline.md) 14절).

## 5. 검증할 가설
"저장된 상위 30개 후보 순위와 동점 키(파일명·청크 번호)만으로 현행 Hybrid를 비트 단위로 재현할 수 있다." 재현에 실패하면 이후 실험을 하지 않는다는 기준을 사전에 정했다.

## 6. 실험 환경
| 항목 | 값 |
|---|---|
| 28문항 진단 실행 | 2026-11-02 22:23~22:24, [RI-003-E1](RI-003-E1-search-diagnostics-q009-q029.md)의 진단 옵션, `--ids`로 q009·q029 제외 28개. 키워드 분기 `ok` 28/28, 진단 검증 문제 0건, 진단 Hybrid Top-10 = 반환 Top-10 28/28 |
| 임베딩 API | **28회** (질문당 1회, 래퍼가 상한 28회를 강제하고 SDK 자동 재시도를 끔). q009·q029는 재호출하지 않음. 외부 LLM 호출 없음 |
| 오프라인 재계산 | `backend/rrf_offline.py` [미커밋]. 입력은 JSON뿐이며 DB·임베딩·LLM·`search()`를 호출하지 않는다 |
| 동점 키 | 진단 JSON에는 `filename`·`chunk_index`가 없어 `chunk_sort_keys.json`을 별도 사용(아래 11-2) |
| 코드 | HEAD `3fa780a` + 미커밋 변경. `rrf_offline.py` `4c151ae6bc52f0c0`, `retrieval_eval.py` `7d1c833d355cdc92`. 테스트 `backend/tests/test_rrf_offline.py` 12개 + 기존 → 65개 통과 (30문항 재현 테스트는 환경 변수 `RAG_EVAL_RESULTS_DIR`에 외부 결과 폴더를 지정했을 때만 실행, 미설정이면 건너뜀) |

## 7. 평가 데이터셋 및 버전
GT v2 잠정 스냅샷(`f83de90c86bceec6`), 병합본(`16a552ba5c213ded`), 30문항 — Baseline과 같은 파일. 진단 파일 두 개를 질문 ID로 합친다: q009·q029용 + 28문항용.

## 8. 변경한 변수
없음. 재현 검증이므로 현행 설정만 사용했다.

## 9. 고정한 변수
RRF `k=60`, 후보 깊이 30, Vector 가중치 1.0 / Keyword 가중치 1.0, 최종 Top-10, 동점 `(-점수, filename, chunk_index, chunk_id)`, 점수 누적 순서(Vector 항 → Keyword 항, 0.0에서 시작).

## 10. 사용한 평가 지표
Recall@5/10, MRR@10, nDCG@5/10 — `retrieval_eval.compute_metrics`를 그대로 import해 사용.

## 11. 실험 결과

### 11-1. 재현 검증 (모두 통과)
| 비교 | 결과 |
|---|---|
| 오프라인 RRF Top-10 vs 진단 JSON의 Hybrid Top-10 (청크 ID·순위) | **30/30 일치** |
| 오프라인 RRF Top-10 vs 기존 Baseline Hybrid Top-10 | **30/30 일치** |
| 오프라인 RRF 전체 순서·점수 vs 진단 JSON의 RRF 표(후보 전체) | 30/30 일치 (점수 비트 단위 동일) |
| 질문별 5개 지표 vs Baseline Hybrid | 30문항 모두 정확히 같음 |
| 30문항 macro 평균 vs Baseline | 차이 0 (평균은 기존 평가 코드와 같은 내장 `sum / n`으로 계산) |
| 진단 Vector 후보 상위 10 vs Baseline Vector-only Top-10 | 30/30 일치 (입력 데이터 일치 확인) |

- 동점 처리 점검: RRF 상위 11위 안에 같은 점수가 붙은 인접 쌍이 7개 질문에 8쌍 있었고(예: q009 10·11위), 모두 재현됐다. 동점 규칙이 실제로 검증에 쓰였다.
- 이 결과는 **재현성 검증**이며 검색 성능이 개선되었다는 뜻이 아니다.

### 11-2. `chunk_sort_keys.json`을 쓴 이유와 DB 접근
- 동점 정렬 키 `(filename, chunk_index)`가 진단 JSON에 없다. 청크 번호는 `chunk_id` 접미사에서 알 수 있지만 `filename`은 알 수 없어, 점수가 같은 서로 다른 문서의 청크를 재현할 수 없다.
- 그래서 **읽기 전용 SELECT 1회**로 `chunk_id`, `filename`, `chunk_index` 187행만 내보냈다(본문·임베딩 제외, `document_chunks` 전체). 이것이 이 단계의 유일한 DB 접근이며, 재계산 자체는 DB를 쓰지 않는다. 내보내기는 지정된 "재계산 단계에서 DB 호출 금지"와 별개로 수행한 사전 준비임을 밝힌다.

### 11-3. 입력 결합 조건
`rrf_offline.merge_diagnostics`는 두 진단 파일이 모두 `completed`이고 질문·GT 스냅샷 해시와 검색 파라미터가 같으며 질문 ID가 겹치지 않고 모든 기록이 `ok`이며 검증 문제가 없을 때만 합친다. 단위 테스트가 각 거부 조건을 확인한다.

## 12. 결과 해석
- **확인된 사실**: 현행 Hybrid는 저장된 Vector·Keyword 상위 30 순위와 동점 키만으로 30문항 모두 정확히 재현된다. 따라서 이 데이터로 RRF 변형을 오프라인에서 비교하는 것이 유효하다.
- **한계**: 재현은 "후보 30개 이내"에서만 보장된다. 후보 깊이를 30보다 크게 하는 실험은 저장된 후보가 부족해 재진단이 필요하다. 임베딩이 호출마다 미세하게 달라지는지는 확인하지 못했으나 이번 재호출에서는 Top-10이 모두 같았다.

## 13. 실제 코드 적용 여부
서비스 검색 코드 변경 없음. 평가·오프라인 도구(`rrf_offline.py`)만 추가했고 **미커밋**이다.

## 14. 남은 문제 및 후속 작업
- 이후 실험에서 사용: [RI-003-E3](RI-003-E3-rrf-weights-offline.md), [RI-003-E4](RI-003-E4-rrf-k-offline.md).
- 후보 깊이 변형은 재진단(깊이 확대 시) 또는 저장된 후보 안의 축소만 가능하다. 미실험.

## 15. 근거 자료 위치
[로컬 전용] `<rag_eval_results>/2026-11-02-diag-28q-rrf-repro/`

| 파일 | SHA-256 앞 16자 |
|---|---|
| `retrieval_diagnostics_28q.json` | `debe0f89a68f34fb` |
| `retrieval_eval_result_28q.json` (28문항 Vector/Hybrid 지표·Top-10) | `38e020cd53f945ec` |
| `chunk_sort_keys.json` | `9f31fa1db22c1186` |
| `rrf_offline_verify_30q.json` (재현 검증 결과) | `c57c699df27506e0` |
| `console_28q.txt` (임베딩 호출 28회 기록 포함) | `97bb3cdf224f2dc6` |

[Git] 미커밋 `backend/rrf_offline.py`, `backend/tests/test_rrf_offline.py`. 파일 해시 전체와 재계산 검증은 [results/README.md](../results/README.md).
