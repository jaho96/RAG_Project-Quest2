# GT v2 30문항 개별 평가 결과 (CSV/JSON)

30문항(q001~q030)의 **질문별 지표**를 실험 문서의 평균 표와 별도로 보존한다. 평균만으로는 질문 하나가 결과를 좌우하는지 알 수 없기 때문이다.

> **GT v2는 잠정 평가 데이터다**(모델 판정, 경계 78쌍 미확정, q023 승인 변경 미반영, 사람 검증 없음). 아래 수치는 확정된 성능이 아니며 5문항 GT v0/v1 결과와 직접 비교하지 않는다. 자세한 한계: [../gt-v2-construction-and-criteria.md](../gt-v2-construction-and-criteria.md).

## 파일

| 파일 | 행 수 | 내용 |
|---|---|---|
| [gt_v2_30q_per_question_metrics.csv](gt_v2_30q_per_question_metrics.csv) | 330 + 헤더 | 질문 30개 × 11개 설정(Baseline의 Vector-only·Hybrid 2, 가중치 4, k 5)의 5개 지표, 기준 대비 변화량, nDCG@10 기준 결과 |
| [gt_v2_30q_macro_summary.csv](gt_v2_30q_macro_summary.csv) | 11 + 헤더 | 설정별 30문항 macro 평균, 기준 대비 변화량, 개선·동일·악화 질문 수, Hybrid Top-10 구성(교집합/Vector 전용/Keyword 전용 칸 수) |
| [gt_v2_q009_q029_gt_chunk_ranks.csv](gt_v2_q009_q029_gt_chunk_ranks.csv) | 72 + 헤더 | q009·q029의 정답 청크별 Vector 순위, Keyword 순위, 설정별 RRF 순위, Top-10 포함 여부 |
| [gt_v2_experiments_manifest.json](gt_v2_experiments_manifest.json) | - | 원본 결과 파일의 위치·SHA-256, CSV 해시, 원본 대조 검증 결과(32개 항목) |

## `gt_v2_30q_per_question_metrics.csv` 컬럼

| 컬럼 | 설명 |
|---|---|
| `experiment` | `baseline_gtv2`(Vector-only vs Hybrid), `rrf_weights`(가중치 실험), `rrf_k`(k 실험) |
| `setting` | 아래 "설정 이름" 표 |
| `retrieval_mode` | `vector` 또는 `hybrid` |
| `question_id`, `category` | q001~q030, 유형(concept/method/term/compare/colloquial/composite) |
| `recall_at_5`, `recall_at_10` | 관련도 2점만 정답 |
| `mrr_at_10` | 질문별 RR(첫 2점 정답 순위의 역수), 같은 Top-10 ranking |
| `ndcg_at_5`, `ndcg_at_10` | 0/1/2 graded, linear gain |
| `delta_*` | `reference` 설정 대비 변화량 (기준 설정 행은 빈칸) |
| `outcome` | nDCG@10 변화량 기준 `improved`(> +1e-12) / `same`(±1e-12) / `worse`(< −1e-12). 기준 설정 행은 `reference` |
| `reference` | 비교 기준 설정 (`vector_only`, `baseline_v1.0_k1.0`, `k60`) |

설정 이름

| experiment | setting | 의미 | 기준(`reference`) |
|---|---|---|---|
| `baseline_gtv2` | `vector_only` | Vector-only(HyDE 임베딩) | (기준) |
| `baseline_gtv2` | `hybrid_k60_v1.0_k1.0` | 현행 Hybrid: k=60, 깊이 30, 가중치 1.0/1.0 | `vector_only` |
| `rrf_weights` | `baseline_v1.0_k1.0` | 가중치 Baseline (Hybrid와 같은 값) | (기준) |
| `rrf_weights` | `A_v1.5_k1.0`, `B_v2.0_k1.0`, `C_v1.0_k1.5` | Vector/Keyword 가중치 | `baseline_v1.0_k1.0` |
| `rrf_k` | `k10`, `k20`, `k40`, `k80` | RRF 상수 k (가중치 1.0/1.0, 깊이 30) | `k60` |
| `rrf_k` | `k60` | k Baseline (Hybrid와 같은 값) | (기준) |

`hybrid_k60_v1.0_k1.0`, `baseline_v1.0_k1.0`, `k60`은 같은 검색 결과이며 질문별로 정확히 같은 값이다(검증 항목에 포함). 실험별 비교를 한 파일에서 필터링하기 쉽도록 각각 따로 두었다.

Excel/Python에서 읽는 예: `pandas.read_csv(path)` 후 `experiment == "rrf_weights"`로 필터. 파일은 UTF-8, 쉼표 구분, LF 줄바꿈. 한글은 `document`(문서 이름) 컬럼에만 있다.

## 원본과 대조한 검증 (2026-11-03)

모든 점수는 기존 결과 JSON에서 가져온 뒤, 저장된 Vector·Keyword 후보에서 `rrf_offline.fuse()`와 `retrieval_eval.compute_metrics`로 **독립적으로 다시 계산**해 비교했다. 외부 API·DB는 쓰지 않았다.

