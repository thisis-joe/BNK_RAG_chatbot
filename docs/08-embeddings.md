# 08 임베딩 교체 실험

2026-12-13 · [계획 §5](08-local-model-plan.md) · [실험 D](08-retrieval.md)의 상품명 포함, 은행 전체 검색, 상품 우선 48개 조건

**기존 E5를 유지한다.** 상위 5개에 정답 조항이 든 건수는 E5와 한국어 KoSimCSE가 각각 72/80, 다국어 MiniLM이 64/80이었다. E5 대비 5%p 개선과 검색 목표 95%를 충족하려면 76/80이 필요하다. 두 후보 모두 품질 기준에 미달했다. 서비스 설정은 변경하지 않았다.

## 어떤 질문이 달라졌나

| 모델 | 전체 | E5 대비 | 부산 /40 | 경남 /40 | 전문용어 /40 | 구어체 /40 | 두 표현의 포함률 차이 |
|---|---:|---:|---:|---:|---:|---:|---:|
| E5 | 72/80 (90%) | 기준 | 37 | 35 | 40 | 32 | 20%p |
| KoSimCSE | 72/80 (90%) | 0%p | 35 | 37 | 39 | 33 | 15%p |
| MiniLM | 64/80 (80%) | −10%p | 29 | 35 | 40 | 24 | 40%p |

KoSimCSE는 E5가 놓친 경남 정기예금 이자지급·재예치와 경남 정기적금 중도해지 구어체 3건을 찾았다. 대신 부산 정기예금 중도해지와 부산 정기적금 재예치 구어체 2건을 잃었다. 경남 정기적금의 “12개월 기본금리는?”도 1위에서 6위로 내려갔다. 표현 간 격차가 줄어든 데는 전문용어의 퇴행도 영향을 줬다. MiniLM은 경남 정기예금 이자지급 구어체 1건을 회복하고 기존 정답 9건을 잃었다.

**세 모델 모두 80건 전부에서 정답이 후보 48개에 남았다.** 공통 실패 5건은 아래 구어체다. 이 조건에서는 상품 우선 선별 후 구어체가 가리키는 항목을 어떻게 상위로 올릴지가 남은 과제다. 아래 숫자는 정답 조항의 순위다.

| 은행·상품 | 질문에서 상품명을 뺀 부분 | 항목 | E5 | KoSimCSE | MiniLM |
|---|---|---|---:|---:|---:|
| 부산 정기예금 | 딱 일 년 넣으면 기본으로 몇 퍼센트 줘요? | 기본금리 | 7 | 8 | 8 |
| 부산 정기예금 | 끝나면 알아서 다시 들어가요? | 재예치 | 6 | 6 | 10 |
| 부산 정기적금 | 끝나기 전에 깨면 이자가 어떻게 줄어요? | 중도해지 | 12 | 12 | 8 |
| 경남 정기예금 | 끝나기 전에 깨면 이자가 어떻게 줄어요? | 중도해지 | 10 | 6 | 8 |
| 경남 정기적금 | 끝나면 알아서 다시 들어가요? | 재예치 | 9 | 6 | 8 |

## 처리 시간과 메모리

| 모델 | 적재 초 | 양행 조항 벡터 계산 초 | 질문 인코딩 중앙값 / p95 (ms) | 인코딩 포함 검색 중앙값 / p95 (ms) | 최대 RSS (MiB) |
|---|---:|---:|---:|---:|---:|
| E5 | 0.600 | 33.26 | 4.82 / 8.27 | 6.82 / 12.26 | 768 |
| KoSimCSE | 0.169 | 69.13 | 5.34 / 7.17 | 6.58 / 8.54 | 687 |
| MiniLM | 0.382 | 32.42 | 3.72 / 6.37 | 5.59 / 10.04 | 833 |

모델별 별도 프로세스 하나씩 차례로 실행했다. ONNX 추론은 CPU 1스레드로 제한했다. 적재는 해시 확인 후 토크나이저와 추론 세션을 여는 시간이다. 조항 벡터는 캐시 없이 계산했다. 준비된 색인에서 질문별로 1회씩 총 80회 측정했다. 검색에는 질문 인코딩, 상품 감지, TF-IDF, 내적과 혼합 정렬이 들어간다. 정답 대조와 DB 조회는 제외했다. 최대 RSS는 macOS `/usr/bin/time -l`로 측정한 Python 프로세스 전체 수치다.

다른 작업의 부하는 통제하지 않았다. 단일 실행의 시간 차이를 모델의 안정적인 우열로 해석하기 어렵다. Spring부터 최종 응답까지의 지연, 30분 연속 운영, 상담 완결률은 이 개발 실험의 측정 범위 밖이다.

## 비교 조건

