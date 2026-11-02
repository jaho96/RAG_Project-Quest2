# CLAUDE.md — RAG Chat 프로젝트 작업 안내

Claude Code가 이 프로젝트를 이해하고 안전하게 작업하기 위한 메모. 프로젝트 소개·기능 설명·평가 결과 표는 `README.md`에 있으니 여기서는 **코드 진입점, 실행/테스트 방법, 평가 기준, 환경 함정, 합의된 작업 방식, 현재 한계**만 적는다.
(기록 시점: 2026-10-17. §7·§9·§10은 2026-11-02에 30문항 GT v2 잠정 Baseline 내용을 보강했다. 모델 목록·무료 한도·커밋 해시는 바뀔 수 있으니 필요하면 다시 확인할 것.)

## 1. 프로젝트 한 줄 요약
문서를 업로드하고 대화하는 RAG 챗봇. FastAPI 백엔드(`backend/`) + React/Vite 프론트(`frontend/`) + PostgreSQL(pgvector) + Redis(선택).
검색은 Vector + Keyword(PostgreSQL `tsvector`/`ts_rank`, **BM25 아님**) → RRF 결합(Hybrid). 쿼리 재작성 + HyDE 사용. 임베딩은 OpenAI `text-embedding-3-small`.

## 2. 코드 진입점
| 무엇 | 위치 |
|---|---|
| 앱 시작·DB 초기화·Phoenix 설정 | `backend/main.py` |
| RAG 스트리밍(SSE), 메타 질문, 응답 캐시 확인 | `backend/routers/chat.py` (`/chat/stream`) |
| 검색(Vector/Keyword/RRF), 청크 저장 | `backend/services/vector_store.py` (`search(..., mode="hybrid"\|"vector", include_chunk_id=False)`) |
| 쿼리 재작성 + HyDE (병렬, 실패 시 원 질문) | `backend/services/query_rewriter.py` |
| 파싱·청킹 (900자/오버랩 200자/최소 100자) | `backend/services/document_parser.py` |
| 임베딩·Redis 캐시(임베딩 24h, 응답 1h) | `backend/services/embedder.py`, `cache.py` |
| 대화 히스토리 요약·토큰 제한 | `backend/services/history_manager.py` |
| 스키마(`content_tsv` 생성 열 + GIN) | `backend/services/db.py` |
| LLM 어댑터 | `backend/services/llm/` |
| 검색 평가 | `backend/retrieval_eval.py`, `retrieval_compare.py`, `eval/` (오프라인 RRF 도구 `rrf_offline.py` 등은 RI-003-E2~E4 참조, 미커밋일 수 있음) |
| 프론트 | `frontend/src/` (모델 목록은 `types/index.ts`) |

검색 동작 요약 (코드 기준, 자세한 건 `vector_store.py`)
- Vector: `embedding <=> 쿼리` 코사인 거리, 상위 `top_k×3`. 벡터 인덱스(HNSW/IVFFlat) 없음(정확 계산).
- Keyword: `to_tsvector('simple', content)`, 쿼리는 불용어·1글자 제거 후 `" | "`(OR)로 결합한 `to_tsquery('simple', ...)`, `ts_rank`, 상위 `top_k×3`.
- RRF: `Σ 1/(60+순위)`, 0~1로 정규화한 값이 `score`(순위 기반 점수이며 관련도 확률이 아님).
- **동점 정렬은 결정적**: 키워드 SQL은 `ts_rank DESC, filename, chunk_index, chunk_id`, RRF도 `(−점수, filename, chunk_index, chunk_id)` (커밋 `4afa92c`). 점수 계산식은 바뀌지 않았다.
- 한국어 형태소 분석, 접두 일치(`:*`), Reranker는 **구현되어 있지 않다**.
- 쿼리 재작성 결과는 키워드 검색에만, HyDE 텍스트는 임베딩(벡터 검색)에만 쓰인다. 질문 원문은 임베딩하지 않는다.
- 키워드 SQL이 예외를 내면 조용히 Vector만 사용한다.

