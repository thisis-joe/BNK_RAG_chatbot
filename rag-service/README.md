# Finance RAG Service

Spring Boot MVC 애플리케이션에서 호출하는 Python RAG 서비스입니다.

## 실행

대화형 상담은 [프로젝트 실행 순서](../README.md#실행-순서)에 따라 모델을 준비한 뒤 `RAG_GENERATION_MODE=local`로 실행합니다. GPU 없이 llama.cpp로 Qwen3 4B를 구동합니다. 설정을 생략하면 프로젝트의 `models/qwen-cpu.gguf`가 있을 때 local, 없을 때 template 모드를 선택합니다.

### 로컬 상담 08

`RAG_GENERATION_MODE=local`과 기본값 `RAG_DIALOG_VERSION=08` 조합은 단일 Python 프로세스로 실행합니다. 은행, 상품 및 후보 순서, 월 납입액과 목돈, 기간, 연령, 저축 목적, 미해결 질문과 근거를 구분합니다. 입력한 수치와 모델이 추정한 의도도 구분합니다. 과거 DB 로그를 대화 기억으로 읽지 않습니다.

### 새 브라우저 상담

- 첫 요청에 UUID `sessionId`와 `tabState=""`를 보냅니다. 이후 응답에서 받은 상태를 같은 은행·UUID에 한해 그대로 돌려보냅니다. Spring은 이 경로에서 대화 원문 배열을 Python으로 전달하지 않고 응답에 `no-store`를 설정합니다. 이력 ID와 이력 기반 피드백을 만들지 않습니다. 기존 DB의 과거 이력을 소급해서 지우지는 않습니다.
- 탭에는 `sessionStorage`로 화면 복원용 대화와 서명된 상태를 둡니다. Python은 요청 사이에 탭 상담을 세션 캐시에 두지 않습니다. 탭 상담은 30분이 지나도 유지됩니다. 상태는 구조화한 조건과 최근 근거를 담으며 과거 발화 전부를 모델에 재입력하지 않습니다. 서명은 변조 탐지용이며 암호화가 아닙니다. 상태를 로그에 기록하거나 다른 사람과 공유하지 마세요.
- 정상적인 같은 탭 새로고침은 직전 화면의 종료 시각과 탐색 유형을 확인한 뒤 복원합니다. 복제 탭이나 새 창에서는 복원을 거절합니다. 새 상담·은행 변경·상담 종료 시 이전 상태를 비우고 진행 중인 응답도 무시합니다. 탭이 닫히면 앱은 대화를 다시 불러오지 않습니다. 브라우저의 충돌 복구나 저장소 복사본까지 물리적으로 지워진다고 보장하지 않습니다. 저장소가 차단됐거나 용량을 초과하면 새로고침 시 복원되지 않을 수 있습니다.
- Python 프로세스를 다시 시작하면 서명 키가 바뀝니다. 위조·다른 탭의 UUID·은행 변경·키 변경이 감지되면 `RESET`을 반환합니다. 클라이언트는 상태와 UUID를 새로 만듭니다. 복사해 둔 유효한 상태와 UUID의 재사용을 서버가 별도로 추적하지 않습니다. 다중 워커나 인증이 필요한 운영 환경을 위한 방식은 아닙니다.

### 기존 API

`tabState`를 보내지 않은 클라이언트에는 기존 이력·피드백 저장이 적용됩니다. 같은 UUID로 상담을 잇되 서버 메모리에서 최대 512개, 유휴 30분까지 보존합니다. UUID가 없으면 한 번의 질문만 처리합니다. 평가용 `eval_server.py`는 합성 데이터 전용입니다. 실제 사용자 탭을 연결하지 마세요.

명확한 상담은 직접 추출이나 조항 선택으로 처리합니다. 모호한 질문은 로컬 모델로 주제를 분류하고, 짧은 항목은 모델이 쓴 문장에서 상품·항목·값·단서와 비교 순서를 검증합니다. 검증에서 탈락한 문장은 버립니다. 모드가 local이어도 요청마다 모델을 호출하지는 않습니다. `RAG_REALIZE=0`은 답변 문장 생성을, `RAG_DIRECT_ROWS=0`은 일부 조건의 직접 추출을 끕니다. `RAG_DIALOG_VERSION=07`은 기존 대화형 검색을 선택합니다. [실측과 한계](../docs/08-local-model-results.md)를 참고하세요.

- `DIRECT`는 일반 대화나 범위 안내, `RESET`은 상담 초기화입니다.
- `OK`는 근거를 첨부한 응답, `CLARIFY`는 확인 질문, `INSUFFICIENT_EVIDENCE`는 일부 또는 전체 보류입니다. 상태만으로 의미 정확성을 판정할 수 없습니다.
- `LLM_FALLBACK`은 모델 호출 또는 출력 처리 실패입니다. Spring은 Python 장애나 출처 불일치 시 `FALLBACK`과 재시도 안내만 반환합니다.
- `/health`의 generation은 선택한 모드입니다. 검증 인스턴스에는 `BNK_SYNC_ENABLED=false`를 설정해 공시 수집이 중복되지 않게 합니다.

## 기존 Gemma MLX 실행

```bash
cd rag-service
source .venv-rag-py312/bin/activate
export DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib
RAG_RETRIEVAL_MODE=hybrid \
RAG_GENERATION_MODE=mlx \
MLX_GENERATION_MODEL=mlx-community/gemma-4-e4b-it-4bit \
HF_MAX_NEW_TOKENS=260 \
uvicorn app:app --reload --port 8000
```

## 3차 Hugging Face LLM 생성 모드

검색된 근거 chunk를 Hugging Face LLM에 넣어 답변을 생성하려면 Python 3.12 가상환경에서 추가 의존성을 설치한다.

```bash
DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib python3.12 -m venv .venv-rag-py312
source .venv-rag-py312/bin/activate
export DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib
pip install -r requirements.txt
pip install -r requirements-llm.txt
```

Apple Silicon 로컬 실행 추천 모드:

```bash
RAG_GENERATION_MODE=mlx \
MLX_GENERATION_MODEL=mlx-community/gemma-4-e4b-it-4bit \
uvicorn app:app --reload --port 8000
```

full PyTorch Transformers 시험 모드:

```bash
RAG_GENERATION_MODE=hf \
HF_GENERATION_MODEL=google/gemma-4-E4B-it \
uvicorn app:app --reload --port 8000
```

현재 Mac 로컬 검증에서는 full PyTorch 모델이 MPS buffer 제한에 걸렸고, `mlx-community/gemma-4-e4b-it-4bit` + `mlx-vlm` 경로는 생성에 성공했다. LLM 생성 실패 시 서비스는 멈추지 않고 문서기반 추출 답변으로 fallback한다.

## 환경 변수

```bash
export DB_HOST=localhost
export DB_PORT=3306
export DB_NAME=finance_rag
export DB_USERNAME=finance
export DB_PASSWORD=finance
export RAG_GENERATION_MODE=mlx
export HF_GENERATION_MODEL=google/gemma-4-E4B-it
export MLX_GENERATION_MODEL=mlx-community/gemma-4-e4b-it-4bit
```

## API

```bash
curl -X POST http://localhost:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"bank":"BNK부산은행","question":"정기예금 금리를 비교할 때 무엇을 봐야 하나요?"}'
```

시연 시 `RAG_REALIZE=0`과 함께 `RAG_CLASSIFY_TIMEOUT_MS=1200`을 설정하면 안내·주제 분류를 최대 1.2초 기다립니다. 기본값 0은 분류를 끝까지 기다립니다. 제한을 켜면 분류기가 바쁠 때 다른 질문을 큐에 넣지 않고 안내나 확인 질문으로 이어갑니다. 이미 시작된 로컬 추론은 끝날 때까지 해당 입력을 처리할 수 있지만 늦은 결과는 버립니다. 이 설정은 문장 생성과 HTTP 요청 전체의 제한 시간이 아닙니다.
