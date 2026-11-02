# RI-003-E1 — 검색 후보·RRF 진단 기능과 q009·q029 원인 분석

> 이 실험은 **검색 성능을 바꾸지 않는 진단**이다. 평가용 진단 옵션(기본 비활성)을 추가하고, Baseline에서 갈린 두 질문(q009 개선, q029 악화)의 Vector·Keyword·RRF 순위를 기록해 원인을 좁혔다. GT v2는 **잠정** 데이터다([gt-v2-construction-and-criteria.md](../gt-v2-construction-and-criteria.md)). 두 질문의 관찰이므로 일반화하지 않는다.

## 1. 실험 ID 및 제목
RI-003-E1 — 검색 후보·RRF 진단 기능 추가와 q009·q029 분석

## 2. 실험 날짜
2026-11-02

## 3. 실험 목적
- Baseline([RI-011-E1](RI-011-E1-gt-v2-30q-provisional-baseline.md))의 평가 로그가 벡터 11~30위와 RRF 결합 과정을 저장하지 않아 RRF 변형을 오프라인으로 비교할 수 없었다. 이를 저장하는 진단 옵션을 만든다.
- q009(Hybrid가 정답을 Top-10에 올림)와 q029(Hybrid가 Vector의 정답 3개를 밀어냄)가 왜 갈렸는지 순위 수준에서 확인한다.

## 4. 발견한 문제
- Baseline에서 Hybrid의 질문별 개선·악화가 갈렸으나(13/6/11) 원인은 가설 단계였다.
- 평가 실행이 Hybrid가 조용히 Vector-only로 대체되었는지(키워드 SQL 예외) 기록하지 않았다 ([RI-011-E1](RI-011-E1-gt-v2-30q-provisional-baseline.md) 11-6은 별도 읽기 전용 점검).

## 5. 검증할 가설
사전 가설은 없었다(탐색적 진단). 아래 "확인된 사실"과 "가설"은 결과 이후 구분한 것이다.

## 6. 실험 환경
| 항목 | 값 |
|---|---|
| 코드 | HEAD `3fa780a` + **미커밋** 작업트리 변경: `backend/retrieval_eval.py`(`--diagnostics-output`, `--gt-snapshot`, `run_question_with_diagnostics`), `backend/services/vector_store.py`(`search(..., diagnostics=dict)`와 기록 보조 함수), 신규 `backend/retrieval_diagnostics.py`, `backend/tests/test_search_diagnostics.py`. 진단 실행 기록의 해시: `retrieval_eval.py` `7d1c833d355cdc92`, `vector_store.py` `0c064bffcf4d682d` |
| 기능 | `diagnostics`를 주면 Hybrid 호출이 **이미 가져온** Vector·Keyword 후보(각 `top_k×3`=30), 키워드 분기 상태(`ok`/`empty_result`/`sql_error`/`empty_query`/`not_run`), RRF 결합 전체 표(순위·점수·Top-10 포함 여부)를 채운다. 추가 DB 쿼리 없음. 청크 본문·HyDE 본문·키는 저장하지 않는다(HyDE는 길이와 SHA-256만). 출력 JSON은 `x` 모드로 덮어쓰기를 거부한다 |
| 실행 | WSL Ubuntu, Python 3.12.3(venv), PostgreSQL(pgvector, Docker `ragdb`) |
| 임베딩 API | 질문당 HyDE 1회. q009·q029 **2회** (래퍼가 `embed_texts` 시도 횟수를 상한 2회로 막고 SDK 자동 재시도를 껐다). 나머지 28문항은 [RI-003-E2](RI-003-E2-offline-rrf-reproduction-30q.md)에서 **28회**. 합계 30회, 외부 LLM 호출 없음 |
| 테스트 | 진단 기능 목(mock) 테스트 17개. 진단 유무에 따른 결과 동일성, 후보 깊이 30, 독립 RRF 재현, 동점 정렬, 키워드 상태, JSON 금지 키, 덮어쓰기 거부, 실패 상태 기록 |

## 7. 평가 데이터셋 및 버전
GT v2 잠정 스냅샷(`f83de90c86bceec6`), 질문·Rewrite·HyDE 병합본(`16a552ba5c213ded`) — Baseline과 같은 파일. 대상 질문은 q009, q029.

## 8. 변경한 변수
없음(검색 조건은 그대로, 기록만 추가).