- 정기예금과 정기적금 각각 10항목에 전문용어와 구어체 질문을 하나씩 붙였다. 양행 합계 40쌍, 80건이다. 같은 질문이 두 은행에 쓰여 서로 독립인 80개 표현으로 볼 수 없다. 생성 모델과 기존 직접 추출은 호출하지 않았다.
- 실험 D의 공시 스냅샷과 원본 PDF 4개를 고정했다. 공개 공시 SELECT 후 매 실행에서 부산 911청크와 경남 615청크의 해시를 확인하고 정답 40곳의 원문, 재구성 청크, DB 본문을 대조했다. 불일치나 필수 구절 누락이 있으면 실행을 중단한다.
- 부산 843개, 경남 519개 조항 전체에서 은행별로 문자 TF-IDF를 계산했다. 질문에서 감지한 상품을 먼저 넣고 TF-IDF 순으로 48개를 확보했다. 그 안에서 각각 최소·최대 정규화한 TF-IDF 45%와 임베딩 내적 55%를 합쳐 다시 명시 상품을 우선했다. 정답 상품이나 항목을 주지 않았다. 정답 청크 ID와 항목이 맞고 필수 구절이 모두 있는 조항이 5위 이내면 성공이다.
- [문항별 순위와 시간](08-embeddings-ranks.tsv)의 모델명 열은 정답 순위다. `id`로 [기존 기록](08-retrieval-ranks.tsv)의 `scope=bank` 행과 대조할 수 있다. E5의 질문, 원문 해시, 정답 ID, 항목과 `protected_48` 순위가 80건 모두 일치했다.

## 모델과 재현

[측정 코드](../scripts/bench_embeddings.py) `e2c03fe`는 로컬의 ONNX와 토크나이저 SHA-256을 모두 확인한 뒤 CPU에서 실행한다. 세 모델 모두 조항을 256토큰씩 32토큰 겹쳐 나누고, 각 창이 새로 포함한 본문 토큰 수로 가중 평균한 뒤 L2 정규화했다. 추가 두 모델의 토크나이저 파일에 저장된 기본 절단 길이는 128이다. 이번 비교에서는 기존 E5의 창 크기를 적용했다. 단일 창에서 끝나지 않는 조항도 전체를 사용했다.

| 모델 | 사용한 파일과 출처 | 벡터 구성 |
|---|---|---|
| E5 | 기존 로컬 `intfloat/multilingual-e5-small` 양자화 사본 | 384차원, 패딩 제외 평균, 질문에 `query: `와 조항에 `passage: ` 적용 |
| 한국어 KoSimCSE | [BM-K 원본](https://huggingface.co/BM-K/KoSimCSE-roberta-multitask)의 [ruddls030 ONNX int8 변환본](https://huggingface.co/ruddls030/kosimcse-roberta-multitask-int8/tree/0899504065ee7b7f64c8a4be0ca8e3e02d76ccae), [CC BY-SA 4.0 표기](https://huggingface.co/ruddls030/kosimcse-roberta-multitask-int8) | 768차원, 첫 토큰 CLS, 접두어 없음 |
| 다국어 MiniLM | [Sentence Transformers의 paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2), [ARM64 qint8](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42/onnx), Apache-2.0 표기 | 384차원, 패딩 제외 평균, 접두어 없음 |

추가 모델이 없을 때만 프로젝트 루트의 Git 제외 폴더에 아래 공개 파일을 받는다. 모델 코드를 내려받거나 외부 추론을 호출하지 않는다.

```sh
set -e
fetch_model() {
  local name=$1 url="https://huggingface.co/$2/resolve/$3"
  mkdir -p "models/$name/onnx"
  for file in tokenizer.json "onnx/$4"; do
    curl --proto '=https' -fsSL --retry 2 "$url/$file" -o "models/$name/$file"
    shasum -a 256 "models/$name/$file"
  done
}
fetch_model kosimcse ruddls030/kosimcse-roberta-multitask-int8 0899504065ee7b7f64c8a4be0ca8e3e02d76ccae model_quantized.onnx
fetch_model minilm sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 e8f8c211226b894fcb81acc59f3b34ba3efd5f42 model_qint8_arm64.onnx
```

Apple M4, Python 3.12.13, onnxruntime 1.32.0, tokenizers 0.23.3, NumPy 2.0.2, scikit-learn 1.6.1, pandas 2.2.3, PyMuPDF 1.25.1에서 실행했다. 별도 작업 트리에서는 `MAIN`을 기존 가상환경, E5, PDF가 있는 프로젝트 루트로 지정한다. 아래 명령은 모델별 원문 위치, 해시, 상위 5개, 정답 순위, 시간과 집계를 로컬 JSON으로 남긴다.

```sh
set -e
MAIN="${MAIN:-$PWD}"
PY=$MAIN/rag-service/.venv-rag-py312/bin/python
export PYTHONPATH=$PWD/rag-service OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 RAG_RETRIEVAL_MODE=hybrid
"$PY" -m unittest discover -s scripts -p 'test_clauses.py'
"$PY" -m unittest discover -s scripts -p 'test_embeddings.py'
mkdir -p .cache/embeddings08
for model in e5 kosimcse minilm; do
    dir="models/$model"
    if [ "$model" = e5 ]; then dir="$MAIN/models/e5"; fi
    /usr/bin/time -l nice -n 10 "$PY" scripts/bench_embeddings.py --model "$model" --model-dir "$dir" --pdf-dir "$MAIN/data/raw/bnk" --output ".cache/embeddings08/$model.json"
done
```
