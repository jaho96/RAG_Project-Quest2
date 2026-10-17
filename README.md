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
- 검색 품질(Retrieval Quality)을 Recall@K, MRR, nDCG@K로 측정하는 평가 스크립트와 Ground Truth
- 평가에서 드러난 한계의 원인 분석과 개선 가설 실험 ([7장](#7-발견한-한계와-개선-실험))

> 구현 상태 안내: 아래 기능은 코드로 구현되어 있습니다. 프론트엔드·API에 대한 자동화 테스트는 없고, 검색 정렬의 안정성만 단위 테스트가 있습니다. 검색 성능은 5개 질문의 오프라인 평가로만 확인했습니다.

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
- **Retrieval 평가 스크립트** — Ground Truth 기준 Recall@K·MRR·nDCG@K 계산 ([6장](#6-검색-성능-평가))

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
- 선택한 LLM으로 두 호출을 병렬 실행. 재작성 결과는 **키워드 검색에만**, HyDE 텍스트는 **임베딩(벡터 검색)에만** 사용. 질문 원문은 임베딩하지 않음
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

### 평가 방법
- **코퍼스**: 업로드한 문서 14개, 187청크 (문서 파일은 저장소에 포함되어 있지 않음)
- **질문**: 5개 (개념 2, 방법 1, 설계 1, 사용법 1). 질문과 저장된 `rewritten_query`·`hyde`는 `backend/eval/questions_gt_v1.json`에 있음 (생성 모델 gemini-2.5-flash)
- **방식**: 질문·방식(Vector-only, Hybrid)별로 `search(top_k=10)`을 한 번 실행한 Top-10 ranking을 K=5, K=10 cutoff로 평가. LLM은 호출하지 않으며 임베딩만 질문당 1회 사용
- **지표** (`backend/retrieval_eval.py`): Recall@K와 MRR은 관련도 2인 청크만 정답으로 계산, nDCG@K는 관련도 0·1·2를 gain 그대로(linear) 사용
- **Ground Truth v1** (`backend/eval/questions_gt_v1.json`): 정답 청크 51개 — 관련도 2(청크 하나로 질문에 직접 답할 수 있음) 28개, 관련도 1(관련은 있으나 단독으로 부족) 23개

### 결과 (Ground Truth v1, 5개 질문 평균)

| 검색 방식 | Recall@5 | Recall@10 | MRR | nDCG@5 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| Vector-only | 0.555 | 0.676 | 0.750 | 0.637 | 0.678 |
| Hybrid (현재 서비스 방식) | 0.526 | 0.650 | 0.600 | 0.586 | 0.645 |

Hybrid 순위는 RRF·키워드 동점 정렬 수정(커밋 `4afa92c`)이 적용된 코드로 얻은 것입니다. 수정 전 코드(`2fa05ef`)의 순위는 nDCG@10만 0.654로 다르고 나머지 지표는 같았습니다.

### 해석 시 주의
- **질문이 5개뿐**이어서 통계적으로 일반화할 수 없습니다. 질문 하나가 평균을 크게 바꿉니다 (예: q004는 관련도 2 정답이 13개라 Recall@5의 이론적 최댓값이 0.385).
- **GT v1은 모델이 판정한 데이터**입니다. 판정 기준은 사람이 정했지만 독립적인 사람 검증을 완료하지 않았습니다.
- **GT v0와 GT v1은 정답 기준이 달라 점수를 직접 비교하지 않습니다.** 기준이 바뀌면 같은 검색 결과도 점수가 달라집니다. 예를 들어 이전 기준(GT v0)에서는 같은 순위에서 Hybrid가 Recall·nDCG에서 더 높고 MRR만 낮았습니다. Vector와 Hybrid의 우열은 정답 기준에 민감합니다.
- 저장된 Top-10만 평가했고 K=5, 10만 계산했습니다.

### 실행
```bash
cd backend && source venv/bin/activate
python retrieval_eval.py --questions eval/questions_gt_v1.json
python retrieval_eval.py --ids q001 q004 --output <저장 경로>.json
```
평가하려면 같은 문서가 업로드된 DB가 필요하고(`chunk_id`는 문서를 다시 올리면 바뀜), OpenAI 임베딩 호출이 필요합니다. 정답 형식과 판정 기준은 `backend/eval/README.md`를 참고하세요.

---

## 7. 발견한 한계와 개선 실험

### 발견한 문제
GT v1 기준 5개 질문 평균에서 현재 Hybrid Search는 Vector-only보다 5개 지표 모두 낮게 나왔습니다. q004(클로드 코드 슬래시 명령어 사용법)를 분석하니 다음이 확인되었습니다.

- PostgreSQL `simple` 설정은 한국어를 형태소로 나누지 않고 어절 전체를 토큰으로 저장합니다. 그래서 쿼리 단어 `클로드`·`명령어`가 `클로드에서`·`vim명령어` 같은 어절과 일치하지 않습니다. 또 `#16` 청크는 '명령어' 대신 '명령'을 쓰는 등 용어 차이도 있었습니다.
- 관련도 2 정답 13개 중 6개가 키워드 쿼리와 매칭되지 않았고, 3개는 매칭되지만 키워드 순위가 31위 이하라 Top-30 제한에서 제외되었습니다. Vector 검색에서 2위·4위였던 두 청크(`#15`, `#16`)는 키워드 매칭이 없어 RRF에서 Vector 순위 항만 받았고, Hybrid Top-10에 들어오지 못했습니다.

### 개선 가설과 오프라인 실험
키워드 쿼리에 **접두 일치**(PostgreSQL `word:*`)를 적용하는 가설을 세우고, 읽기 전용 DB 조회와 저장된 Vector 순위를 이용한 RRF 재계산으로 검증했습니다 (서비스 코드는 수정하지 않음). 기존 방식으로 재구성한 Hybrid Top-10은 저장된 순위와 5개 질문 모두 일치했습니다.

| Ground Truth v1 평균 | Recall@5 | Recall@10 | MRR | nDCG@5 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| Hybrid (현재 서비스 방식) | 0.526 | 0.650 | 0.600 | 0.586 | 0.645 |
| Hybrid + 접두 일치 (실험) | 0.606 | 0.745 | 0.740 | 0.695 | 0.724 |
| Vector-only (참고) | 0.555 | 0.676 | 0.750 | 0.637 | 0.678 |

평균 지표는 올랐지만 다음 한계가 있습니다.

- **q004의 원래 문제는 해결되지 않았습니다.** `#15`는 접두 일치로 키워드에 매칭되었지만 키워드 Top-30 밖이었고, `#16`은 접두 일치로도 매칭되지 않았습니다. 둘 다 Hybrid Top-10에 들어오지 못했습니다.
- **q004의 일부 지표는 낮아졌습니다** (Recall@5, MRR, nDCG@5, nDCG@10).
- 평균 상승은 주로 q001~q003에서 나왔고, 일부는 접두 일치가 놓친 정답을 되찾아서가 아니라 키워드 Top-30의 구성·순서가 바뀌어 나타났습니다. 즉 세운 가설만으로는 설명되지 않습니다.
- 같은 순위를 GT v0로 채점하면 개선 폭이 달랐습니다. GT v1에서는 5개 지표가 +0.080 / +0.095 / +0.140 / +0.109 / +0.078 오른 반면, GT v0에서는 +0.054 / +0.004 / -0.010 / +0.051 / +0.015였습니다 (Recall@5, Recall@10, MRR, nDCG@5, nDCG@10 순).
- **질문 5개**와 모델이 판정한 GT에 근거한 결과라 일반적인 성능 향상을 주장할 수 없습니다.

따라서 접두 일치는 **추가 검증 후보**이며, **현재 서비스에는 적용되지 않았습니다.** 실험 스크립트와 보고서는 이 저장소에 포함되어 있지 않습니다.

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
RRF·키워드 검색 동점 정렬 테스트입니다. 키워드 테스트(`test_keyword_tie_break.py`)는 실행 중인 DB(읽기 전용 조회)가 필요합니다.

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
│   ├── retrieval_eval.py         # Vector vs Hybrid 검색 평가 (Recall@K, MRR, nDCG@K)
│   ├── retrieval_compare.py      # 두 방식의 Top-K 결과 나란히 보기
│   ├── benchmark.py              # 기본 vs 향상 검색의 점수 비교 스크립트 (아래 참고)
│   ├── eval/                     # 평가 질문·Ground Truth (README에 형식과 판정 기준)
│   └── tests/                    # 검색 동점 정렬 단위 테스트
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

## 11. 향후 개선 방향

아래는 **아직 구현하지 않은** 항목입니다.

- 한국어 형태소 분석 또는 조사 처리를 키워드 검색에 도입 (7장의 원인 분석 기반)
- 접두 일치의 효과를 더 많은 질문과 사람이 검증한 정답으로 재검증하고, 용어 차이(`명령어` vs `명령`)를 다루는 방법 검토
- Reranker 도입 검토
- 평가 질문 확대와 독립적인 사람 검증을 거친 Ground Truth, 경계 사례 민감도 확인
- 응답 캐시 키에 모델·`top_k`를 포함, 문서 규모가 커지면 벡터 인덱스(HNSW 등) 도입