## 9. 고정한 변수
Baseline과 같은 조건: HyDE 임베딩 1회를 두 방식에 재사용, 방식별 `search(top_k=10)` 1회, RRF `k=60`, 후보 30, 동점 `(filename, chunk_index, chunk_id)`, Vector-only는 HyDE 임베딩 검색.

## 10. 사용한 평가 지표
Recall@5/10, MRR@10, nDCG@5/10 (기존 평가 함수). 추가로 후보 순위, 교집합 크기, RRF 점수.

## 11. 실험 결과

### 11-1. 진단 기능의 무변경 검증
- 목 테스트: 진단을 켜고 끈 `search` 결과가 같다.
- 읽기 전용 실제 DB 점검(30문항): 진단 on/off의 Top-10 **30/30 동일**, 진단이 기록한 키워드 후보가 별도 SQL 진단과 **30/30 동일**.
- q009·q029 재실행: Vector-only·Hybrid의 Top-10 청크 ID와 순위, 5개 지표가 **Baseline과 10/10 일치**(질문 2개 × 방식 2개). 키워드 분기 상태 `ok`.
- 나머지 28문항: 진단 기록의 Hybrid Top-10과 Baseline Hybrid Top-10이 일치함은 [RI-003-E2](RI-003-E2-offline-rrf-reproduction-30q.md)에서 30/30으로 확인했다. 28문항 모두 키워드 분기 `ok`, 진단 검증 문제 0건.
- **같은 텍스트의 임베딩이 호출마다 미세하게 달라지는지는 확인하지 못했다.** 다만 이번 재호출 30건에서는 Top-10이 모두 Baseline과 같았다.

### 11-2. q009 — "데이터에 누락된 값이 있을 때는 어떻게 처리하나요?"
- Rewrite 키워드 8개(OR). 후보: Vector 30, Keyword 30, **교집합 8**, RRF 후보 52.
- 2점 정답 `머신러닝교과서ch4.pdf` #0: **Vector 21위(유사도 0.411), Keyword 3위 → RRF 3위**(정규화 0.861). Vector-only Top-10에는 정답이 하나도 없어 Recall@10 0 → Hybrid 1.0, nDCG@10 0 → 0.380. 이 청크는 질의어 8개 중 3개(`데이터`, `결측치`, `대체`)가 단어 단위로 매칭된다(읽기 전용 확인).
- 1점 정답 `DB모델링_all_ppt.pdf` #9: Vector 11위, Keyword 후보 없음 → RRF 23위(Top-10 밖).
- Hybrid Top-10 = 교집합 8개(1~8위) + Vector 1위 단독 1개(9위) + Keyword 2위 단독 1개(10위). Vector Top-10 중 6개가 밀려났고(모두 비정답), 새로 들어온 6개 중 정답은 이 1개뿐이다.
- 10위와 11위의 RRF 점수가 정확히 같고(둘 다 1/62) 동점 규칙(파일명 순)이 10위를 가렸다. 둘 다 비정답이라 지표에는 영향이 없다.

