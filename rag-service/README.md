# Finance RAG Service

Spring Boot MVC 애플리케이션에서 호출하는 Python RAG 서비스입니다.

## 실행

대화형 상담은 [프로젝트 실행 순서](../README.md#실행-순서)에 따라 모델을 준비한 뒤 `RAG_GENERATION_MODE=local`로 실행합니다. GPU 없이 llama.cpp로 Qwen3 4B를 구동합니다. 설정을 생략하면 프로젝트의 `models/qwen-cpu.gguf`가 있을 때 local, 없을 때 template 모드를 선택합니다.

### 로컬 상담 08

`RAG_GENERATION_MODE=local`과 기본값 `RAG_DIALOG_VERSION=08` 조합은 단일 Python 프로세스로 실행합니다. Spring은 은행과 UUID 형식의 `sessionId`를 전달합니다. 세션별로 상품, 후보 순서, 고객이 밝힌 조건, 의도와 출처를 보관합니다. 같은 ID라도 은행을 바꾸면 상태를 폐기합니다. 최대 512개를 유지하고 30분 이상 사용하지 않은 세션은 다음 접근 때 만료 처리합니다. 프로세스를 재시작하면 사라집니다. 여러 워커나 서버 사이에서 공유하지 않습니다. 세션 ID는 인증 수단이 아닙니다.

브라우저는 이전 버전 호환을 위해 최근 메시지도 보냅니다. 08은 클라이언트의 이력과 과거 DB 로그를 기억으로 읽지 않습니다. 질문 기록과 피드백의 DB 저장은 별개입니다. 초기화는 대화 상태만 지웁니다.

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
