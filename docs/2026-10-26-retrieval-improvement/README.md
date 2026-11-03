# RAG 검색 개선 작업 현황

이 폴더는 RAG 검색 성능 개선 작업의 **문제 발견 → 원인 분석 → 실험 → 검증 → 적용 → 후속 작업**을 한 곳에서 누적 관리한다.

- `2026-10-26`은 이 관리 체계를 처음 만든 날짜다. 앞으로도 날짜별 상위 폴더를 새로 만들지 않고 이 폴더에서 누적한다. 개별 실험 날짜는 각 실험 문서 안에 적는다.
- 최종 갱신: 2026-11-03 (작성 기준 HEAD `3fa780a`. 2026-10-26 최초 작성 시점 HEAD는 `c6e5d82`, 2026-11-02 Baseline 작성 시점은 `075f877`). 2026-10-27 이후의 평가 자료(GT v2, 쿼리 생성, 30문항 Baseline, 진단·RRF 오프라인 실험 원본)는 대부분 Git 밖 **[로컬 전용]** 이다. 2026-11-03에 질문별 지표 CSV와 RRF 오프라인 실험 문서를 이 폴더에 추가했다(코드는 일부 **미커밋**)
- 이 문서는 **현재 상태 요약**이다. 문제별 이력은 [improvement-history.md](improvement-history.md), 실험 상세는 [experiments/](experiments/README.md)에 있다.

## 읽는 법: 근거 표기

모든 문서에서 근거를 다음 네 가지로 구분한다.