### 11-3. q029 — "RAG에서 문서를 청크로 나누는 방식, 임베딩 모델, 벡터스토어는 각각 어떤 종류가 있어?"
- Rewrite 키워드 9개(OR). 후보: Vector 30, Keyword 30, **교집합 13**, RRF 후보 47. 2점 정답 4개, 1점 2개.
- Vector-only Top-10의 2점 정답 3개(`rag시스템구축하기_final.pdf` #10, #11, #12)는 Vector 1·2·7위였다. **세 청크 모두 Keyword 상위 30에 없다**(각각 질의어 9개 중 1개만 매칭). 이들의 RRF 순위는 **14, 15, 19위**(Vector 항만 받음).
- 네 번째 2점 정답(#9)은 Vector·Keyword 상위 30 어디에도 없다.
- RRF 1~13위는 교집합 13개가 모두 차지했다. 새로 Top-10에 든 청크는 `LLM_ch1_2` #1(Vector 29위·Keyword 1위, 6위), `머신러닝교과서ch8` #2(14위·17위, 8위), `에이전트_엔지니어링2` #10(12위·22위, 10위, 1점)이다. 앞의 둘은 비정답이다.
- 지표: Recall@10 0.750 → 0.000, nDCG@10 0.755 → 0.220.
- 해당 문서의 공백 구분 어절 평균 길이는 11.6~15.0자로 다른 문서(3.7~4.7자)보다 훨씬 길다(무공백 문서, [RI-005](../improvement-history.md#ri-005--pdf-추출-결과의-무공백-문서)).

### 11-4. 교집합 우선은 수식의 결과다 (계산으로 확인)
- 후보 깊이 `d`, 상수 `k`에서 한 목록에서만 순위 `r ≤ d`인 청크의 점수는 최대 `1/(k+1)`, 양쪽 목록에 모두 있는 청크는 최소 `2/(k+d)`다. `2/(k+d) > 1/(k+1)` 이면 교집합이 항상 앞선다. 이는 `d < k+2`와 같다.
- 현행 `k=60`, `d=30`(서비스 `top_k=7`이면 `d=21`)에서 교집합 최저 0.02222 > 한쪽 1위 0.01639. 따라서 Vector 1위여도 Keyword 후보에 없으면 교집합의 가장 낮은 청크보다 아래다.
- 교집합 자격은 순위 품질과 거의 무관하다. q009에서 Vector 24위·Keyword 1위(비정답)가 2위, Vector 27위·Keyword 29위(비정답)가 8위, q029에서 Vector 29위·Keyword 1위(비정답)가 6위였다.
- 키워드 쿼리가 넓다: OR 결합이라 q009는 87개, q029는 81개 청크(187개 중 약 43~47%)에 매칭된다.

## 12. 결과 해석
- **확인된 사실**: (1) q009·q029의 Hybrid 순위는 "양쪽 후보 모두에 있는 청크가 먼저"로 정해졌다. (2) q009의 개선은 정답이 Vector 21위와 Keyword 3위 양쪽에 있어서다. (3) q029의 악화는 Vector 상위 정답 3개가 Keyword 후보에 없어서다. (4) 이 구조는 `d < k+2`에서 수학적으로 성립한다. (5) 두 질문 모두 키워드 분기는 정상 동작했다(SQL 오류·빈 결과 아님).
- **가설(미검증)**: (H1) 교집합 우선이 30문항 전체의 개선·악화를 얼마나 설명하는지는 측정하지 않았다(이후 [E3](RI-003-E3-rrf-weights-offline.md), [E4](RI-003-E4-rrf-k-offline.md)에서 구조를 직접 바꿔 보았다). (H2) 일반적 확장어를 포함한 OR 쿼리가 비정답을 키워드 상위·교집합에 올린다. (H3) 무공백 문서의 긴 어절이 질의어 매칭을 막는다(q015는 영문 식별자가 있어 영향이 없었다는 관찰과 일치하나 질문이 적다).
- **한계**: 질문 2개의 관찰. GT 잠정. 가설 H2·H3의 원인 분리는 하지 않았다.

## 13. 실제 코드 적용 여부
**서비스 검색 동작은 변경하지 않았다.** `search()`에 선택 인자 `diagnostics`를 추가했을 뿐이며, 인자를 주지 않으면 쿼리·후보 수·정렬·반환값이 같다. 해당 변경은 **미커밋**이다.

## 14. 남은 문제 및 후속 작업
- 진단 JSON에는 동점 정렬에 필요한 `filename`·`chunk_index`가 없어 오프라인 재계산에 별도 파일이 필요했다 ([RI-003-E2](RI-003-E2-offline-rrf-reproduction-30q.md)). 진단 기능에 이 값을 추가할지는 미결정.
- 키워드 검색 품질(H2·H3)과 후보 깊이는 미실험이다.

## 15. 근거 자료 위치
[로컬 전용] 폴더는 모두 `<rag_eval_results>/` 아래이며 저장소에 복사하지 않았다.

| 파일 | SHA-256 앞 16자 |
|---|---|
| `2026-11-02-diag-q009-q029/retrieval_diagnostics_v2.json` | `cac954bf463ecedc` |
| `2026-11-02-diag-q009-q029/retrieval_eval_result.json` | `c722ecce272ab601` |
| `2026-11-02-diag-q009-q029/GT_V2_Q009_Q029_DIAGNOSIS.md` (상세 분석) | `f22be050a2ec44a5` |
| `2026-11-02-diag-28q-rrf-repro/retrieval_diagnostics_28q.json` | `debe0f89a68f34fb` |

[Git] 코드는 미커밋이라 현재 작업트리에만 있다 (`git status`로 확인). 정답 청크 순위 표: [results/gt_v2_q009_q029_gt_chunk_ranks.csv](../results/gt_v2_q009_q029_gt_chunk_ranks.csv).
