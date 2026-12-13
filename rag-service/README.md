# Finance RAG Service

Spring Boot MVC 애플리케이션에서 호출하는 Python RAG 서비스입니다.

## 실행

대화형 상담은 [프로젝트 실행 순서](../README.md#실행-순서)에 따라 모델을 준비한 뒤 `RAG_GENERATION_MODE=local`로 실행합니다. GPU 없이 llama.cpp로 Qwen3 4B를 구동합니다. 설정을 생략하면 프로젝트의 `models/qwen-cpu.gguf`가 있을 때 local, 없을 때 template 모드를 선택합니다.

대화 이력은 브라우저가 같은 상담의 최근 10개 메시지를 요청에 포함합니다. 서버는 이력을 금융 사실의 출처로 쓰지 않습니다. 선택 은행의 문서에서만 검색하고 모델이 선택한 인용구와 수치를 대조합니다. 문구 일치 검사는 답변 전체의 의미까지 검증하지 못하므로 실제 상담 테스트도 필요합니다.

- `OK`는 정상 답변, `CLARIFY`는 추가 질문, `INSUFFICIENT_EVIDENCE`는 근거 부족을 나타냅니다.
- `LLM_FALLBACK`은 모델 호출 또는 출력 처리 실패 시 문서 추출 방식으로 대체했음을 나타냅니다. Spring 자체의 대체 검색은 `FALLBACK`입니다.
- `/health`의 generation은 선택한 모드입니다. 실제 호출 결과는 서버 로그에서 mode, retrieval, status로 확인합니다. 별도 검증 인스턴스에는 `BNK_SYNC_ENABLED=false`를 설정해 공시 수집이 중복되지 않게 합니다.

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