## 3. 로컬 실행 (Windows + WSL) — 함정 많음
- **Docker Desktop을 먼저 켜고** `docker start ragdb` (pgvector 컨테이너, 5432). 다른 `ib-*` 컨테이너들은 이 프로젝트와 무관.
- **백엔드 venv는 WSL(Linux)에서 만들어졌다** (`backend/venv/bin/...`, Python 3.12.3). Windows의 `uvicorn.exe`로는 안 돌아간다.
  - WSL 배포판 이름은 `Ubuntu`. `wsl -d Ubuntu ...` 로 실행.
  - 백엔드: `cd backend && source venv/bin/activate && uvicorn main:app --reload` (첫 기동은 `/mnt/c` 때문에 1분 안팎 걸림. `Application startup complete` 확인)
  - 프론트: WSL에서 `cd frontend && npm run dev` → http://localhost:5173. **Node/npm은 WSL에만 있다** (Windows·Git Bash에는 없음).
  - WSL의 **비대화형 bash(Claude가 스크립트로 부를 때)에서는 `source ~/.nvm/nvm.sh`를 먼저 해야** node/npm/npx가 잡힌다.
  - 프론트 빌드 검증: `npx tsc --noEmit`, `npx vite build --outDir /tmp/rag_dist_check --emptyOutDir` (저장소에 `dist/`가 생기지 않도록 임시 폴더로 출력).
  - Redis는 WSL에서 응답함(선택 기능). 꺼져 있으면 `sudo service redis-server start`. 파이썬 `redis` 패키지는 `requirements.txt`에 선언되어 있다(Redis 서버가 없어도 `cache.py`가 import하므로 필요).
- **테스트**: `cd backend && source venv/bin/activate && python -m unittest discover -s tests -v`
  - `tests/test_rrf_tie_break.py`(DB 불필요), `tests/test_keyword_tie_break.py`(로컬 Postgres에 **읽기 전용 SELECT**만 실행. DB가 없거나 비어 있으면 건너뜀). 2026-10-17 기준 16개 통과, 건너뜀 없음.
  - 외부 API·LLM 호출 없음. 프론트/API 자동화 테스트는 없다.
