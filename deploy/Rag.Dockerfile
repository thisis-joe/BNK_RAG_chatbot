FROM python:3.12-slim-bookworm AS wheels
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake ninja-build
COPY rag-service/requirements-local.txt /tmp/
# Build llama.cpp on the deployment CPU, keeping the compiler out of the server.
RUN CMAKE_BUILD_PARALLEL_LEVEL=4 CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_CPU_ARM_ARCH=armv8.2-a+fp16+dotprod -DLLAMA_CURL=OFF" \
    pip wheel --no-cache-dir --no-deps -w /wheels \
    "$(grep '^llama-cpp-python==' /tmp/requirements-local.txt)"

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 tzdata \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY rag-service/requirements*.txt /tmp/
COPY --from=wheels /wheels /wheels
# The local path loads E5 through ONNX and does not use PyTorch or LangGraph.
RUN grep -Ev '^(sentence-transformers|langgraph)' /tmp/requirements.txt > /tmp/runtime.txt \
    && pip install --no-cache-dir --find-links=/wheels -r /tmp/runtime.txt \
       -r /tmp/requirements-local.txt cryptography
COPY scripts/sync_deposits.py scripts/deposit_sources.py scripts/import_busanbank_installment_pdfs.py scripts/
COPY rag-service/*.py rag-service/*.json rag-service/
WORKDIR /app/rag-service
ENV PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--limit-concurrency", "12"]
