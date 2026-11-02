# RI-011-E1 — GT v2 30문항 Vector-only vs Hybrid 잠정 Baseline

> **잠정 결과**다. GT v2는 모델이 판정한 평가 데이터이고 경계 78쌍·0점 누락이 미검증이다. 기존 5문항 결과(GT v0/v1)와 **직접 비교할 수 없다.** 자세한 한계는 [RI-011](../improvement-history.md#ri-011--평가셋-30문항-확장과-baseline-측정)과 로컬 전용 `GT_V2_EVALUATION_LIMITATIONS.md`.

## 1. 실험 ID 및 제목
RI-011-E1 — GT v2 30문항 Vector-only vs Hybrid 잠정 Baseline 측정

## 2. 실험 날짜
2026-11-02

## 3. 실험 목적
GT v2(30문항) 위에서 현재 코드의 Vector-only와 Hybrid(Vector + Keyword + RRF) 검색 성능을 같은 조건으로 측정해 잠정 Baseline을 확보하고, 질문 단위 현상에서 후속 개선 후보를 도출한다. GT의 검증이나 확정, 개선 구현은 목적이 아니다.

## 4. 발견한 문제
- 기존 평가는 5문항뿐이라 질문 하나가 평균을 크게 바꿨다([RI-002](../improvement-history.md#ri-002--hybrid가-vector-only보다-낮은-평가-점수), [RI-011](../improvement-history.md#ri-011--평가셋-30문항-확장과-baseline-측정)).
- 30문항에서 Hybrid가 Vector-only보다 나은지는 측정된 적이 없었다.

## 5. 검증할 가설
사전에 세운 가설은 없다(탐색적 측정). 아래 결과의 원인 서술은 모두 **가설**로 표시했다.

## 6. 실험 환경
| 항목 | 값 |
|---|---|
| 코드 [Git] | HEAD `075f877`. `retrieval_eval.py`(작업트리 해시 앞 16자 `670dd77910308599`), `services/vector_store.py`(`066eda3ef48b6fe2`, 마지막 변경 커밋 `4afa92c`). **코드 변경 없음** |
| 병합 도구 | `merge_eval_set.py`(`7ba6252db9dfb154`) — Baseline 실행 시점(HEAD `075f877`)에는 Git 미추적이었고 이후 커밋에 추가됨 |
| 실행 환경 | WSL Ubuntu, Python 3.12.3(venv), PostgreSQL(pgvector, Docker `ragdb`), Redis 동작 |
| DB 사전 확인 | 읽기 전용 SELECT로 187행, `chunk_id` 집합·본문·파일명·청크 번호가 GT 기준 청크 목록(`chunks_187.jsonl`, 2026-10-27 추출)과 모두 일치. 14문서, 임베딩 1536차원 |
| 임베딩 | OpenAI `text-embedding-3-small`, 질문당 HyDE 텍스트 1회(최대 30회). **실제 호출 횟수는 확인하지 못했다**(실행 후 Redis 임베딩 캐시 키 0개) |
| LLM 호출 | 없음(Rewrite·HyDE는 저장 파일 사용) |

## 7. 평가 데이터셋 및 버전
| 항목 | 값 |
|---|---|
| 질문 | `backend/eval/questions_v2_draft.json`(30개, 6유형 × 5; 해시 `35bf359e093848bc`). q027의 질문 수정은 Baseline 실행 시점(HEAD `075f877`)에서 커밋되지 않은 작업트리 상태였고 이후 커밋에 반영됐다. **재현에는 이 수정이 반영된 질문 파일이 필요하다**(옛 q027 문장이면 쿼리·GT 파일과 질문 문장이 달라 병합 검증이 실패한다) |
| Rewrite·HyDE | `gpt-5.6-terra`(OpenAI)로 2026-10-27 생성한 30개, q027만 수정 질문으로 2026-10-29 재생성해 병합한 `queries_v2_gpt-5.6-terra.q027-regen.json`(`2034ebdcb9087afa`). 서비스 기본 모델(Gemini 2.5 Flash)과 다르다 |
| GT | **GT v2 잠정 스냅샷** `gt_v2_snapshot.json`(SHA-256 `f83de90c86bceec68be1d0599cd3c4c3ed88ee92457b86addd2884a7c75f6e85`). 30문항 × 187청크 = 5,610건 판정 중 양성 220건(1점 96, 2점 124)을 `relevant_chunks`로 변환. 0점은 제외, 점수 변경 없음 |
| GT 상태 | 모델 판정. 양성 220건 의미 검토 완료(유지 219 / 변경 권고 1, 미반영). 경계 78쌍 미확정(현재 점수 사용). 0점 정답 누락·사람 검증·Pooling 미수행. q023 승인 변경 미반영 |

## 8. 변경한 변수
검색 방식 하나: Vector-only(`mode="vector"`) vs Hybrid(`mode="hybrid"`). 둘의 차이는 "키워드 검색 + RRF 결합 유무"뿐이다.

## 9. 고정한 변수
같은 질문·GT·Rewrite·HyDE, 질문당 HyDE 임베딩 1회를 두 방식에 재사용, 방식별 `search(top_k=10)` 1회 후 K=5/10 cutoff, RRF `k=60`, 후보 `top_k×3`(=30), 동점 정렬 `(filename, chunk_index, chunk_id)`. 코드·파라미터 변경 없음. Vector-only도 HyDE 텍스트를 임베딩한다(질문 원문 임베딩은 측정하지 않음).

## 10. 사용한 평가 지표
Recall@5, Recall@10(관련도 2점만 정답), MRR@10(코드의 RR 평균, 같은 Top-10 ranking), nDCG@5, nDCG@10(0/1/2 graded, linear gain). 30문항 macro 평균. 탐색적으로 질문 단위 대응 부트스트랩 95% 구간(10,000회, 시드 20261102)을 계산했다.

## 11. 실험 결과

### 11-1. 30문항 macro 평균 (GT v2 잠정)

| 지표 | Vector-only | Hybrid | Hybrid − Vector | 95% 구간(탐색적) | 질문 단위 개선/동일/악화 |
|---|---:|---:|---:|---|---|
| Recall@5 | 0.655 | 0.686 | +0.031 | −0.052 ~ +0.128 | 5 / 22 / 3 |
| Recall@10 | 0.764 | 0.752 | −0.011 | −0.109 ~ +0.098 | 5 / 19 / 6 |
| MRR@10 | 0.756 | 0.767 | +0.011 | −0.120 ~ +0.136 | 7 / 17 / 6 |
| nDCG@5 | 0.669 | 0.704 | +0.036 | −0.041 ~ +0.116 | 13 / 10 / 7 |
| nDCG@10 | 0.710 | 0.716 | +0.005 | −0.069 ~ +0.079 | 13 / 6 / 11 |

### 11-2. 질문 단위 (nDCG@10 기준)
- **개선 13개**: q004, q007, q009, q010, q014, q017, q018, q020, q022, q025, q026, q028, q030 (큰 개선: q018 +0.397, q009 +0.380, q020 +0.307, q025 +0.288, q022 +0.278)
- **동일 6개**: q005, q013, q015, q016, q021, q027 (5개 지표 모두 동일)
- **악화 11개**: q001, q002, q003, q006, q008, q011, q012, q019, q023, q024, q029 (큰 악화: q029 −0.535, q001 −0.353, q011 −0.235, q024 −0.194, q019 −0.174)
- 두 방식 모두 낮은 질문(nDCG@10 양쪽 0.5 미만): q009, q023, q024, q025.
- 대표 사례: **q009**(결측값 처리)는 Vector가 Top-10에서 정답을 못 찾았고(전 지표 0) 키워드 3위 정답이 Hybrid 3위로 올라왔다 — 키워드 검색이 정답 발견에 기여한 사례. **q029**(청킹·임베딩·벡터스토어 종류)는 Vector의 정답 3개(1·2·7위)가 Hybrid Top-10에서 모두 밀려났고 정답 4개 전부 키워드 상위 30위 밖이다.

### 11-3. Hybrid의 Top-10 교체
Top-10 300자리 중 116개(38.7%)가 교체되었다. 새로 진입한 116개 중 정답(1·2점)은 19개(2점 7개), 이탈한 116개 중 정답은 23개(2점 13개)다. 정답(1·2점) 수의 순효과는 −4(2점은 −6). 정답이 Top-10에 몇 개 있는지의 평균(P@10)은 Vector 0.377, Hybrid 0.363이다.

### 11-4. 유형별 (유형당 5문항, 일반화하지 않음), nDCG@10 Vector → Hybrid
개념 0.857 → 0.747 · 방법 0.563 → 0.576 · 용어 0.902 → 0.910 · 비교 0.754 → 0.876 · 구어체 0.378 → 0.418 · 복합 0.808 → 0.766.

### 11-5. 무공백 문서 근거 질문 (RI-005 요구 별도 집계)
q015·q024·q029의 nDCG@10 평균 Vector 0.650 → Hybrid 0.407, 나머지 27문항 0.717 → 0.750. q024·q029의 2점 정답 7개는 모두 키워드 상위 30위 밖이다. q015는 두 방식 모두 만점(질문에 영문 식별자 포함).

### 11-6. 키워드 분기 점검 (읽기 전용 진단)
평가와 별도로 같은 키워드 SQL을 질문마다 실행해 확인했다. 30문항 모두 SQL 오류 없음, 빈 쿼리 없음, 매칭 0건 없음. 질문당 매칭 청크 수는 중앙값 67개(187개 중 약 36%, 최소 9, 최대 117)다. 이 점검 범위에서는 Hybrid가 조용히 Vector-only로 대체된 질문이 없다. 평가 실행 자체는 이를 기록하지 않아 실행 시점의 동작을 직접 확인한 것은 아니다. 관련도 2 정답 124개 중 77개가 키워드 상위 30위 안에 있다(벡터 Top-10과 겹침 59, 키워드에만 18).

### 11-7. 질문별 전체 지표와 사후 대조 (2026-11-03 보완)
- 30문항 각각의 Vector-only·Hybrid 5개 지표와 차이는 [../results/gt_v2_30q_per_question_metrics.csv](../results/gt_v2_30q_per_question_metrics.csv)(`experiment = baseline_gtv2`)에 보존했다. macro 평균과 질문 단위 개선/동일/악화(위 11-1 표의 5개 지표 모두)를 원본 `retrieval_eval_result.json`에서 다시 계산해 **일치**를 확인했다 ([../results/README.md](../results/README.md)).
- GT 분포 재확인: 판정 파일 30개를 직접 세어 5,610건, 0점 5,390 / 1점 96 / 2점 124, 스냅샷 양성 220건과 일치. 자세한 구축 과정·기준·한계: [../gt-v2-construction-and-criteria.md](../gt-v2-construction-and-criteria.md).
- **95% 구간은 같은 값으로 재현하지 못했다.** 위 표의 구간은 기존 Baseline 보고서 값이며, 원래 리샘플링 코드와 난수 구현은 찾지 못했다. 같은 시드의 대응 부트스트랩을 다시 해 보면 경계가 최대 약 0.005 다른 비슷한 구간이 나오고 모든 구간이 0을 포함한다는 결론은 같다.
- 이후 같은 30문항 위에서 진행한 후속 오프라인 실험: [RI-003-E1~E4](README.md#실험-목록). 현행 설정은 바뀌지 않았다.

## 12. 결과 해석
- **확인된 사실**: 평균 차이는 작고, 모든 지표의 탐색적 95% 구간이 0을 포함한다. 질문 단위로는 개선·악화가 모두 많다. **Hybrid의 전반적인 우월성은 확인되지 않았다.** 반대로 Hybrid가 더 나쁘다고도 결론낼 수 없다.
- **가설(미검증)**: ① 질문에 고유한 전문 용어가 있고 문서가 그 용어를 그대로 쓸 때 키워드 분기가 정답을 끌어올린다(q018, q009, q020). ② Rewrite의 일반적 확장어·OR 결합으로 키워드 순위가 약해질 때 RRF가 벡터 정답을 밀어낸다(q001, q011, q029). ③ 무공백 문서에서 키워드 매칭이 약하다(q024, q029). 이번 데이터는 현상만 보여 주며 세 가설 모두 검증하지 않았다.
- **한계**: GT 모델 판정·경계 78쌍·0점 누락 미검증, 30문항·유형당 5문항, Rewrite·HyDE 생성 모델이 서비스 기본과 다름, Vector-only는 HyDE 임베딩, Recall@5의 구조적 상한(관련도 2가 5개를 넘는 q003 0.455, q004 0.313, q018 0.556, q023 0.333, q028 0.385). 두 방식의 Top-10에 나온 GT 밖(0점) (질문, 청크) 쌍 284개는 검토하지 않았다.
- **기존 5문항 결과와 비교하지 않는다.** 질문 수, GT, 쿼리 생성 모델이 모두 다르다.

## 13. 실제 코드 적용 여부
없음. 평가만 수행했다. 검색 알고리즘·RRF 파라미터·평가 코드를 변경하지 않았다.

## 14. 남은 문제 및 후속 작업
우선순위는 로컬 전용 `GT_V2_IMPROVEMENT_CANDIDATES.md`를 따른다. 모두 미구현·미검증이다.
1. (우선순위 1) 평가 로그 보강: 벡터 상위 30과 키워드 분기 상태 저장. 이번에는 벡터 11~30위를 구하지 못했다. → **2026-11-02 구현·검증 완료(미커밋)**: [RI-003-E1](RI-003-E1-search-diagnostics-q009-q029.md), [RI-003-E2](RI-003-E2-offline-rrf-reproduction-30q.md).
2. (우선순위 1) RRF 후보 깊이·가중치·결합 방식의 오프라인 비교([RI-003](../improvement-history.md#ri-003--rrf-후보-컷오프와-키워드-미매칭-청크의-불이익)). → 가중치([E3](RI-003-E3-rrf-weights-offline.md))와 k([E4](RI-003-E4-rrf-k-offline.md))는 **완료, 적용 근거 없음**. **후보 깊이와 결합 방식은 미수행.**
3. (우선순위 2) 키워드 검색 품질([RI-001](../improvement-history.md#ri-001--키워드-검색의-한국어-처리-한계)), 무공백 문서 저하 원인 확인([RI-005](../improvement-history.md#ri-005--pdf-추출-결과의-무공백-문서)).
4. (우선순위 3) Rewrite·HyDE 기여 분리([RI-008](../improvement-history.md#ri-008--rewritehyde-효과-미분리와-생성-재현성)), 필요 시 저성능 질문(q009, q023, q024, q025)의 GT 밖 검색 결과 제한적 검토.

## 15. 근거 자료 위치
[로컬 전용] `<rag_eval_results>\2026-11-02-baseline-gtv2-provisional\` (저장소에 복사하지 않음)

| 파일 | SHA-256 앞 16자 |
|---|---|
| `retrieval_eval_result.json` | `4c53b7653e47de49` |
| `console.txt` | `69f7f2660916b496` |
| `questions_v2_eval.json`(병합본) | `16a552ba5c213ded` |
| `retrieval_diagnostics.json`(키워드 분기 읽기 전용 진단) | `6aca412d761f93bb` |
| `gt_v2_snapshot.json` | `f83de90c86bceec6` |
| `snapshot_manifest.json` | `45ce519cc0f93da1` |
| `GT_V2_PROVISIONAL_BASELINE_REPORT.md` | 상세 보고서 |
| `GT_V2_EVALUATION_LIMITATIONS.md` | GT 평가 한계 |
| `GT_V2_IMPROVEMENT_CANDIDATES.md` | 개선 후보와 우선순위 |

[Git] 질문별 지표 보존본: [../results/](../results/README.md). 

그 밖의 입력: [로컬 전용] `<rag_eval_results>\2026-10-27-gt-v2\`(GT v2 유효본 목록·해시는 `GT_V2_BASELINE_READINESS.md`, 변환 스크립트 `build_gt_v2_snapshot.py`, 양성 검토 문서 `GT_V2_Q*_POSITIVE_REVIEW.md`), `...\2026-10-27-terra-v2-generation\`, `...\2026-10-29-q027-regen\`. [Git] `backend/retrieval_eval.py`, `backend/services/vector_store.py`, `backend/eval/questions_v2_draft.json`(q027 수정 포함; Baseline 실행 시점 HEAD `075f877`에서는 미커밋), `backend/merge_eval_set.py`.