- 프로젝트 경로에 **한글·공백**이 있다 (`바탕 화면`). 따옴표 필수.
  - Claude가 PowerShell/Git Bash에서 WSL 명령을 부를 때 인용이 자주 깨진다 → **bash 스크립트 파일을 scratchpad에 쓰고 `wsl -d Ubuntu -e bash /mnt/c/.../script.sh`로 실행**하는 방식이 안정적. 스크립트 안에서 `cd /mnt/c/Users/jaho3/OneDrive/*/it/study/rebootcam/Quest2/RAG_Project-Quest2`처럼 글롭으로 한글 구간을 피했다.
  - Git Bash에서 `wsl.exe` 인자의 `/mnt/...` 경로는 `C:/Program Files/Git/`이 앞에 붙어 깨진다 → PowerShell에서 호출.
  - PowerShell 5.1의 `Set-Content -Encoding utf8`은 BOM을 붙인다. 한글이 든 파일은 Write 도구로 쓰는 편이 안전.
  - heredoc 안에서 `\` 이스케이프가 깨지는 경우가 있다 → 복잡한 Python은 파일로 쓰거나 `chr(92)` 등을 쓴다.
- **줄바꿈**: `core.autocrlf=true`라 추적 파일은 index가 LF, 작업트리가 CRLF다. 파일을 통째로 다시 쓸 때는 CRLF를 유지해야 diff가 줄 전체로 번지지 않는다(`git ls-files --eol <파일>`로 확인).
- **Vite가 Windows 쪽 수정 파일을 감지 못한다** (`/mnt/c` 감시 한계). 프론트 파일을 바꿨으면 `npm run dev`를 재시작하고 새로고침. (백엔드 `--reload`는 감지됨.) `vite.config.ts`에 `usePolling`은 아직 안 넣었다.
- `while read` 반복문 안에서 `docker exec -i`를 쓰면 stdin을 먹어 첫 항목만 처리된다 → `-i`를 빼거나 `< /dev/null`.
- VS Code에서 localhost 링크가 VS Code 안에서 열리는 문제는 미해결. 브라우저 주소창에 직접 입력하는 게 확실.
- `pip check`에 opentelemetry 패키지 버전 충돌 경고가 이미 있다(이번 작업과 무관, 미해결).

## 4. LLM / API 키 상태
`.env`에 키가 있다 (**값은 절대 출력·커밋 금지**, `.env`는 git 추적 안 됨).
- **OpenAI**: 임베딩과 gpt-4o 계열에 쓰임. **유료 종량제**. 문서 업로드·질문 임베딩에 항상 쓰이므로 이 키가 죽으면 검색 자체가 안 된다. 평가 스크립트도 질문당 HyDE 임베딩 1회를 호출한다(Redis 캐시가 있으면 생략될 수 있음).
- **Claude(Anthropic)**: `ANTHROPIC_API_KEY`가 비어 있음. API 키 발급+크레딧 충전이 필요(Claude.ai 구독과 별개).
- **Groq / Google Gemini**: 키 유효(무료). 예전 모델명은 서비스 종료로 404였고 현재 모델로 교체했다.
  - UI 노출 모델: Gemini `2.5-flash`(기본), `2.5-flash-lite`, `3.5-flash`, `3.8-flash` / Groq `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`
  - Groq 무료 한도(공식 문서 기준): 모델당 분당 30회·일 1,000회·분당 8K 토큰·일 200K 토큰. 질문 1번에 LLM이 약 4번(재작성·HyDE·답변·가독성 평가) 호출되고 컨텍스트가 커서 토큰이 먼저 바닥난다.
  - Gemini 무료 한도 숫자는 확인 못 함(AI Studio 대시보드에서만 보임).
  - 모델 이름은 자주 바뀐다. 쓰기 전에 각 제공사의 모델 목록 API로 확인할 것.
- **유료 모델(OpenAI/Claude)은 UI에서만 숨김**: `frontend/src/types/index.ts`의 `PAID_MODEL_OPTIONS`로 분리. 백엔드 코드(`services/llm/`)는 그대로.
- 기본 provider/model은 `gemini` / `gemini-2.5-flash` (`routers/chat.py`, `routers/quiz.py`, `benchmark.py`).

## 5. DB 현황 (평가 기준 데이터)
- 14개 문서, **187청크**: 머신러닝교과서 ch1~ch8, 에이전트_엔지니어링1·2, 클로드코드_20260111, DB모델링, LLM_ch1_2, rag시스템구축하기, RAG_환경설정.
- 청크 크기 약 900자, 오버랩 200자 → 인접 청크에 같은 내용이 중복된다.
- `document_chunks.chunk_id` = `{문서UUID}_{청크번호}` (UNIQUE). 문서를 지우고 다시 올리면 UUID가 바뀌어 **평가 정답(Ground Truth)의 chunk_id가 깨진다** → `filename`+`chunk_index`로 재매핑.

## 6. Git
- 원격 `origin`은 `https://github.com/jaho96/RAG_Project-Quest2.git`. 같은 저장소가 `jaho96/RAG-chat-with-evaluation`으로 **이름이 바뀐 것**으로 확인됨(2026-10-17: 두 주소의 `ls-remote` ref가 동일, 이전 주소 접속 시 새 주소로 리다이렉트). 필요하면 `git remote set-url origin https://github.com/jaho96/RAG-chat-with-evaluation.git` (**사용자 확인 후**).
- 브랜치: `main`이 기준. `retrieval-evaluation` 브랜치는 병합 후에도 지우지 않고 남겨 둠.
- **WSL 안의 `git status`는 CRLF 차이로 가짜 변경이 잔뜩 보인다.** 실제 상태는 Windows git(PowerShell/Git Bash)으로 확인.
- 커밋·푸시는 **사용자가 요청할 때만**. 커밋 메시지 끝에 Claude 공동 작성자 줄(시스템 지침)을 붙인다. `.env`·키·`backend/benchmark_result.json`(gitignore됨)은 커밋하지 않는다.
- 추적 중이지만 코드·문서가 참조하지 않는 파일: `backend/traces.db`, `backend/wiki_checkpoint.json`, `backend/wiki_history_preview.jsonl`. 삭제 여부는 사용자가 정한다(임의로 지우지 말 것).

