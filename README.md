# RAG Chat

> 업로드한 문서(PDF·DOCX·TXT·HWP·HWPX)를 근거로 답변하는 RAG(Retrieval-Augmented Generation) 챗봇.
> Hybrid Search(Vector + Keyword + RRF), Query Rewriting, HyDE를 구현하고, 검색 품질을 Ground Truth 기반 지표로 직접 측정했습니다.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL+pgvector-16-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-required-2496ED?logo=docker&logoColor=white)

---

## 1. 프로젝트 소개

LLM에게 질문만 하면 문서에 없는 내용을 지어낼 수 있습니다. 이 프로젝트는 사용자가 올린 문서를 청크로 나눠 PostgreSQL(pgvector)에 저장하고, 질문과 관련된 청크를 검색해 **그 내용만 근거로 답변하도록** 프롬프트를 구성합니다. 답변에는 참고한 파일명·페이지를 함께 표시합니다.

이 저장소가 다루는 범위

- 문서 업로드 → 파싱 → 청킹 → 임베딩 → 저장, 질문 → 검색 → 스트리밍 답변까지의 RAG 파이프라인 (FastAPI + React)
- 한국어 기술 문서에서 Vector 검색과 PostgreSQL 전문 검색을 결합하는 Hybrid Search
- 검색 품질(Retrieval Quality)을 Recall@K, MRR@10, nDCG@K로 측정하는 평가 스크립트와 Ground Truth
- 평가에서 드러난 한계의 원인 분석과 개선 가설 실험 ([7장](#7-검색-문제-분석과-개선-실험))

> 구현 상태 안내: 아래 기능은 코드로 구현되어 있습니다. 프론트엔드·API에 대한 자동화 테스트는 없고, 검색 정렬 안정성과 평가·진단 도구에 대한 단위 테스트만 있습니다.
> 검색 성능은 **30개 질문의 오프라인 평가(잠정 Ground Truth)** 로만 확인했으며, **Hybrid Search가 Vector-only보다 낫다는 결론은 얻지 못했습니다.** 개선 실험은 서비스에 적용하지 않았습니다. ([6장](#6-검색-성능-평가), [11장](#11-현재-한계와-향후-계획))

---

## 2. 주요 기능

### 문서 관리
- **다중 업로드** — PDF, DOCX, TXT, HWP, HWPX
- **업로드 큐** — 처리 중에도 파일을 추가할 수 있고 순서대로 처리 (대기·처리중·완료·실패 상태 표시)
- **파일 유형별 그룹**, **개별·전체 삭제**
- **중복 방지** — 파일 SHA-256 해시가 같으면 재업로드 차단
- **업로드 성능 기록** — 파싱·청킹·임베딩·DB 저장 단계별 소요 시간 저장
- PDF 글자 인코딩 문제로 한자 비율이 3%를 넘으면 경고 반환

### RAG 채팅
- **스트리밍 응답** — SSE로 토큰 단위 출력, 마크다운 렌더링(react-markdown + remark-gfm)
- **검색 상태 표시** — 검색 단계에서 "문서를 검색하고 있습니다…" 표시
- **참고 출처** — 답변에 사용한 청크의 파일명·페이지를 표시 (API 응답에는 정규화된 검색 점수도 포함되지만 UI는 표시하지 않음)
- **문서 메타 질문** — "어떤 문서가 있나요?", "몇 개?", "최근 문서"는 DB 조회로 바로 답하고, "주제"·"요약" 질문은 무작위로 뽑은 청크(각각 최대 20개·30개)를 LLM에 보내 답변 (문서 전체를 요약하는 것은 아님)
- **대화 저장·복원** — 대화와 참고 출처를 PostgreSQL에 저장
- **대화 맥락 관리** — 메시지 토큰 추정치(글자 수÷3)가 4,000을 넘으면 오래된 메시지부터 제거, 메시지가 20개를 넘으면 앞부분을 LLM으로 요약해 최근 10개와 함께 전달
- **응답 캐시** — Redis가 있으면 같은 질문(앞뒤 공백·대소문자만 무시)의 답변을 1시간 재사용
- **피드백** — 답변별 👍 / 👎, **예시 질문 카드**
- **퀴즈** — 문서에서 뽑은 청크로 단답형·객관식을 LLM이 생성하고, 단답형은 LLM이 채점

### 검색
- **Hybrid Search** — pgvector 코사인 유사도 검색 + PostgreSQL 전문 검색(tsvector)을 RRF로 결합
- **Query Rewriting** — 대화체 질문을 키워드 검색용 구문으로 변환 (실패하면 원 질문 사용)
- **HyDE** — 질문에 대한 가상 답변 단락을 생성해 그 텍스트를 임베딩 (실패하면 원 질문 사용)
- 쿼리 재작성과 HyDE는 병렬 실행

### 평가·모니터링
- **평가 대시보드** (3탭) — 응답 품질(응답 시간·검색 점수·가독성·만족도·Redis 캐시 통계), 임베딩 품질(청크 크기 분포·짧은 청크 비율), 업로드 성능(단계별 소요 시간)
- **LLM-as-judge 가독성 평가** — 답변 완료 후 백그라운드에서 1~5점 평가
- **트레이싱** — Arize Phoenix(OpenTelemetry), LangSmith (둘 다 선택 사항, LangSmith는 `LANGSMITH_TRACING=true`와 키가 있을 때만 전송)
- **Retrieval 평가 스크립트** — Ground Truth 기준 Recall@K·MRR@10·nDCG@K 계산, 검색 후보와 RRF 순위를 기록하는 진단 옵션, 저장한 순위로 RRF를 다시 계산하는 오프라인 도구 ([6장](#6-검색-성능-평가), [7장](#7-검색-문제-분석과-개선-실험))

### 기타
- 서버 상태 표시(10초마다 `/health` 확인)

---

## 3. 기술 스택

### Backend
| 항목 | 사용 목적 |
|------|------|
| FastAPI, Uvicorn | REST API, SSE 스트리밍 |
| PostgreSQL 16 + pgvector | 청크·임베딩 저장, 코사인 거리 검색(`<=>`), 전문 검색(`tsvector` + GIN 인덱스) |
| psycopg2 (ThreadedConnectionPool) | DB 연결 풀 |
| OpenAI `text-embedding-3-small` (1536차원) | 청크·질문(HyDE 텍스트) 임베딩 — **어떤 LLM을 쓰든 항상 필요** |
| LLM: Google Gemini, Groq, OpenAI, Anthropic | 쿼리 재작성, HyDE, 답변 생성, 대화 요약, 가독성 평가, 퀴즈 |
| Redis (선택) | 임베딩 캐시(24시간), 응답 캐시(1시간) |
| PyMuPDF, python-docx, olefile, zipfile+ElementTree | PDF / DOCX / HWP / HWPX 텍스트 추출 |
| LangSmith, Arize Phoenix (선택) | 파이프라인 트레이싱 |

### Frontend
| 항목 | 사용 목적 |
|------|------|
| React 18 + TypeScript, Vite | SPA, 개발 서버(API 프록시) |
| Tailwind CSS | 스타일 |
| Recharts | 평가 대시보드 차트 |
| react-markdown + remark-gfm | 답변 마크다운 렌더링 |

### 지원 LLM

| 제공사 | 모델 | UI 노출 |
|--------|------|:------:|
| Google Gemini | gemini-2.5-flash (기본), 2.5-flash-lite, 3.5-flash, 3.8-flash | ✅ |
| Groq | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | ✅ |
| OpenAI | gpt-4o, gpt-4o-mini | 백엔드 지원, UI 숨김 (유료) |
| Anthropic | claude-sonnet-4-6, claude-haiku-4-5-20251001 | 백엔드 지원, UI 숨김 (유료) |

> Gemini·Groq는 제공사의 무료 사용량 한도 안에서 쓰는 것을 전제로 했으며, 한도와 모델 목록은 제공사 사정에 따라 바뀔 수 있습니다. 질문 1회당 선택한 LLM이 최대 4번 호출됩니다(쿼리 재작성, HyDE, 답변, 가독성 평가).

---

## 4. 시스템 아키텍처 및 RAG 처리 흐름

### 문서 업로드
```
파일 업로드 → SHA-256 중복 확인 → 텍스트 추출(PDF는 페이지별)
  → 청킹(900자, 오버랩 200자) → OpenAI 임베딩 → PostgreSQL 저장(document_chunks)
  → 응답 캐시 초기화
```

### 질문 처리
```
질문 입력
  │
  ├─ 문서 메타 질문? ──예──▶ DB 조회 또는 청크 샘플 요약 후 답변 (검색·캐시 미사용)
  │
  ├─ 응답 캐시 적중? ──예──▶ 저장된 답변과 출처 반환
  │
  ▼ [병렬 실행, 선택한 LLM 사용]
쿼리 재작성 (키워드 검색용)        HyDE 가상 답변 생성
"머신러닝 개념 원리 정의"          "머신러닝은 데이터로부터…"
  │                                  │
  │                                  ▼
  │                         HyDE 텍스트 임베딩 (OpenAI, 임베딩 캐시)
  ▼                                  ▼
키워드 검색 (tsvector, 상위 top_k×3)   벡터 검색 (pgvector, 상위 top_k×3)
  └──────────────── RRF 합산 ─────────────────┘
                         │
              상위 top_k개 청크 (기본 7)
                         │
         시스템 프롬프트(규칙 + 청크 본문) + 대화 이력(토큰 제한·요약)
                         │
                  LLM 스트리밍 답변 (SSE)
                         │
   트레이스 저장 · 응답 캐시 저장 · 가독성 평가(백그라운드)
```

`/chat/stream`은 SSE로 `status`(RAG 경로에서만), `trace_id`, `sources`, `token`, `cache_hit`(캐시 적중 시), `error` 이벤트를 보내고 마지막에 `[DONE]`으로 끝납니다. 검색 결과가 없으면 `error` 후 `[DONE]`, 업로드된 문서가 없으면 스트림 대신 404를 반환합니다.

---

## 5. 핵심 구현 내용

### 청킹 (`services/document_parser.py`)
- 900자 단위, 오버랩 200자. 구간 뒤쪽 절반 이후에 `.` `!` `?` 줄바꿈이 있으면 거기서 자름
- 100자 미만 청크는 버림. PDF는 청크 시작 위치의 페이지 번호를 저장

### 검색 (`services/vector_store.py`)
| 구성 | 실제 동작 |
|------|------|
| Vector Search | 쿼리 임베딩과 `embedding <=> 쿼리` 코사인 거리로 정렬해 상위 `top_k×3`개. **벡터 인덱스(HNSW/IVFFlat) 없이** 전체를 정확 계산 |
| Keyword Search | **BM25가 아니라** PostgreSQL 전문 검색. `content_tsv = to_tsvector('simple', content)`(생성 열, GIN 인덱스), 쿼리는 `to_tsquery('simple', 'a \| b \| …')`(단어 OR), 점수는 `ts_rank`(정규화 옵션 없음), 상위 `top_k×3`개 |
| 쿼리 전처리 | 공백으로 단어를 나눠 불용어와 1글자 단어 제거. **한국어 형태소 분석·조사 처리·접두 일치는 구현하지 않음** (`simple` 설정은 어절 전체를 하나의 토큰으로 저장) |
| 결합 | RRF `Σ 1/(60+순위)`. 동점은 `(filename, chunk_index, chunk_id)` 순으로 고정 |
| 점수 | RRF를 0~1로 정규화(`min(rrf ÷ 2/61, 1.0)`, 양쪽 1위면 1.0). **순위 기반 점수이며 정답일 확률이 아님** |
| Reranker | 없음 |

### Query Rewriting과 HyDE (`services/query_rewriter.py`)
- 선택한 LLM으로 두 호출을 병렬 실행. 재작성 결과는 **키워드 검색에만**, HyDE 텍스트는 **임베딩(벡터 검색)에만** 사용. 정상 동작 시 질문 원문은 임베딩하지 않음 (HyDE가 실패하면 아래 Fallback에 따라 원 질문이 임베딩됨)
- Fallback: 예외가 나거나 재작성 결과가 2~150자를 벗어나면 원 질문, HyDE 결과가 20자 이하이거나 예외면 원 질문을 대신 사용 (오류를 사용자에게 알리지 않음)

### 캐시와 Fallback
| 상황 | 동작 |
|------|------|
| Redis 미연결·오류 | 캐시를 건너뛰고 정상 동작 |
| 응답 캐시 | 키는 소문자·공백 정리한 **질문 문자열만** 사용 (모델·top_k·대화 이력과 무관). 문서 추가·삭제 시 응답 캐시 전체 삭제 |
| 임베딩 캐시 | 임베딩할 텍스트 해시를 키로 24시간 보관 |
| 키워드 쿼리 변환 예외 | 키워드 검색 없이 벡터 결과만 사용 |
| Phoenix 연결 실패 | 무시하고 서버 시작 |
| 업로드된 문서 없음 | 404 |

### 대화 히스토리 (`services/history_manager.py`)
토큰 수는 글자 수÷3으로 추정합니다. 20개 초과 시 오래된 대화를 LLM으로 요약해 앞에 붙이고, 이후 4,000토큰 예산을 넘으면 오래된 메시지부터 제거합니다. 현재 질문은 항상 포함합니다.

---

## 6. 검색 성능 평가

> 아래 지표는 **검색 품질(Retrieval Quality)** 입니다. 최종 LLM 답변의 정확성·가독성을 평가한 것이 아닙니다.

### 6-1. 평가 설계

| 항목 | 내용 |
|---|---|
| 코퍼스 | 문서 14개, 청크 187개 (900자 / 오버랩 200자). 문서 파일은 저장소에 포함되어 있지 않음 |
| 질문 | 30개 (개념·방법·용어·비교·구어체·복합 6유형 × 5문항) — [`backend/eval/questions_v2_draft.json`](backend/eval/questions_v2_draft.json) |
| 관련성 판정 | 질문 30개 × 청크 187개 = **5,610건**을 0 / 1 / 2점으로 판정 (0점 5,390 · 1점 96 · 2점 124) |
| 점수 기준 | 2점: 청크 하나로 질문의 핵심에 직접 답할 수 있음 · 1점: 관련은 있으나 단독으로는 부족 · 0점: 도움이 되지 않음 |
| 지표 | Recall@5/10, MRR@10 (2점만 정답), nDCG@5/10 (0·1·2점을 gain 그대로 쓰는 linear) — [`backend/retrieval_eval.py`](backend/retrieval_eval.py) |
| 실행 방식 | 질문·방식별로 `search(top_k=10)`을 한 번 실행해 Top-10을 K=5, 10으로 자름. 평가 실행은 저장된 Rewrite·HyDE를 사용하므로 LLM을 호출하지 않고 임베딩만 질문당 1회 사용 |
| 비교 대상 | **Vector-only** (HyDE 텍스트 임베딩 + 코사인 검색) vs **Hybrid** (Vector + Keyword + RRF, 현재 서비스 방식) |

> **Ground Truth(GT) v2는 잠정 데이터입니다.** 5,610건 전부를 모델이 판정했고 독립적인 사람 검증을 완료하지 않았습니다. 경계 78쌍은 확정하지 않았고, 0점으로 판정한 5,390건의 정답 누락 검증과 검색 결과 Pooling도 하지 않았습니다. 구축 과정과 한계: [GT v2 구축 문서](docs/2026-10-26-retrieval-improvement/gt-v2-construction-and-criteria.md)

### 6-2. Baseline 결과 (30문항 macro 평균)

| 방식 | Recall@5 | Recall@10 | MRR@10 | nDCG@5 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| Vector-only | 0.655 | 0.764 | 0.756 | 0.669 | 0.710 |
| Hybrid (Vector + Keyword + RRF) | 0.686 | 0.752 | 0.767 | 0.704 | 0.716 |
| Hybrid − Vector-only | +0.031 | −0.011 | +0.011 | +0.036 | +0.005 |

- nDCG@10의 소수 넷째 자리 값은 Vector-only 0.7104, Hybrid 0.7155입니다.
- 평균 차이는 작습니다. 기존 Baseline 보고서에는 탐색적 부트스트랩(질문 단위 리샘플링) 95% 구간이 모든 지표에서 0을 포함한다고 적혀 있습니다. 다만 **이 구간을 계산한 원래 코드를 찾지 못해 정확한 재현이 불가능하고**, 같은 시드로 다시 계산한 구간은 비슷하지만 같지 않았습니다(결론인 "0 포함"만 같았음). 그래서 구간 수치는 싣지 않으며, 이는 검증된 통계 검정이 아니라 참고용 탐색 결과입니다. **Hybrid의 전반적인 우월성은 확인되지 않았고, 열등하다고도 결론낼 수 없습니다.**
- 질문별 nDCG@10은 Hybrid가 **개선 13 · 동일 6 · 악화 11** 입니다. 유형당 5문항이라 유형별 결과는 일반화하지 않습니다.
- 질문별 전체 지표(CSV): [`results/`](docs/2026-10-26-retrieval-improvement/results/README.md) · 실험 문서: [RI-011-E1 Baseline](docs/2026-10-26-retrieval-improvement/experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md)

### 6-3. 해석 시 주의
- GT v2는 잠정 데이터이고 30문항 규모의 작은 평가셋입니다.
- 평가에 쓴 Rewrite·HyDE는 OpenAI `gpt-5.6-terra`로 한 번 생성해 파일로 고정한 값이며, 서비스 기본 모델(Gemini 2.5 Flash)과 다릅니다. Vector-only도 질문 원문이 아닌 HyDE 임베딩을 사용합니다.
- 평가는 `top_k=10`(후보 각 30개) 조건이고, 서비스 기본은 `top_k=7`(후보 각 21개)입니다. **평가 결과는 서비스를 그 설정으로 돌린 결과가 아닙니다.**
- 관련도 2점이 5개를 넘는 질문(q003, q004, q018, q023, q028)은 Recall@5의 최댓값이 1보다 작습니다.
- 6-4의 5문항 결과와는 질문 수, 정답 기준, 쿼리 생성 모델이 모두 달라 직접 비교하지 않습니다.

### 6-4. 초기 5문항 평가 (과거 실험)
30문항 평가 이전에 5개 질문과 GT v1(정답 청크 51개)로 같은 비교를 했습니다. 5문항 평균(Recall@5 / Recall@10 / MRR / nDCG@5 / nDCG@10)은 아래와 같습니다.

| 검색 방식 | Recall@5 | Recall@10 | MRR | nDCG@5 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| Vector-only | 0.555 | 0.676 | 0.750 | 0.637 | 0.678 |
| Hybrid | 0.526 | 0.650 | 0.600 | 0.586 | 0.645 |

질문이 5개뿐이고 GT v1도 모델이 판정한 데이터이며, 이전 정답 기준(GT v0)으로 채점하면 두 방식의 우열이 달라졌습니다. 정답 기준이 다른 점수는 직접 비교하지 않습니다. 조건과 질문별 값: [RI-002-E1](docs/2026-10-26-retrieval-improvement/experiments/RI-002-E1-vector-vs-hybrid-5q-offline.md)

### 6-5. 재현 범위와 실행

| 구분 | 내용 | 저장소 포함 |
|---|---|:---:|
| 평가·진단 코드 | `retrieval_eval.py`, `retrieval_diagnostics.py`, `rrf_offline.py`, `rrf_weight_experiment.py`, `rrf_k_experiment.py`, `merge_eval_set.py`, `generate_queries.py`와 단위 테스트 | ✅ |
| 평가 질문 | `eval/questions_v2_draft.json`(30문항), 5문항 GT v1 `eval/questions_gt_v1.json` | ✅ |
| 결과·문서 | 질문별 지표 CSV·검증 매니페스트, 실험 문서 | ✅ ([`docs/`](docs/2026-10-26-retrieval-improvement/README.md)) |
| GT v2 스냅샷, Rewrite·HyDE 병합본, 원본 결과·진단 JSON | 평가 입력과 원본 결과 | ❌ 개발 PC에만 있음 |
| 문서 14개, 같은 DB | 평가 대상 코퍼스 (`chunk_id`는 문서를 다시 올리면 바뀜) | ❌ |
| 실행 환경 | PostgreSQL(pgvector)과 OpenAI 임베딩 API | 사용자가 준비 |

따라서 **이 저장소만으로는 30문항 Baseline을 처음부터 다시 계산할 수 없습니다.** 공개된 CSV와 문서로 수치를 확인할 수 있습니다. 5문항 평가는 같은 문서를 업로드한 DB와 임베딩 호출이 있으면 실행할 수 있습니다.
```bash
cd backend && source venv/bin/activate
python retrieval_eval.py --questions eval/questions_gt_v1.json
python retrieval_eval.py --ids q001 q004 --output <저장 경로>.json
```
정답 형식과 판정 기준은 `backend/eval/README.md`를 참고하세요. `--output`은 같은 경로가 있으면 덮어쓰므로 새 경로를 쓰세요.

---

## 7. 검색 문제 분석과 개선 실험

> 이 장은 **분석과 실험 기록**입니다. 7-5에 정리했듯 검색 성능을 높이려고 서비스에 적용한 변경은 없습니다.

### 7-1. 문제 정의
Hybrid Search를 구현했지만 Vector-only보다 낫다는 근거가 없었고, 질문마다 개선과 악화가 갈렸습니다. 어느 단계에서 순위가 바뀌는지 알기 위해 Vector·Keyword 후보와 RRF 순위를 기록하는 진단 옵션을 추가했고(검색 결과는 바뀌지 않음), 이 기록으로 RRF를 오프라인에서 다시 계산했습니다.

### 7-2. 초기 분석: 키워드 검색의 한국어 처리 (5문항, q004)
- PostgreSQL `simple` 설정은 한국어를 형태소로 나누지 않고 어절 전체를 토큰으로 저장합니다. 쿼리 단어 `클로드`·`명령어`가 `클로드에서`·`vim명령어` 같은 어절과 일치하지 않았고, 문서가 '명령어' 대신 '명령'을 쓰는 용어 차이도 있었습니다.
- q004의 관련도 2 정답 13개 중 6개는 키워드 쿼리와 매칭되지 않았고, 3개는 매칭되지만 키워드 31위 이하라 Top-30 후보에서 잘렸습니다.
- 키워드 쿼리에 **접두 일치**(`word:*`)를 적용하는 가설을 읽기 전용 DB 조회와 저장된 순위의 RRF 재계산으로 검증했습니다(서비스 코드 미수정). 5문항 GT v1 평균은 올랐지만(nDCG@10 0.645 → 0.724), **q004의 원래 문제는 해결되지 않았고** 평균 상승은 가설만으로 설명되지 않았으며, 같은 순위를 GT v0로 채점하면 개선 폭이 달랐습니다. 5문항과 모델 판정 GT 기반이라 일반적인 성능 향상으로 해석할 수 없고, **서비스에는 적용하지 않은 "추가 검증 후보"** 입니다. 상세: [RI-001-E2](docs/2026-10-26-retrieval-improvement/experiments/RI-001-E2-prefix-matching-offline.md)

### 7-3. 30문항 진단: q009와 q029
Vector·Keyword 상위 30개 후보와 RRF 결합 순위를 기록해 Baseline에서 갈린 두 질문을 살펴봤습니다.

| 정답 청크(2점) | Vector 순위 | Keyword 순위 | Hybrid(RRF) 순위 | 결과 |
|---|---|---|---|---|
| q009 `머신러닝교과서ch4.pdf` #0 | 21위 | 3위 | 3위 | Vector-only Top-10에 정답이 없었는데 Hybrid가 Top-10에 올림 |
| q029 `rag시스템구축하기_final.pdf` #10, #11, #12 | 1·2·7위 | 상위 30개에 없음 | 14·15·19위 | Vector-only가 찾은 정답 3개가 Hybrid Top-10에서 밀려남 (nDCG@10 0.755 → 0.220) |

**교집합 우선 현상(확인된 사실).** 현재 설정(RRF `k=60`, 후보 깊이 30)에서는 Vector와 Keyword 후보에 **모두 있는 청크가 한쪽에만 있는 청크보다 항상 위**에 옵니다. 후보 깊이가 `k+2`보다 작으면 수식으로 성립하는 결과입니다. **30문항 전체 집계**에서도 이 구조가 나타납니다: 질문 30개의 Hybrid Top-10을 합친 300칸 중 288칸이 교집합 청크였고, Vector 전용은 3칸, Keyword 전용은 9칸이었습니다. **위 표의 두 사례는 이 집계와 별개의 개별 관찰**입니다. q009의 정답은 양쪽 후보에 모두 있어 올라왔고, q029의 정답은 Keyword 후보에 없어 내려갔습니다. 288/300은 순위 구성이 그렇다는 뜻일 뿐, 그 구성이 다른 질문의 개선·악화를 설명한다는 뜻은 아닙니다.

**주의.** 위는 두 질문에서 확인한 현상입니다. 교집합 우선이 30문항 전체의 개선·악화를 얼마나 설명하는지는 측정하지 않았고, 이 현상으로 Hybrid의 전체 성능에 대한 결론을 낼 수 없습니다. Keyword 쿼리는 Rewrite 단어를 OR로 묶어 질문당 청크의 약 3분의 1(중앙값 67개/187개)에 매칭되는데, 일반적인 확장어가 비정답을 올리는지 등 원인은 **가설 단계(미검증)** 입니다. q029 정답이 있는 문서는 띄어쓰기가 거의 없는 PDF 추출 결과인데, 이 영향도 질문 3개에서 관찰만 했을 뿐 확인하지 못했습니다. 상세: [RI-003-E1](docs/2026-10-26-retrieval-improvement/experiments/RI-003-E1-search-diagnostics-q009-q029.md) · 정답 청크별 순위: [CSV](docs/2026-10-26-retrieval-improvement/results/gt_v2_q009_q029_gt_chunk_ranks.csv)

### 7-4. RRF 가중치·k 오프라인 실험 (30문항, 잠정 GT)
저장한 상위 30개 후보 순위만으로 RRF를 다시 계산했습니다(DB·임베딩·LLM 호출 없음). 먼저 **현재 설정이 기존 Hybrid의 Top-10과 5개 지표를 30문항 모두에서 정확히 재현**하는지 확인했고([RI-003-E2](docs/2026-10-26-retrieval-improvement/experiments/RI-003-E2-offline-rrf-reproduction-30q.md)), 통과한 뒤에 설정을 바꿨습니다. 이 재현은 도구의 검증이며 성능 개선이 아닙니다.

**Vector / Keyword 가중치** ([RI-003-E3](docs/2026-10-26-retrieval-improvement/experiments/RI-003-E3-rrf-weights-offline.md)) — 점수 = `w_v/(k+Vector 순위) + w_k/(k+Keyword 순위)`

| 가중치 (Vector / Keyword) | nDCG@10 | 기준 대비 | 질문별 개선 / 동일 / 악화 |
|---|---:|---:|---|
| 1.0 / 1.0 (현재) | 0.7155 | - | - |
| 1.5 / 1.0 | 0.7238 | +0.0083 | 10 / 12 / 8 |
| 2.0 / 1.0 | 0.7124 | −0.0031 | 11 / 10 / 9 |
| 1.0 / 1.5 | 0.7079 | −0.0076 | 8 / 16 / 6 |

**RRF 상수 k** ([RI-003-E4](docs/2026-10-26-retrieval-improvement/experiments/RI-003-E4-rrf-k-offline.md)) — 가중치 1.0 / 1.0, 후보 깊이 30

| k | nDCG@10 | k=60 대비 | 질문별 개선 / 동일 / 악화 |
|---|---:|---:|---|
| 10 | 0.7118 | −0.0037 | 6 / 20 / 4 |
| 20 | 0.7122 | −0.0033 | 3 / 26 / 1 |
| 40 | 0.7162 | +0.0007 | 3 / 27 / 0 |
| 60 (현재) | 0.7155 | - | - |
| 80 | 0.7083 | −0.0072 | 1 / 26 / 3 |

- 가중치 1.5 / 1.0이 평균은 가장 높았지만 변화는 +0.008이고, 개선·악화 질문 수가 비슷하며 q029의 정답은 회복되지 않았습니다. 교집합 우선 구조도 그대로였습니다.
- k=10에서만 교집합 우선이 완화되어 q029의 정답 2개가 Top-10으로 돌아왔습니다(q029 nDCG@10 0.220 → 0.381). 그러나 다른 질문(q025 −0.288 등)이 나빠져 평균은 낮아졌습니다. k=40의 변화는 노이즈 수준입니다.
- **기존 설정을 유지한 이유**: 서비스에 적용할 만한 개선 근거를 얻지 못했습니다. 평균 변화(최대 +0.008)가 질문별 변화(최대 약 ±0.3)보다 훨씬 작고, 같은 30문항으로 여러 설정을 비교했기 때문에 가장 높은 값도 이 문항에 우연히 맞았을 수 있으며, GT가 잠정이기 때문입니다.
- 질문별 지표 전체(30문항 × 11개 설정): [`results/`](docs/2026-10-26-retrieval-improvement/results/README.md)

### 7-5. 서비스에 적용한 변경과 실험만 한 변경

| 구분 | 내용 | 검색 성능 향상 검증 |
|---|---|---|
| 서비스 적용 | RRF·키워드 동점 정렬 결정화 (같은 입력이면 같은 순서) | 해당 없음 — **재현성 개선**이며 성능 향상이 아님 |
| 평가·진단 도구 추가 | `search(..., diagnostics=)` 진단 옵션(기본 비활성, 검색 결과 불변), 오프라인 RRF 도구 | 해당 없음 — 측정 도구 |
| 실험만 진행 | 키워드 접두 일치, RRF 가중치 4종, RRF k 5종 | **적용 근거 없음** → 서비스 미적용 |

**서비스의 검색 설정은 RRF `k=60`, Vector 가중치 1.0, Keyword 가중치 1.0, 후보 깊이 `top_k×3`으로 그대로입니다.**

전체 이력과 상세: [검색 개선 현황](docs/2026-10-26-retrieval-improvement/README.md) · [개선 이력](docs/2026-10-26-retrieval-improvement/improvement-history.md)

---

## 8. 실행 방법

### 사전 요구사항
| 항목 | 비고 |
|------|------|
| Python | 3.12 (WSL Ubuntu의 venv에서 개발·실행, 3.12.3 확인) |
| Node.js | `npm`으로 프론트 의존성 설치 (Vite 5 기준, 개발 환경 버전은 별도로 기록하지 않음) |
| Docker | PostgreSQL + pgvector 컨테이너 |
| OpenAI API 키 | **필수** — 임베딩에 사용 |
| LLM API 키 | 사용할 모델의 제공사 키 (기본 모델이 Gemini 2.5 Flash이므로 `GOOGLE_API_KEY`) |
| Redis | 선택 |

Windows + WSL2(Ubuntu) 환경에서 개발했습니다. 다른 환경의 설정은 확인하지 않았습니다.

### 1. PostgreSQL + pgvector

```bash
docker run -d --name ragdb \
  -e POSTGRES_PASSWORD=password \
  -e POSTGRES_DB=ragdb \
  -p 5432:5432 \
  pgvector/pgvector:pg16
# 이후 실행: docker start ragdb
```
(비밀번호는 예시입니다. 백엔드 시작 시 `vector` 확장과 테이블을 자동 생성합니다.)

### 2. Redis (선택)
```bash
sudo apt-get install -y redis-server
sudo service redis-server start
```

### 3. 백엔드
```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

`backend/.env` 파일을 만듭니다 (Git에 올리지 마세요).
```env
OPENAI_API_KEY=your_openai_key        # 필수 (임베딩)
GOOGLE_API_KEY=your_google_key        # Gemini 사용 시
GROQ_API_KEY=your_groq_key            # Groq 사용 시
ANTHROPIC_API_KEY=your_anthropic_key  # Claude 사용 시 (선택)

# 선택 — 기본값이 있으며 위 docker 예시와 같은 로컬 DB를 가리킴
DATABASE_URL=postgresql://postgres:password@localhost:5432/ragdb
REDIS_URL=redis://localhost:6379
LANGSMITH_API_KEY=your_langsmith_key
LANGSMITH_PROJECT=rag-project
LANGSMITH_TRACING=true
PHOENIX_PROJECT=rag-chat
PHOENIX_COLLECTOR_ENDPOINT=http://localhost:6006/v1/traces
```

실행:
```bash
uvicorn main:app --reload
```
`Application startup complete`가 보이면 `http://localhost:8000/health`로 확인할 수 있습니다. (WSL에서 `/mnt/c` 경로로 실행하면 첫 기동이 1분 안팎 걸릴 수 있습니다.)

### 4. Arize Phoenix (선택, 별도 터미널)
```bash
python -m phoenix.server.main serve   # UI: http://localhost:6006
```
Phoenix가 없어도 서버는 동작합니다. 이 명령은 `arize-phoenix` 패키지의 서버 실행 방식을 적은 것이며 이번 문서 정리에서 다시 실행해 확인하지는 않았습니다.

### 5. 프론트엔드
```bash
cd frontend
npm install
npm run dev     # http://localhost:5173
```
Vite 개발 서버가 `/documents`, `/chat`, `/evaluate`, `/quiz`, `/conversations`, `/health`를 `127.0.0.1:8000`으로 프록시합니다.

> WSL의 `/mnt/c` 아래에서 프론트 파일을 Windows 쪽에서 수정하면 Vite가 변경을 감지하지 못할 수 있습니다. 그때는 `npm run dev`를 재시작하세요. 서버는 **Ctrl+C**로 종료하세요 (Ctrl+Z는 프로세스를 백그라운드로 보내 포트를 계속 점유합니다).

### 테스트
```bash
cd backend
python -m unittest discover -s tests -v
```
다음을 단위 테스트합니다: RRF·키워드 검색 동점 정렬, 검색 진단 옵션, 오프라인 RRF 재계산, 쿼리 생성 스크립트(외부 API·LLM 호출 없음). 키워드 테스트(`test_keyword_tie_break.py`)는 실행 중인 DB(읽기 전용 조회)가 필요하며, 오프라인 RRF의 30문항 재현 테스트는 환경 변수 `RAG_EVAL_RESULTS_DIR`에 외부 결과 폴더를 지정했을 때만 실행됩니다(미설정이면 건너뜀).

---

## 9. 프로젝트 구조

```
.
├── backend/
│   ├── main.py                   # FastAPI 진입점 (DB 초기화, Phoenix 설정)
│   ├── config.py                 # 환경변수
│   ├── routers/
│   │   ├── chat.py               # RAG 스트리밍, 메타 질문, 피드백, 모델 목록
│   │   ├── documents.py          # 업로드·삭제, 업로드 성능 기록
│   │   ├── conversations.py      # 대화 CRUD
│   │   ├── evaluate.py           # 응답 품질·임베딩 품질·업로드 성능 통계
│   │   └── quiz.py               # 퀴즈 생성·채점
│   ├── services/
│   │   ├── vector_store.py       # 청크 저장, Vector/Keyword 검색, RRF
│   │   ├── query_rewriter.py     # 쿼리 재작성 + HyDE
│   │   ├── embedder.py           # OpenAI 임베딩 (캐시 연동)
│   │   ├── document_parser.py    # PDF·DOCX·TXT·HWP·HWPX 파싱, 청킹
│   │   ├── history_manager.py    # 대화 토큰 제한·요약
│   │   ├── cache.py              # Redis 캐시
│   │   ├── db.py                 # 연결 풀, 스키마 생성
│   │   ├── trace_store.py, conversation_store.py
│   │   ├── readability_evaluator.py  # LLM-as-judge 가독성 평가
│   │   ├── langsmith_tracer.py, phoenix_tracer.py
│   │   └── llm/                  # Gemini·Groq·OpenAI·Claude 어댑터 (get_llm)
│   ├── retrieval_eval.py         # Vector vs Hybrid 검색 평가 (Recall@K, MRR@10, nDCG@K)
│   ├── retrieval_compare.py      # 두 방식의 Top-K 결과 나란히 보기
│   ├── retrieval_diagnostics.py  # 검색 후보·RRF 진단 기록 도구 (평가 전용, 기본 비활성)
│   ├── rrf_offline.py            # 저장한 후보 순위로 RRF 재계산 (DB·API 미사용)
│   ├── rrf_weight_experiment.py  # RRF 가중치 오프라인 실험
│   ├── rrf_k_experiment.py       # RRF k값 오프라인 실험
│   ├── generate_queries.py       # 평가용 Rewrite·HyDE 일괄 생성 (OpenAI API)
│   ├── merge_eval_set.py         # 질문·Rewrite·HyDE·GT 병합
│   ├── benchmark.py              # 기본 vs 향상 검색의 점수 비교 스크립트 (아래 참고)
│   ├── eval/                     # 평가 질문·Ground Truth (README에 형식과 판정 기준)
│   └── tests/                    # 동점 정렬·진단·오프라인 RRF·쿼리 생성 단위 테스트
├── docs/
│   └── 2026-10-26-retrieval-improvement/  # 검색 개선 이력, GT v2 구축, 실험 문서, 질문별 결과 CSV
└── frontend/
    └── src/
        ├── pages/                # ChatPage, EvaluatePage, QuizPage
        ├── components/           # ChatWindow, FileUpload, ModelSelector, SourceViewer, Layout
        │   └── evaluate/         # DashboardTab, EmbeddingTab, UploadTab, QuizTab
        └── types/index.ts
```

`benchmark.py`는 무작위 생성한 질문에서 기본 검색(벡터 점수)과 향상 검색(RRF 정규화 점수)의 평균 점수를 비교합니다. 두 점수는 척도가 달라 **관련도 지표가 아니므로** 이 README의 성능 평가에는 사용하지 않았습니다.

---

## 10. API 엔드포인트

| 영역 | Method | Path | 설명 |
|------|--------|------|------|
| 문서 | `POST` | `/documents/upload` | 업로드 (중복이면 `duplicate: true`) |
| | `GET` | `/documents/` | 목록 |
| | `DELETE` | `/documents/` , `/documents/{id}` | 전체 / 개별 삭제 |
| 채팅 | `GET` | `/chat/models` | 모델 목록 |
| | `POST` | `/chat/stream` | RAG 채팅 (SSE) |
| | `POST` | `/chat/feedback` | 👍 / 👎 |
| 대화 | `GET` `POST` | `/conversations/` | 목록 / 생성 |
| | `GET` `POST` | `/conversations/{id}/messages` | 메시지 조회 / 저장 |
| | `PATCH` `DELETE` | `/conversations/{id}` | 이름 변경 / 삭제 |
| 평가 | `GET` | `/evaluate/stats`, `/evaluate/traces`, `/evaluate/embedding-stats`, `/evaluate/upload-traces` | 통계·기록 조회 |
| | `DELETE` | `/evaluate/traces`, `/evaluate/upload-traces` | 기록 삭제 |
| 퀴즈 | `POST` | `/quiz/generate`, `/quiz/grade` | 생성 / 채점 |
| 기타 | `GET` | `/health` | 상태 확인 |

---

## 11. 현재 한계와 향후 계획

### 현재 한계
- **GT v2는 잠정 데이터**입니다: 모델 판정, 독립적인 사람 검증 없음, 경계 78쌍 미확정, 0점 누락 미검증. GT v1도 모델이 판정했습니다.
- **Hybrid의 전반적인 성능 우위는 확인되지 않았습니다.** 30문항 Baseline에서 평균 차이가 작고 질문별로 개선(13)과 악화(11)가 갈렸습니다. 평가셋은 30문항(유형당 5문항)으로 작습니다.
- **한국어 Keyword 검색 처리 한계**: `simple` 설정은 어절 전체를 토큰으로 저장하고 형태소 분석·조사 처리·접두 일치가 없습니다. 이 한계가 30문항 결과에 미치는 영향은 아직 분리하지 못했습니다.
- **서비스와 평가 조건이 다릅니다**: 평가는 `top_k=10`(후보 30개), 저장된 Rewrite·HyDE는 서비스 기본과 다른 모델이 생성했고 Vector-only도 HyDE 임베딩을 씁니다.
- **평가 재현 범위**: GT v2 입력과 원본 결과가 저장소에 없어 30문항 Baseline을 이 저장소만으로 다시 계산할 수 없습니다 ([6-5](#6-5-재현-범위와-실행)).
- 응답 캐시 키가 질문 문자열뿐이라 모델·`top_k`·대화 이력이 달라도 같은 답을 돌려줍니다.
- 메타 질문 판정이 부분 문자열 매칭이라 "요약" 등이 들어간 질문은 모두 요약 경로로 갑니다. 스트리밍 중 예외 메시지가 `error` 이벤트로 그대로 전달됩니다.
- Reranker와 벡터 인덱스(HNSW 등)는 없습니다(정확 계산).

### 향후 계획 (모두 아직 수행하지 않았고 효과는 미검증)
- **Keyword 검색 품질 진단**: 정답이 Keyword 후보에서 빠지는 이유를 분류(조사 부착, 용어 차이, 일반 확장어, 띄어쓰기 없는 PDF 문서)
- **Rewrite·HyDE 기여도 분리**: 질문 원문 임베딩과 HyDE 임베딩 비교, Rewrite 유무 비교
- 필요하면 RRF **후보 깊이** 실험 (줄이는 변형은 저장한 후보로 가능, 늘리는 변형은 재진단 필요)
- 사람이 검증한 Ground Truth와 평가 질문 확대, 경계 사례 확정
- 응답 캐시 키에 모델·`top_k` 포함, 문서 규모가 커지면 벡터 인덱스 도입, Reranker 도입 검토