| 검증 | 결과 |
|---|---|
| 질문 ID가 q001~q030 30개 | 통과 |
| 가중치 4 + k 5 = 9개 설정 × 30문항 × 5지표를 다시 계산한 값 vs 저장된 값 | 최대 절대 차이 **0** |
| 행 수 60 + 120 + 150 = 330 | 통과 |
| Hybrid(Baseline) = 가중치 Baseline = k60 (질문별 5지표 정확 일치) | 통과 |
| CSV에서 다시 낸 macro 평균 vs 각 실험 JSON의 macro 평균 (Baseline 2 + 가중치 4 + k 5) | 최대 절대 차이 **0** |
| 개선·동일·악화 질문 수 vs 실험 JSON | 가중치 A 10/12/8, B 11/10/9, C 8/16/6, k10 6/20/4, k20 3/26/1, k40 3/27/0, k80 1/26/3 모두 일치. Baseline Hybrid−Vector 13/6/11 일치 |
| 5개 지표별 질문 단위 개선/동일/악화 vs [RI-011-E1](../experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md) 표 | Recall@5 5/22/3, Recall@10 5/19/6, MRR@10 7/17/6, nDCG@5 13/10/7, nDCG@10 13/6/11 모두 일치 |
| 문서에 적은 macro 값(소수 3자리) vs 계산값 | Vector-only 0.655/0.764/0.756/0.669/0.710, Hybrid 0.686/0.752/0.767/0.704/0.716 일치 |
| q009·q029 정답 청크 RRF 순위를 다시 계산한 값 vs 저장된 값 | 불일치 없음 |
| GT 분포: 판정 파일 30개의 점수를 직접 집계 | 5,610건, 0점 5,390 / 1점 96 / 2점 124, 해시가 매니페스트와 일치. 스냅샷 양성 220건(96/124) 일치 |

반올림 표시(소수 3~4자리)와 실제 계산 차이는 구분했다. 위 "최대 절대 차이 0"은 부동소수점 값 자체가 같다는 뜻이다.

### 확인하지 못한 항목
- **Bootstrap 95% 구간은 같은 값으로 재현하지 못했다.** [RI-011-E1](../experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md)에 적힌 구간(예: nDCG@10 −0.069 ~ +0.079)은 기존 Baseline 보고서의 값이며, 원래 리샘플링 코드와 난수 구현을 찾지 못했다. 같은 시드(20261102)로 질문 단위 대응 부트스트랩(10,000회)을 두 가지 난수 구현으로 다시 해 보면 비슷하지만 같지는 않은 구간(경계 차이 최대 약 0.005)이 나오며 **모든 구간이 0을 포함한다는 결론은 같다.** 매니페스트의 `bootstrap_ci_check`에 다시 계산한 값을 남겼다. 이 구간은 탐색적 참고값으로만 읽는다.
- 경계 78쌍 중 신규 17쌍의 재집계(기존 61쌍은 판정 파일의 `borderline` 표시로 확인).

## 원본 위치 (저장소에 복사하지 않음)

`<rag_eval_results>`는 개발자 PC의 로컬 결과 폴더다. 이 폴더가 없으면 CSV의 원본 대조는 재현할 수 없다.

| 폴더 | 이 CSV와의 관계 |
|---|---|
| `2026-11-02-baseline-gtv2-provisional` | Vector-only·Hybrid 질문별 지표(`retrieval_eval_result.json`), GT 스냅샷, 질문 병합본 |
| `2026-11-02-diag-q009-q029`, `2026-11-02-diag-28q-rrf-repro` | Vector·Keyword 후보와 RRF 표(재계산 입력), `chunk_sort_keys.json` |
| `2026-11-02-rrf-weights-offline` | 가중치 실험 질문별 지표 |
| `2026-11-02-rrf-k-offline` | k 실험 질문별 지표 |

각 파일의 SHA-256은 [gt_v2_experiments_manifest.json](gt_v2_experiments_manifest.json)의 `sources_outside_repo`에 있다.

## 재생성 방법

CSV는 위 원본 JSON에서 만든 **파생 자료**다. 생성 과정(일회성 스크립트, 저장소에 넣지 않음): ① Baseline 결과의 `metrics`와 두 실험 JSON의 `per_question_comparison.json`에서 질문별 지표를 읽어 행을 만들고 ② 기준 설정과의 차이·결과를 계산한 뒤 ③ 위 검증을 수행하고 ④ 새 파일로만 쓴다(기존 파일 덮어쓰기 거부). 같은 결과를 다시 얻으려면 원본 JSON과 `backend/rrf_offline.py`(미커밋)가 필요하다. 원본이 바뀌면 이 CSV는 갱신 대상이다.

## 포함하지 않은 것
GT 판정 전체(5,610건), 청크 본문, HyDE·Rewrite 본문, 개인 경로, API 키. CSV에는 정답 청크의 문서 이름과 청크 번호, 순위, 지표만 있다.