## 7. Retrieval 평가
목적: Vector-only vs Hybrid(Vector + Keyword + RRF)의 검색 성능을 같은 조건에서 비교. 이 지표는 **검색 품질**이며 최종 답변 품질이 아니다.

파일
- `backend/retrieval_eval.py`: Recall@5/10, MRR, nDCG@5/10 + 질문별 순위 변화 + macro average. **LLM 미호출**, 저장된 `rewritten_query`·`hyde` 필수. 기본 입력은 `eval/questions.json`(GT v0). GT v1은 `--questions eval/questions_gt_v1.json`.
- `backend/retrieval_compare.py`: 같은 입력으로 두 방식의 Top-K를 나란히 출력(지표 없음).
- `backend/eval/questions.json`: **GT v0** (원본, 수정 금지).
- `backend/eval/questions_gt_v1.json`: **GT v1** — 질문 5개(q001 랜덤 포레스트, q002 과대적합 감소, q003 에이전트 도구 호출 설계, q004 Claude Code 슬래시 명령어, q005 SVM 마진), 정답 청크 51개(relevance 2가 28개, 1이 23개).
  - 질문별 (relevance=2, relevance=1) 개수: q001 (1,3), q002 (6,1), q003 (7,10), q004 (13,8), q005 (1,1).
- `backend/eval/README.md`: 스키마·relevance 기준·평가 프로토콜 (**상세는 여기를 볼 것**).

평가 기준 (임의로 바꾸지 말 것)
- relevance=2: 청크 단독으로 직접 답변 가능 / 1: 관련은 있으나 단독으로는 부족 / 0: 용어만 언급(데이터에 기록 안 함).
- 오버랩으로 같은 핵심 내용이 인접 두 청크에 있고 둘 중 무엇을 검색해도 답변에 충분하면 둘 다 relevance=2.
- Recall@K·MRR은 relevance=2만 relevant. nDCG는 0/1/2 graded, **gain은 linear**.
- **검색은 질문/방식별 `search(top_k=10)` 한 번만** 실행하고 그 Top-10을 K=5, K=10 cutoff로 평가. `top_k=5`를 따로 돌리지 않는다(Hybrid가 내부적으로 `top_k×3` 후보를 쓰므로 `top_k`가 바뀌면 RRF 후보 집합이 달라짐).
- Vector 점수(cosine)와 RRF 점수는 서로 비교하지 않는다. 순위·포함 여부만.
- **GT v0와 GT v1은 정답 판정 기준이 달라 점수를 직접 비교하지 않는다.** 점수 차이는 검색 성능 변화가 아니라 정답 기준 변경의 효과다.
- **GT v1은 모델이 판정한 값이며 독립적인 사람 검증을 완료하지 않았다.** 정답을 자동 확정하지 말고, 바꾸려면 후보와 근거를 보여 준 뒤 사용자가 기준을 정한다.
- 질문이 5개뿐이므로(30문항 GT v2도 유형당 5문항) **통계적 일반화 금지**, 결과에 소규모 평가셋임을 명시.

결과 (macro average, 5문항; 같은 저장 순위를 두 GT로 채점. 순서: Recall@5 / Recall@10 / MRR / nDCG@5 / nDCG@10)