| 표기 | 의미 | 다른 환경에서 확인 가능? |
|---|---|---|
| **[Git]** | 저장소에 추적되는 코드·커밋·문서·평가 데이터 | 가능 |
| **[로컬 전용]** | 개발자 PC의 `C:\Users\jaho3\rag_eval_results\2026-10-16\` 아래에만 있는 실험 결과·분석 문서. 이 폴더 이름은 2026-10-16이지만 일부 파일은 2026-10-17에 생성됐다 | 불가 (저장소에 없음) |
| **[Scratchpad]** | 임시 작업 폴더(`C:\Users\jaho3\AppData\Local\Temp\claude\c--Users-jaho3-OneDrive-------it-study-rebootcam-Quest2-RAG-Project-Quest2\d7dbff71-2c10-4143-9963-1b2b49ca6090\scratchpad\`)에 있던 생성 스크립트·체크포인트. **2026-10-26 점검에서 이 폴더에 파일이 1개만 남아 있고 해당 자료가 모두 없음을 확인 — 원본 유실** | 불가 (유실) |
| **[로컬 전용·대화 기록에서 복원]** | 유실된 Scratchpad 자료를 Claude Code 대화 기록에서 복원해 `C:\Users\jaho3\rag_eval_results\2026-10-26-recovery\restored\`에 보관한 파일. **원본 파일이 아니다**(출처·검증 수준은 `C:\Users\jaho3\rag_eval_results\2026-10-26-recovery\RECOVERY.md`) | 불가 (저장소에 없음) |
| **[확인되지 않음]** | 존재 여부나 내용을 확인하지 못한 자료 | - |

그 밖에 이번 정리 과정에서 확인한 **로컬 DB 조회 결과**(저장 파일 없음)는 `[로컬 DB 조회]`로 표기한다.

로컬 전용 자료는 저장소에 복사하지 않았다. 이 문서의 로컬 전용 수치는 해당 파일을 직접 읽어 대조한 값이며, 저장소만 받은 사람은 재확인할 수 없다.

2026-10-27 이후 자료의 위치(모두 **[로컬 전용]**; `<rag_eval_results>`는 위 표의 [로컬 전용] 항목에 적힌 개발자 PC의 `rag_eval_results` 폴더이며 경로는 환경마다 다르다): GT v2 구축·검토 `<rag_eval_results>\2026-10-27-gt-v2\`, Rewrite·HyDE 30문항 `...\2026-10-27-terra-v2-generation\`, q027 재생성 `...\2026-10-29-q027-regen\`, **30문항 잠정 Baseline 결과·보고서 `...\2026-11-02-baseline-gtv2-provisional\`**. 이 폴더를 이동·삭제하면 아래 문서의 근거가 사라진다. Baseline 실행 시점(HEAD `075f877`)에는 `backend/generate_queries.py`, `backend/merge_eval_set.py`, `backend/tests/test_generate_queries.py`가 Git에 추적되지 않았고 `backend/eval/questions_v2_draft.json`의 q027 수정도 커밋되지 않았다. 이들은 이후 커밋에 추가됐으므로 현재 상태는 `git log -- <파일>`로 확인한다.

### Scratchpad 유실 및 복원 기록 (2026-10-26)

- **사실**: 2026-10-26 점검에서 Scratchpad 폴더에 2026-10-17에 만든 스크립트·체크포인트(`gen_queries.py`, `test_gen_queries.py`, `queries_v2_checkpoint.json`, `ds2.py` 등)가 없음을 확인했다. 삭제 원인은 **확인되지 않음**.
- **복원**: Claude Code 대화 기록의 도구 호출·출력에서 복원해 `C:\Users\jaho3\rag_eval_results\2026-10-26-recovery\restored\`에 보관했다 (출처·방법·한계: `C:\Users\jaho3\rag_eval_results\2026-10-26-recovery\RECOVERY.md`). 이 보관본은 Git에 올리지 않는다.
- **검증 수준**: 스크립트는 Write/Edit/heredoc 내용을 그대로 재생해 복원했고 문법 검사와 Mock 테스트 12개 통과를 확인했다. `queries_v2_checkpoint.json`은 출력 기록에서 **재구성**했으며 원본 크기(4,210바이트)와 앞 4,000바이트가 일치하지만 마지막 약 210바이트의 바이트 단위 동일성은 증명할 수 없다.
- **복원하지 못한/하지 않은 것**: 원본 파일 자체, 파일 수정 시각, 429 오류의 quota metric·retryDelay(원래부터 저장되지 않음), 요청 목록 밖의 다른 임시 파일들.
- **주의**: 이 복원본이 있는 폴더를 이동·삭제하면 아래 문서의 근거가 다시 사라진다.

## 1. 목적

문서 기반 RAG 챗봇의 검색 품질(Retrieval Quality)을 근거 있게 개선한다. 이 폴더가 다루는 지표는 검색 품질(Recall@K, MRR, nDCG@K)이며 최종 LLM 답변의 정확성은 아니다.

## 2. 현재 RAG 검색 파이프라인 구조 (코드 기준)

| 단계 | 구현 | 코드 [Git] |
|---|---|---|
| 청킹 | 900자 / 오버랩 200자 / 100자 미만 버림 | [document_parser.py](../../backend/services/document_parser.py) |
| 임베딩 | OpenAI `text-embedding-3-small`(1536차원), Redis 캐시 24시간(선택) | [embedder.py](../../backend/services/embedder.py), [cache.py](../../backend/services/cache.py) |
| 저장소 | PostgreSQL + pgvector, `content_tsv`(`to_tsvector('simple', …)`) + GIN. 벡터 인덱스 없음(정확 계산) | [db.py](../../backend/services/db.py) |
| Vector Search | 코사인 거리, 상위 `top_k×3` | [vector_store.py](../../backend/services/vector_store.py) |
| Keyword Search | 불용어·1글자 제거 후 단어 OR(`to_tsquery('simple')`), `ts_rank`, 상위 `top_k×3`. **BM25 아님** | 같은 파일 |
| 결합 | RRF `Σ 1/(60+순위)`, 0~1 정규화. 동점은 `(filename, chunk_index, chunk_id)` | 같은 파일 |
| 질의 변환 | Query Rewrite(키워드용) + HyDE(벡터 임베딩용) 병렬 실행, 실패 시 원 질문 | [query_rewriter.py](../../backend/services/query_rewriter.py) |
| 서비스 기본값 | `top_k=7`, 기본 모델 `gemini/gemini-2.5-flash` | [chat.py](../../backend/routers/chat.py) |

연결: 질문 → (Rewrite ‖ HyDE) → **HyDE 텍스트만 임베딩**(질문 원문은 임베딩하지 않음) → Vector·Keyword 각 상위 `top_k×3` → RRF → 상위 `top_k` → LLM 컨텍스트. 키워드 SQL이 예외를 내면 조용히 Vector만 사용한다.

평가용 `mode="vector"`는 같은 HyDE 임베딩으로 벡터 검색만 수행한다. 따라서 **Vector-only와 Hybrid의 차이는 "키워드 검색 + RRF" 한 가지**다.

## 3. 상태 구분표

> **기능이 구현되었다는 사실은 검색 성능이 개선되었다는 뜻이 아니다.** 아래 구분을 지킨다.

### 3-1. 기능 구현 완료 (성능 개선은 검증되지 않음)

| 변경 | 커밋 [Git] | 성능 영향 |
|---|---|---|
| ChromaDB → PostgreSQL + pgvector | `0cd114b` (2026-04-18) | 측정 기록 확인되지 않음 |
| Hybrid Search(키워드 + RRF) | `3eac215` (2026-05-04) | **미검증.** 이번 5문항 평가에서는 GT v1 기준 Vector-only보다 낮음 ([RI-002](improvement-history.md#ri-002--hybrid가-vector-only보다-낮은-평가-점수)) |
| 불용어 제거 + 쿼리 재작성 | `7255c26` | 미검증 |
| HyDE (Rewrite와 병렬) | `b8b526e` | 미검증 ([RI-008](improvement-history.md#ri-008--rewritehyde-효과-미분리와-생성-재현성)) |
| 청킹 500/50 → 500/100 → 900/200 | `3eac215`, `7255c26` | 측정 기록 확인되지 않음 ([RI-009](improvement-history.md#ri-009--청킹-설정-변경-이력과-청크-중복혼합-주제)) |
| 평가 인프라(Vector-only 모드, 고정 쿼리, Recall/MRR/nDCG 스크립트) | `c421c7d`, `a215c12`, `6d90c1b` | 해당 없음(측정 도구) |

### 3-2. 검증 완료

| 변경 | 검증한 것 | 주의 |
|---|---|---|
| RRF·키워드 동점 정렬 결정화 (`4afa92c`) | 단위 테스트 16개 통과, 수정 전후 5문항 재채점 ([RI-004](improvement-history.md#ri-004--rrf키워드-동점-정렬의-비결정성)) | **재현성(결정성) 검증**이다. 검색 성능 향상이 아니다 |
| 과거 벤치마크 수치 정정 | 코드·결과 파일 대조 ([RI-006](improvement-history.md#ri-006--과거-벤치마크-수치의-비교-오류)) | 오류 정정이며 성능 개선이 아니다 |

**Recall/MRR/nDCG로 검색 성능 향상이 검증된 변경은 현재 없다.**

### 3-3. 실험만 진행 (서비스 미적용)

| 방법 | 결과 요약 | 문서 |
|---|---|---|
| 키워드 쿼리 접두 일치(`word:*`) 오프라인 실험 | 5문항 평균은 올랐으나 동기였던 q004의 문제는 해결되지 않음. 5문항·모델 판정 GT 기반이라 일반화 불가 | [RI-001-E2](experiments/RI-001-E2-prefix-matching-offline.md) |
| RRF 가중치 오프라인 비교 (Vector/Keyword 1.0/1.0, 1.5/1.0, 2.0/1.0, 1.0/1.5; 2026-11-02) | 최대 평균 변화 nDCG@10 +0.008(A). 질문별 개선·악화 균형, q029 미회복, 교집합 우선 불변. **적용 근거 부족** | [RI-003-E3](experiments/RI-003-E3-rrf-weights-offline.md) |
| RRF k값 오프라인 비교 (k=10, 20, 40, 60, 80; 2026-11-02) | k=10에서 교집합 우선이 완화되고 q029 일부 회복, 그러나 평균은 하락(nDCG@10 −0.004). k=40 변화는 노이즈 수준. **적용 근거 없음** | [RI-003-E4](experiments/RI-003-E4-rrf-k-offline.md) |

### 3-4. 부분 해결 / 추가 검증 필요 / 미해결

| RI | 문제 | 상태 |
|---|---|---|
| [RI-001](improvement-history.md#ri-001--키워드-검색의-한국어-처리-한계) | 키워드 검색의 한국어 처리 한계 | 실험만 진행 · 추가 검증 필요 |
| [RI-002](improvement-history.md#ri-002--hybrid가-vector-only보다-낮은-평가-점수) | Hybrid가 Vector-only보다 낮은 평가 점수 | 미해결 · 추가 검증 필요 |
| [RI-003](improvement-history.md#ri-003--rrf-후보-컷오프와-키워드-미매칭-청크의-불이익) | RRF 후보 컷오프와 키워드 미매칭 청크의 불이익 | 미해결 · 가중치·k 오프라인 실험 완료(적용 근거 없음) · 후보 깊이 미실험 |
| [RI-004](improvement-history.md#ri-004--rrf키워드-동점-정렬의-비결정성) | RRF·키워드 동점 정렬의 비결정성 | **해결** |
| [RI-005](improvement-history.md#ri-005--pdf-추출-결과의-무공백-문서) | PDF 추출 결과의 무공백 문서 | 미해결 · 추가 검증 필요 |
| [RI-006](improvement-history.md#ri-006--과거-벤치마크-수치의-비교-오류) | 과거 벤치마크 수치의 비교 오류 | **해결**(정정) |
| [RI-007](improvement-history.md#ri-007--ground-truth-신뢰성) | Ground Truth 신뢰성 | 부분 해결 |
| [RI-008](improvement-history.md#ri-008--rewritehyde-효과-미분리와-생성-재현성) | Rewrite·HyDE 효과 미분리와 생성 재현성 | 미검증 |
| [RI-009](improvement-history.md#ri-009--청킹-설정-변경-이력과-청크-중복혼합-주제) | 청킹 설정 변경 이력과 청크 중복·혼합 주제 | 추가 검증 필요 |
| [RI-010](improvement-history.md#ri-010--평가-조건과-서비스-조건의-차이) | 평가 조건과 서비스 조건의 차이 | 설계상 한계 · 추가 검증 필요 |
| [RI-011](improvement-history.md#ri-011--평가셋-30문항-확장과-baseline-측정) | 평가셋 30문항 확장과 Baseline 측정 | 잠정 Baseline 측정 완료 · 후속 개선 미착수 |

### 3-5. 측정만 수행 (개선 아님)

| 작업 | 결과 요약 | 문서 |
|---|---|---|
| 30문항 GT v2 Vector-only vs Hybrid 잠정 Baseline (2026-11-02) | 평균 차이 작음, 모든 지표의 탐색적 95% 구간이 0을 포함. Hybrid 우월성 미확인. 코드 변경 없음 | [RI-011-E1](experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md) |
| 검색 후보·RRF 진단과 q009·q029 분석 (2026-11-02) | 교집합 우선(양쪽 후보에 있는 청크가 먼저)이 수식의 결과임을 확인. 평가용 진단 옵션 추가(미커밋, 서비스 동작 불변) | [RI-003-E1](experiments/RI-003-E1-search-diagnostics-q009-q029.md) |
| 30문항 오프라인 RRF 재현 검증 (2026-11-02) | 저장된 후보로 현행 Hybrid Top-10·지표를 **30/30 재현**. 재현 검증이며 성능 개선이 아님 | [RI-003-E2](experiments/RI-003-E2-offline-rrf-reproduction-30q.md) |

## 4. 기존 5문항 평가 결과 (요약)

macro 평균, 5문항, 같은 저장 순위를 두 정답 기준으로 채점. 순서: Recall@5 / Recall@10 / MRR / nDCG@5 / nDCG@10. 자세한 조건과 질문별 값은 [RI-002-E1](experiments/RI-002-E1-vector-vs-hybrid-5q-offline.md).

| 방식 | GT v1 | GT v0 |
|---|---|---|
| Vector-only | 0.555 / 0.676 / 0.750 / 0.637 / 0.678 | 0.536 / 0.743 / 0.900 / 0.631 / 0.666 |
| Hybrid + RRF (현재 코드) | 0.526 / 0.650 / 0.600 / 0.586 / 0.645 | 0.607 / 0.764 / 0.850 / 0.643 / 0.690 |

- **GT v0와 GT v1은 정답 판정 기준이 달라 점수를 직접 비교하지 않는다.**
- **평가 질문이 5개뿐**이라 특정 질문(q003, q004)이 평균을 좌우하며 통계적 일반화가 불가능하다. GT v1은 모델이 판정했고 독립적인 사람 검증이 없다.
- 출처: [Git] `eval/questions.json`(GT v0), `eval/questions_gt_v1.json`(GT v1) + [로컬 전용] `gt_v1_offline_eval/offline_eval_results.json`(수치 계산 결과).

## 4-2. 30문항 GT v2 잠정 Baseline 결과 (2026-11-02)

> **잠정 결과**다. 위 4절의 5문항 결과(GT v0/v1)와 **직접 비교하지 않는다**(질문 수, 정답 기준, 쿼리 생성 모델이 모두 다름). 상세와 조건은 [RI-011-E1](experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md).

30문항 macro 평균, 순서: Recall@5 / Recall@10 / MRR@10 / nDCG@5 / nDCG@10.

| 방식 | 값 |
|---|---|
| Vector-only | 0.655 / 0.764 / 0.756 / 0.669 / 0.710 |
| Hybrid + RRF | 0.686 / 0.752 / 0.767 / 0.704 / 0.716 |
| Hybrid − Vector | +0.031 / −0.011 / +0.011 / +0.036 / +0.005 |

- 두 방식의 평균 차이는 작고, 모든 지표의 탐색적 95% 부트스트랩 구간이 0을 포함한다. **Hybrid의 전반적인 우월성은 확인되지 않았다.**
- 질문별 nDCG@10은 개선 13개, 동일 6개, 악화 11개다. Hybrid의 Top-10 교체에서 정답(1·2점) 19개가 진입하고 23개가 이탈했다.
- 사례: q009는 키워드 검색이 정답 발견에 기여했고, q029는 Vector가 찾은 정답 3개가 Hybrid Top-10에서 밀려났다.
- **GT 한계**: GT v2는 모델이 판정한 **잠정 평가 데이터셋**이다. 양성 220건은 추가 의미 검토를 마쳤지만 경계 78쌍은 미확정이고, 0점 5,390건의 정답 누락 검증·독립적인 사람 검증·검색 결과 Pooling은 수행하지 않았다. q023의 승인된 변경과 일부 판정본 병합 규칙은 미반영·미확정이다.
- Vector-only는 질문 원문이 아닌 HyDE 임베딩을 쓰고, Rewrite·HyDE 생성 모델(`gpt-5.6-terra`)은 서비스 기본 모델(Gemini 2.5 Flash)과 다르다. 유형당 5문항이라 유형별 결과를 일반화하지 않는다.
- 출처: [로컬 전용] `<rag_eval_results>\2026-11-02-baseline-gtv2-provisional\`의 `retrieval_eval_result.json`(해시 앞 16자 `4c53b7653e47de49`), 보고서 3종.

## 4-3. GT v2 이후 실험 흐름과 현재 유지 설정 (2026-11-02, 모두 잠정)

> 아래는 모두 **GT v2 잠정 스냅샷과 같은 30문항**으로 한 비교다. 같은 문항으로 여러 설정을 비교했으므로 과적합 가능성이 있고, 작은 지표 변화는 일반화된 성능 향상을 뜻하지 않는다. GT 구축 과정과 한계는 [gt-v2-construction-and-criteria.md](gt-v2-construction-and-criteria.md).

| 순서 | 작업 | 성격 | 핵심 결과 | 문서 |
|---|---|---|---|---|
| 1 | 30문항 Vector-only vs Hybrid Baseline | 측정 | Hybrid 우월성 미확인, 질문별 13/6/11 | [RI-011-E1](experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md) |
| 2 | 검색 후보·RRF 진단, q009·q029 분석 | 진단(코드: 평가용 옵션 추가, 미커밋) | 양쪽 후보에 있는 청크가 먼저 오는 **교집합 우선**이 `깊이 < k+2`의 수식 결과임. q009 개선·q029 악화의 순위 수준 원인 | [RI-003-E1](experiments/RI-003-E1-search-diagnostics-q009-q029.md) |
| 3 | 30문항 오프라인 RRF 재현 | **재현 검증**(개선 아님) | 현행 Hybrid Top-10·지표 30/30 재현 | [RI-003-E2](experiments/RI-003-E2-offline-rrf-reproduction-30q.md) |
| 4 | RRF 가중치 비교 (4설정) | 오프라인 실험 | 최대 nDCG@10 +0.008(A), 개선·악화 균형, q029 미회복, 교집합 비율 불변 | [RI-003-E3](experiments/RI-003-E3-rrf-weights-offline.md) |
| 5 | RRF k 비교 (5값) | 오프라인 실험 | k=10에서 교집합 우선 완화·q029 일부 회복, 그러나 평균 하락. k=40은 노이즈 수준 | [RI-003-E4](experiments/RI-003-E4-rrf-k-offline.md) |

**현재 유지하는 서비스 설정** (변경하지 않았다): RRF `k=60`, Vector 가중치 1.0, Keyword 가중치 1.0, 후보 깊이 `top_k×3`(평가 30). 가중치·k 실험에서 서비스 적용을 정당화할 만한 개선 근거를 얻지 못했고, 평균 변화가 질문별 변화보다 훨씬 작으며 GT가 잠정이기 때문이다.

수행하지 않은 후속 후보: **후보 깊이 실험**(줄이는 변형은 저장된 후보로 가능, 늘리는 변형은 재진단 필요), **Keyword 검색 품질 분석**(OR 결합·확장어·무공백 문서), Rewrite·HyDE 기여 분리. 질문별 지표 전체는 [results/](results/README.md)의 CSV에 있다.

## 5. 현재 진행 중인 작업

| 작업 | 상태 |
|---|---|
| 평가 질문 5 → 30 확장: 질문 설계 | 완료, 커밋 `c6e5d82` [Git] — [questions_v2_draft.json](../../backend/eval/questions_v2_draft.json). q027은 2026-10-29에 수정된 문장이다(Baseline 실행 시점(HEAD `075f877`)에서는 미커밋이었고 이후 커밋에 반영) |
| Query Rewrite·HyDE 생성 | **완료(30/30)**: OpenAI `gpt-5.6-terra`, 2026-10-27. q027은 질문 수정 후 2026-10-29에 재생성 [로컬 전용]. (과거 이력: 2026-10-17 Gemini 429로 q009에서 중단, 3/25 — [RI-011](improvement-history.md#ri-011--평가셋-30문항-확장과-baseline-측정)) |
| 생성 스크립트·체크포인트 | 사용 완료. `generate_queries.py`는 Baseline 실행 시점(HEAD `075f877`)에는 Git 미추적이었고 이후 커밋에 추가됐다. Scratchpad 원본 유실 건은 복원본 기준 [로컬 전용·대화 기록에서 복원] |
| GT v2 1차 판정 5,610건 | **완료**(30문항 × 187청크, 모델 판정, 블라인드 라벨) [로컬 전용] |
| GT v2 양성 220건 의미 검토 | **완료**(유지 219건, 변경 권고 1건: q023 B157, 승인됐으나 미반영) [로컬 전용] |
| 평가용 GT v2 스냅샷 | **완료**(`gt_v2_snapshot.json`, 검증 311개 통과) [로컬 전용] |
| 30문항 Vector-only·Hybrid 잠정 Baseline | **측정 완료(잠정)** — [RI-011-E1](experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md) |
| 경계 78쌍 확정 / 0점 5,390건 누락 검증 / 사람 검증 / Pooling | **미수행** |
| q023 승인 변경 반영, q005~q009 판정본 병합 규칙 | **미반영·미확정** |
| 평가 로그 보강(후보·RRF 진단 옵션) | **구현·검증 완료, 미커밋** — [RI-003-E1](experiments/RI-003-E1-search-diagnostics-q009-q029.md). 30문항 진단 데이터 확보, 오프라인 재현 30/30 ([RI-003-E2](experiments/RI-003-E2-offline-rrf-reproduction-30q.md)) |
| RRF 가중치·k 오프라인 비교 | **완료, 서비스 미적용**(적용 근거 없음) — [RI-003-E3](experiments/RI-003-E3-rrf-weights-offline.md), [RI-003-E4](experiments/RI-003-E4-rrf-k-offline.md) |
| 후속 검색 개선(후보 깊이, 키워드 품질, Rewrite·HyDE 분리 등) | **미구현** — 아래 6절 |
| Gemini 429 원인 | 끝내 **확인되지 않음**(오류 원문이 300자로 잘려 분당/일일 한도 구분 불가) |

자세한 내용은 [RI-011](improvement-history.md#ri-011--평가셋-30문항-확장과-baseline-측정).

## 6. 앞으로의 개선 우선순위

30문항 잠정 Baseline([RI-011-E1](experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md))의 측정 결과에 근거한 **후보**다(로컬 전용 `GT_V2_IMPROVEMENT_CANDIDATES.md`의 근거와 우선순위). **모두 미구현이며 효과는 미검증이다.**

1. **(우선순위 1) 평가 로그 보강 → RRF 오프라인 비교** — *진행 상황(2026-11-02): 평가 로그 보강과 가중치·k 비교는 완료([RI-003-E1~E4](experiments/README.md)), 후보 깊이 비교는 미수행.* ([RI-002](improvement-history.md#ri-002--hybrid가-vector-only보다-낮은-평가-점수), [RI-003](improvement-history.md#ri-003--rrf-후보-컷오프와-키워드-미매칭-청크의-불이익)): 평가 결과에 벡터 상위 30과 키워드 분기 상태를 저장하고, RRF 후보 깊이·가중치·결합 방식을 저장된 순위로 오프라인 비교한다. 먼저 현행 설정이 실제 Hybrid 결과를 재현하는지 확인한다.
2. **(우선순위 2) 키워드 검색 품질과 무공백 문서** ([RI-001](improvement-history.md#ri-001--키워드-검색의-한국어-처리-한계), [RI-005](improvement-history.md#ri-005--pdf-추출-결과의-무공백-문서)): OR 결합·일반 확장어·한국어 표면형 변형을 읽기 전용 오프라인으로 비교하고, q015·q024·q029의 저하 원인을 먼저 가설 검증한다.
3. **(우선순위 3) Rewrite·HyDE 기여 분리** ([RI-008](improvement-history.md#ri-008--rewritehyde-효과-미분리와-생성-재현성)): 질문 원문 임베딩 vs HyDE, Rewrite 유무. 필요할 경우에 한해 저성능 질문(q009, q023, q024, q025)의 GT 밖 검색 결과를 제한적으로 검토한다.
4. **평가 신뢰성** ([RI-007](improvement-history.md#ri-007--ground-truth-신뢰성)): 경계 78쌍 확정, 사람 검증 표본, q023 변경 반영 방식은 **사용자 결정 사항**이다. 이번 개선 후보에 포함하지 않았다.
5. **청크 구조** ([RI-009](improvement-history.md#ri-009--청킹-설정-변경-이력과-청크-중복혼합-주제)): 이번 측정에서 청크 크기·오버랩의 영향을 보여 주는 증거가 없고 재색인과 GT 재매핑 비용이 커서 후보로 올리지 않는다(후순위 유지).

> 위 순서는 지금까지의 분석에 근거한 **제안**이며, 각 항목의 개선 효과는 모두 미검증이다. 평균 차이가 작고 GT가 잠정이므로, 후보는 평균을 올리는 방법이 아니라 질문 단위 현상의 원인을 좁히는 작업으로 읽는다. 우선순위의 근거와 실험 설계는 해당 RI 항목의 "다음 작업"에 있다.

## 7. 관련 문서

- [improvement-history.md](improvement-history.md) — 문제 발견·해결 이력 (RI-001 ~ RI-011)
- [experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md](experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md) — 30문항 GT v2 잠정 Baseline
- [gt-v2-construction-and-criteria.md](gt-v2-construction-and-criteria.md) — GT v2 구축 과정·판정 기준·분포·한계 (잠정)
- [weekly-retrospective-2026-10-26.md](weekly-retrospective-2026-10-26.md) — 2026-10-26~11-03 주간 회고 (계획 대비 달성도, 단계별 이야기, 의사결정 기록)
- [experiments/RI-003-E1-search-diagnostics-q009-q029.md](experiments/RI-003-E1-search-diagnostics-q009-q029.md) · [E2 재현 검증](experiments/RI-003-E2-offline-rrf-reproduction-30q.md) · [E3 가중치](experiments/RI-003-E3-rrf-weights-offline.md) · [E4 k값](experiments/RI-003-E4-rrf-k-offline.md)
- [results/README.md](results/README.md) — 30문항 질문별 지표 CSV/JSON (Baseline, 가중치, k)와 원본 대조 검증
- [experiments/README.md](experiments/README.md) — 실험 문서 작성 규칙과 목록
- 평가 프로토콜·스키마: [backend/eval/README.md](../../backend/eval/README.md)
- 프로젝트 작업 안내: [CLAUDE.md](../../CLAUDE.md)
- 프로젝트 소개: [README.md](../../README.md)

## 8. 관리 규칙 요약

1. 새 문제는 새 RI 번호, 기존 문제는 기존 RI 갱신. 해결된 문제도 삭제하지 않는다.
2. 실험은 `experiments/`에 별도 파일로 기록한다. 결과 없는 실험은 만들지 않는다.
3. 확인된 사실과 가설을 구분하고, Git 근거와 로컬 전용 근거를 구분한다.
4. 새 평가 결과는 기존 결과를 지우지 않고 날짜·조건을 붙여 추가한다.
5. 이 README는 현재 상태를 보여 주는 요약으로 유지한다. 규칙 전문은 [CLAUDE.md](../../CLAUDE.md)의 "검색 개선 기록 관리 규칙"에 있다.