| 방식 | GT v1 | GT v0 (과거 기준선) |
|---|---|---|
| Vector-only | 0.555 / 0.676 / 0.750 / 0.637 / 0.678 | 0.536 / 0.743 / 0.900 / 0.631 / 0.666 |
| Hybrid + RRF (현재 코드) | 0.526 / 0.650 / 0.600 / 0.586 / 0.645 | 0.607 / 0.764 / 0.850 / 0.643 / 0.690 |

- GT v1에서는 Hybrid가 Vector보다 5개 지표 모두 낮고, GT v0에서는 Hybrid가 Recall·nDCG가 높고 MRR만 낮다 → 우열이 정답 기준에 민감하다. 기준이 달라 두 열을 성능 변화로 읽지 않는다.
- 동점 정렬 수정 전 코드(`2fa05ef`)의 Hybrid는 GT v1에서 nDCG@10만 0.654로 다르고 나머지는 같았다(GT v0 nDCG@10은 0.691).
- 결과 해석·발표 자료(PPT 결과표)는 사용자가 직접 구성한다. 해석을 요청받으면 5문항 소규모 평가셋이라는 한계를 반드시 함께 적는다.
- 이 수치의 원본 결과 파일(오프라인 평가 JSON, q004 분석 리포트, 접두 실험 리포트)은 **저장소에 없고** 이 PC의 `C:\Users\jaho3\rag_eval_results\2026-10-16\` 아래에만 있다. 저장소의 공개 자료처럼 인용하지 말 것.

q004 원인과 접두 일치 오프라인 실험 (서비스에는 적용 안 함)
- q004에서 관련도 2 정답 13개 중 6개는 키워드 쿼리에 매칭되지 않는다. `simple` 설정이 한국어 조사가 붙은 어절을 통째로 토큰화하고(`클로드에서`, `vim명령어`), 문서가 '명령어' 대신 '명령'을 쓰는 등 용어 차이가 있기 때문. 3개는 매칭되지만 키워드 31위 이하라 Top-30 제한으로 빠진다.
- 가설: 키워드 쿼리에 접두 일치(`word:*`)를 적용. 읽기 전용 DB 조회 + 저장된 Vector 순위로 RRF를 재계산해 검증(서비스 코드 미수정, 기존 방식 재구성이 저장 순위와 5문항 모두 일치).
- GT v1 결과(접두 Hybrid): 0.606 / 0.745 / 0.740 / 0.695 / 0.724 — 평균은 올랐지만 **q004의 원래 문제(`#15`, `#16`이 Hybrid Top-10 밖)는 해결되지 않았고** q004 일부 지표는 낮아졌다. 평균 상승은 q001~q003의 키워드 Top-30 구성 변화에서 나왔고 가설만으로 설명되지 않는다. GT v0로 채점하면 개선 폭이 달랐다. 5문항·모델 판정 GT 기반이라 일반화 불가 → **적용 권장 수준이 아닌 "추가 검증 후보"**.

**웹 UI는 만들지 않기로 했다.** 평가 대시보드에 "검색 품질" 탭을 만들어 봤지만 사용하지 않기로 해서 되돌렸다. Retrieval 평가는 오프라인 스크립트와 PPT 결과표로 보여줄 예정이므로 UI를 다시 제안·추가하지 않는다.

실행: `cd backend && source venv/bin/activate && python retrieval_eval.py --questions eval/questions_gt_v1.json` (필요 시 `--ids q001 q004 --output <경로>.json`). 임베딩 호출이 필요하다. `--output`은 같은 경로가 있으면 **덮어쓴다** → 새 경로를 쓴다.

30문항 GT v2 잠정 Baseline (2026-11-02, 상세는 `docs/2026-10-26-retrieval-improvement/`의 RI-011과 `experiments/RI-011-E1-gt-v2-30q-provisional-baseline.md`)
- 입력: 질문 `eval/questions_v2_draft.json`(30개; q027은 수정된 문장) + Rewrite·HyDE(OpenAI `gpt-5.6-terra`로 생성, q027 재생성) + GT v2 스냅샷을 `merge_eval_set.py`로 병합한 파일을 `retrieval_eval.py --questions`에 준다. 코드는 바꾸지 않았다. **재현 조건**: q027 수정이 반영된 `questions_v2_draft.json`이 필요하다(옛 문장이면 쿼리·GT 파일과 질문 문장이 달라 병합 검증이 실패한다). Baseline 실행 시점(HEAD `075f877`)에서는 이 수정과 `merge_eval_set.py`·`generate_queries.py`가 아직 커밋되지 않은 상태였고 이후 커밋에 포함됐다(`git log -- <파일>`로 확인).
- 결과 (macro, 30문항, 순서: Recall@5 / Recall@10 / MRR@10 / nDCG@5 / nDCG@10): Vector-only 0.655 / 0.764 / 0.756 / 0.669 / 0.710, Hybrid 0.686 / 0.752 / 0.767 / 0.704 / 0.716. 평균 차이는 작고 모든 지표의 탐색적 95% 구간이 0을 포함한다. 질문별 nDCG@10은 개선 13 · 동일 6 · 악화 11. **Hybrid의 전반적인 우월성은 확인되지 않았다.**
- **GT v2는 잠정 평가 데이터다**: 전체 5,610건 판정은 모델이 했고 양성 220건만 추가 의미 검토를 했다. 경계 78쌍 미확정, 0점 5,390건의 정답 누락 검증·사람 검증·Pooling 미수행, q023 승인 변경 미반영, q005~q009 `first_pass`/재판정본 병합 규칙 미정. **GT v0/v1의 5문항 결과와 직접 비교하지 않는다.** Vector-only는 질문 원문이 아닌 HyDE 임베딩을 쓰고, 쿼리 생성 모델은 서비스 기본(Gemini)과 다르다.
- 원본 결과(`retrieval_eval_result.json`, 보고서 3종, 스냅샷)는 **저장소에 없고** `<rag_eval_results>\2026-11-02-baseline-gtv2-provisional\` 아래에만 있다. GT v2 구축·검토 자료는 `...\2026-10-27-gt-v2\`에 있다. 저장소의 공개 자료처럼 인용하지 말 것.
- 후속 개선 후보(**모두 미구현·미검증**): ① 평가 로그 보강(벡터 상위 30·키워드 분기 상태 저장) → RRF 후보 깊이·가중치 오프라인 비교, ② 키워드 검색 품질과 무공백 문서(q015·q024·q029) 원인 확인, ③ Rewrite·HyDE 기여 분리. 계획을 보여 주고 확인받은 뒤 진행한다.
- **2026-11-02~03 진행(상세는 `docs/2026-10-26-retrieval-improvement/experiments/RI-003-E1~E4`, 질문별 지표는 `docs/.../results/`)**: ①의 평가 로그 보강(`retrieval_eval.py --diagnostics-output`, `search(..., diagnostics=dict)`)과 30문항 오프라인 RRF 재현(Top-10 30/30), 가중치 4설정·k 5값 오프라인 비교를 마쳤다. **서비스 설정은 바뀌지 않았다**: RRF `k=60`, Vector/Keyword 가중치 1.0/1.0, 후보 깊이 `top_k×3`. 가중치·k에서 적용할 만한 개선 근거가 없었다(최대 nDCG@10 +0.008, 개선·악화 균형, GT 잠정). 교집합 우선(양쪽 후보에 있는 청크가 먼저)은 `후보 깊이 < k+2`의 수식 결과로 확인했다. **후보 깊이 비교와 ②·③은 미수행.** 오프라인 도구(`rrf_offline.py`, `rrf_weight_experiment.py`, `rrf_k_experiment.py`, `retrieval_diagnostics.py`)와 진단 옵션 변경은 작성 시점에 **미커밋**이다.

## 8. 사용자와의 작업 방식 (지금까지 합의된 것)
- 한국어로 소통. 큰 변경은 **먼저 분석·계획을 보여주고 확인받은 뒤** 구현. "결과를 먼저 보여달라"는 요청이 많다.
- 평가 작업에서는 **결과를 좋게 보이도록 가공하지 않는다**. 정답(Ground Truth)을 자동 확정하지 않는다.
- **검색 알고리즘·평가 코드·GT·원본 `questions.json`은 사용자가 명시적으로 요청하거나 승인한 범위에서만 수정한다.** (과거에 "더 수정하지 않기로 했다"고 적었던 것은 영구 금지가 아니다. 개선 실험을 하려면 먼저 계획을 보여 주고 확인받는다.) 요청 범위 밖의 수정은 하지 않고, 기존 서비스 동작은 건드리지 않은 채 평가 경로에서만 분기한다.
- 모르는 것·확인 못 한 것은 "확인 못 함"이라고 말한다 (예: Gemini 무료 한도, VS Code 링크 설정 효과, GitHub 렌더링).
- 작업을 되돌릴 때는 `git reset --hard`처럼 다른 작업까지 날릴 수 있는 방식을 쓰지 않고, **대상 파일만 선택적으로** 되돌린다(`git checkout HEAD -- <파일>`, 새 파일은 삭제). 되돌린 뒤 `git status`/`git diff`로 확인한다.
- "코드 수정하지 말고 실행만" 같은 지시는 문자 그대로 지킨다. 출력 형식이 다르면 코드를 고치지 말고 결과를 정리해서 보여준다.
- 구현 후 "먼저 변경 내용을 알려달라"고 하면 커밋·푸시 없이 보고하고, 사용자가 확인한 뒤 요청할 때 커밋한다. 커밋은 목적별로 나눈다.
- README는 GitHub 방문자용이므로 확인되지 않은 기능·성능을 쓰지 않는다. 구현하지 않은 것(형태소 분석, 접두 일치, Reranker)을 구현된 것처럼 쓰지 않는다.

## 9. 현재 한계와 알려진 문제 (미수정)
- 응답 캐시 키가 질문 문자열(앞뒤 공백 제거·소문자)뿐이라 모델·`top_k`·대화 이력이 달라도 같은 답을 돌려준다.
- 메타 질문 판정이 부분 문자열 매칭이라 "요약" 등이 들어간 모든 질문이 요약 경로로 간다. SSE `error` 이벤트가 예외 메시지를 그대로 보낸다.
- Hybrid가 GT v1 기준으로 Vector보다 낮게 나오는 원인(키워드 검색의 한국어 처리) 분석은 끝났지만 개선은 서비스에 적용하지 않았다.
- 평가셋은 5문항(GT v1)과 30문항(GT v2 잠정)이 있으며 둘 다 모델 판정이고 사람 검증이 미완료다. GT v2는 경계 78쌍·0점 누락이 미검증이다.
- 30문항 Baseline에서 Hybrid의 우월성이 확인되지 않았고 질문별로 개선(13)·악화(11)가 갈렸다. 원인(키워드 일반 확장어, 무공백 문서 등)은 가설 단계이며 서비스에 적용한 개선은 없다.
- `eval/README.md`는 여전히 GT v0 중심 문서다(GT v1 평가 결과표는 거기에 없고 루트 `README.md`에 있음).

## 10. 다음에 할 만한 일 (미정, 사용자 결정 필요)
- 발표 자료(PPT)의 Retrieval 평가 결과표 정리 (사용자 진행).
- 평가셋 확대(질문 수·카테고리 다양화)는 30문항 질문 설계와 GT v2 잠정 구축까지 진행됨. 남은 일은 GT v1·v2의 사람 검증, 경계 78쌍 확정, q023 승인 변경의 반영 방식, q005~q009 판정본 병합 규칙(모두 사용자 결정). Ground Truth를 추가·수정할 때 `eval/README.md`와 GT v2 지침을 따를 것.
- 30문항 Baseline 이후 개선 후보: 평가 로그 보강 → RRF 오프라인 비교(우선순위 1; 가중치·k는 완료, 후보 깊이 미수행), 키워드 품질·무공백 문서(2), Rewrite·HyDE 분리(3). 계획 확인 후 진행한다.
- 키워드 검색 개선(한국어 처리·접두 일치 등)의 추가 검증, Reranker 검토, 응답 캐시 키 개선, 벡터 인덱스 — 모두 계획 확인 후.
- `vite.config.ts` `usePolling` 추가, 원격 URL 갱신(`git remote set-url`, 사용자 확인 후), push.

## 11. 검색 개선 기록 관리 규칙
RAG 검색 성능 개선의 문제·실험·결과는 **`docs/2026-10-26-retrieval-improvement/`** 한 폴더에서 누적 관리한다 (`README.md` 현재 상태 요약, `improvement-history.md` 문제별 이력, `experiments/` 개별 실험). `2026-10-26`은 체계를 처음 만든 날짜이므로 **날짜별 상위 폴더를 새로 만들지 않는다**. 개별 실험 날짜는 해당 실험 문서 안에 적는다.

1. 검색 개선 작업을 시작하기 전에 그 폴더의 `README.md`와 `improvement-history.md`를 먼저 읽는다.
2. 기존 문제와 관련된 작업이면 **새 RI 번호를 만들지 않고 기존 RI를 갱신**한다. 새로운 문제를 발견하면 다음 RI 번호를 부여한다. 해결된 문제도 삭제하지 않는다.
3. 새 실험을 수행하면 `experiments/`에 `RI-번호-E일련번호-제목.md`로 기록한다 (작성 규칙·템플릿은 `experiments/README.md`). **실제로 수행한 실험만** 문서로 만들고, 하지 않은 실험의 결과를 쓰지 않는다.
4. 결과에는 평가 데이터셋 버전, 실험 조건, 지표, 변경 전후 값을 함께 적는다. 새 결과는 기존 결과를 지우지 않고 날짜·조건을 붙여 추가한다. 개선 전후는 같은 평가 조건에서만 비교하고, GT v0와 GT v1처럼 정답 기준이 다른 점수는 직접 비교하지 않는다.
5. **확인된 사실과 검증되지 않은 가설을 구분**한다. 가설을 원인처럼 쓰지 않고, 특정 질문에서 본 현상을 전체 문제로 일반화하지 않는다. 5문항 평가는 소규모라는 한계를 적는다. 검증 안 된 효과는 `미검증`으로 표시한다.
6. **근거의 위치를 구분**한다: `[Git]`(저장소) / `[로컬 전용]`(예: `C:\Users\jaho3\rag_eval_results\2026-10-16\`) / `[로컬 전용·대화 기록에서 복원]`(유실 자료를 대화 기록에서 복원해 보관한 파일; 원본이 아님) / `[Scratchpad]`(임시 작업 폴더; 자료가 사라질 수 있으므로 근거로 쓰는 중요한 파일은 안정적인 로컬 폴더에 보관) / `[확인되지 않음]`. 저장소에 없는 파일을 있는 것처럼 쓰지 않고, 로컬 전용 결과 파일을 저장소에 복사하지 않는다. 확인하지 못한 수치는 "원본 미확인"으로 표시한다.
7. **실제 적용한 변경과 실험만 진행한 변경을 구분**한다. 기능이 구현됐다는 사실만으로 성능이 개선됐다고 쓰지 않는다.
8. 작업이 끝나면 관련 문서(해당 RI, 실험 문서, `README.md` 상태 표, 필요하면 이 파일의 7장)를 갱신해야 하는지 확인하고, 필요하면 갱신한다.
9. 문서 기록을 이유로 서비스 코드, 검색 알고리즘, 평가 데이터(GT·질문)를 임의로 변경하지 않는다. 문서 갱신은 해당 작업에서 허용된 파일 수정 범위 안에서만 한다.
10. 문서에 API 키·환경 변수 값·인증 정보를 쓰지 않는다. 문서 간에는 상대 경로 Markdown 링크를 쓴다.
