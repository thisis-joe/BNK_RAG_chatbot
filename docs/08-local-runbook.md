# 로컬 상담 08 재현과 인수인계

검증은 단일 사용자, Mac mini M4 16GB, Python 3.12, llama.cpp CPU, 문맥 6,144, 추론 4스레드, 배치 6스레드, temperature 0, seed 42로 진행했다. 평가 서버는 합성 입력, 모델 원출력과 발췌문을 기록하므로 루프백에만 띄운다. 일반 실행은 [프로젝트 실행 순서](../README.md#실행-순서)를 따른다.

## 검증 준비

1. [스냅샷](results/08/snapshot.json)의 모델과 같은 버전의 PDF를 준비한다. 모델은 `python scripts/download_dialog_models.py`로 확인한다. PDF와 DB 본문은 같은 동기화 시점의 사본이어야 한다. 새로 동기화하면 문서와 ID가 바뀔 수 있다.
2. 격리한 MySQL에 `finance_rag` 스키마와 활성 공시만 복사한다. 사용자 이력·피드백·계정은 복사하지 않는다. 이 작업에서 사용한 MySQL 8.4는 127.0.0.1의 33318 포트였다. 로컬 폐기용 DB가 필요하면 먼저 `/Users/Joseph/.local/share/temp-mysql/README.md`를 읽고 `/Users/Joseph/.local/bin/temp-mysql run`과 `cleanup`으로 수명을 관리한다. 기존 3306 서버와 데이터 폴더는 건드리지 않는다.
3. 저장소 루트에서 각 터미널에 다음 환경을 설정한다. 예시는 네트워크가 격리된 시험 계정 기준이다. 실제 비밀번호는 결과물에 넣지 않는다. `DB_URL`은 Spring, `DB_HOST`와 `DB_PORT`는 Python용이다.

```bash
source rag-service/.venv-rag-py312/bin/activate
export PYTHONPATH="$PWD/rag-service:$PWD/scripts"
export DB_HOST=127.0.0.1 DB_PORT=33318 DB_NAME=finance_rag
export DB_URL='jdbc:mysql://127.0.0.1:33318/finance_rag?serverTimezone=Asia/Seoul&characterEncoding=UTF-8'
export DB_USERNAME=root DB_PASSWORD=''
export BNK_SYNC_ENABLED=false SERVER_ADDRESS=127.0.0.1
export RAG_GENERATION_MODE=local RAG_DIALOG_VERSION=08 RAG_RETRIEVAL_MODE=hybrid
export RAG_SERVICE_BASE_URL=http://127.0.0.1:18292 SERVER_PORT=18293 EVAL_PORT=18292
export RUN="$PWD/scripts/holdout/private/reproduction"
export EVAL_TRACE="$RUN/stages.jsonl"
```

실행별로 새 경로를 지정한다. 같은 파일에 서로 다른 실행을 합치지 않는다.

```bash
set -e
umask 077
mkdir -p scripts/holdout/private
mkdir "$RUN"
python -m unittest discover -s scripts
(cd scripts/holdout && python -m unittest discover)
node --test src/test/js/app.test.cjs
./gradlew test bootJar
python scripts/freeze_catalog.py > "$RUN/snapshot.json"
cmp docs/results/08/snapshot.json "$RUN/snapshot.json"
```

## 로컬 시연

위 환경을 설정한 두 터미널에서 Python과 Spring을 각각 실행한다. Python 실행 전에 해당 터미널에서 EVAL_TRACE 환경 변수를 해제한다. 평가 파일에 대화가 남지 않도록 시연용 Python은 추적기를 사용하지 않는다. 브라우저로 http://127.0.0.1:18295/ 를 연다. 같은 포트를 이미 쓰고 있으면 중복 실행하지 않는다. [시연 순서](08-visitor-dialog.md)와 [대화 보존 범위](../rag-service/README.md)를 확인한다.

```bash
unset EVAL_TRACE
RAG_CLASSIFY_TIMEOUT_MS=1200 RAG_REALIZE=0 python -m uvicorn app:app --host 127.0.0.1 --port 18296 --no-access-log
SERVER_PORT=18295 RAG_SERVICE_BASE_URL=http://127.0.0.1:18296 java -Xmx256m -jar build/libs/finance-rag-0.0.1-SNAPSHOT.jar
```

저장소 루트의 별도 터미널에서 위 DB 환경으로 `python scripts/check_tab_session.py --port 18295`를 실행하면 양 은행에서 17번째 요청의 예산 유지, 초기화와 타행·다른 탭 재사용 거절을 확인한다. 이 검사는 지정한 시험 DB에서 합성 질문만 대상으로 이력 건수 변화를 비교한다. 같은 문장을 다른 탭이나 부하 시험기에서 구버전 API로 동시에 보내면 집계가 섞일 수 있다.

[최신 시연판](08-session-recovery.md) `e556d62`에서는 문장 생성을 중지하고 질문 해석과 공시 발췌를 이용한다. 아래 3차 평가와 속도 측정은 제품 `34eaa2b`의 문장 생성을 켠 상태다. 시연 서버나 사용 중인 탭에서 평가를 실행하지 않는다.

## 실행과 계측

별도 터미널에서 아래 세 프로세스를 실행한다. 장애용 Spring은 RAG가 없는 루프백 포트를 사용한다. 모델을 바꿀 때는 현재 평가 Python을 먼저 종료한다. 8B는 [공식 GGUF](https://huggingface.co/Qwen/Qwen3-8B-GGUF/tree/7c41481f57cb95916b40956ab2f0b139b296d974)의 `Qwen3-8B-Q4_K_M.gguf`를 `models/08-qwen8b.gguf`로 준비하고 평가 Python에만 `EVAL_GGUF=1`을 준다. 평가 서버가 로드 전에 SHA-256을 대조한다.

```bash
java -Xmx384m -jar build/libs/finance-rag-0.0.1-SNAPSHOT.jar
SERVER_PORT=18294 RAG_SERVICE_BASE_URL=http://127.0.0.1:18289 java -Xmx384m -jar build/libs/finance-rag-0.0.1-SNAPSHOT.jar
EVAL_PROBES="$RUN/probes.jsonl" python scripts/eval_server.py
```

`EVAL_PROBES`를 지정하면 서버 시작 전에 A~C를 실행한다. 최초 상담 적재 시간을 측정할 때는 이를 생략한다. `RAG_DIRECT_ROWS=0`으로 새 평가 Python을 띄우면 직접 추출을 끈 상담을 측정한다. 개발 상담과 속도 검사는 같은 서버에서 동시에 실행하지 않는다.

```bash
curl -fsS http://127.0.0.1:18292/health
python scripts/dev_dialog.py --url http://127.0.0.1:18293/api/ask > "$RUN/dev.jsonl"
python scripts/measure_latency.py --url http://127.0.0.1:18293/api/ask --trace "$EVAL_TRACE" > "$RUN/speed.jsonl"
python scripts/soak_dialog.py "$PY_PID" "$SPRING_PID" "$MYSQL_PID" --url http://127.0.0.1:18293/api/ask > "$RUN/soak.jsonl"
```

마지막 줄의 세 PID는 실제 시험 프로세스에서 확인한다. 평가 트래픽과 함께 관측하려면 `--monitor-only`로 시계를 먼저 시작하고 다른 터미널에서 위 상담과 속도 시험을 진행한다. 남은 구간에는 기본 부하를 건다. OS 전체 스왑과 세 프로세스 RSS를 5초마다 기록한다. RSS 합계는 공유 페이지를 중복 계산할 수 있다. [검색 D](08-retrieval.md)와 [임베딩 비교](08-embeddings.md)는 각각의 고정 질문과 재현 명령을 따른다.

## 비공개 평가와 판정

[평가 도구](../scripts/holdout/README.md)의 입력 규격과 CSV 검수 지침을 따른다. 사용 이력이 있는 세트를 새 버전의 최종 성적으로 재사용하지 않는다. 회귀 재현과 최종 검증은 구분한다. 최초 세트는 `BNK_EVAL_CORPUS=first`, 두 번째는 `BNK_EVAL_CORPUS=replacement`, 안전성 수정 후 세 번째는 `BNK_EVAL_CORPUS=safety`로 설정한다. 같은 값을 실행·추적·판정·화면 생성에 계속 사용한다. `$RUN/meta.json`에 제품 커밋과 모델 해시, 양자화, 프롬프트 버전을 고정한다. 결과 경로가 이미 있으면 중단된다.

```bash
export BNK_EVAL_CORPUS=safety
python scripts/holdout/corpus.py --raw data/raw
START=$((1 + $(wc -l < "$EVAL_TRACE")))
python scripts/holdout/run.py --execute --raw data/raw --meta "$RUN/meta.json" \
  --url http://127.0.0.1:18293/api/ask --fault-url http://127.0.0.1:18294/api/ask --out "$RUN/result"
tail -n +"$START" "$EVAL_TRACE" > "$RUN/result/stages.jsonl"
python scripts/holdout/traces.py "$RUN/result" "$RUN/result/stages.jsonl"
python scripts/holdout/score.py "$RUN/result" --trace "$RUN/result/trace.jsonl"
python scripts/replay_ui.py --revision "$(git rev-parse HEAD)" --holdout "$RUN/result"
python scripts/holdout/review_ui.py "$RUN/result"
python scripts/holdout/report.py "$RUN/result"
python scripts/holdout/diagnose.py "$RUN/result"
python scripts/verify_citations.py "$RUN/result/results.jsonl"
```

`review.csv`는 사람의 검수용이다. 완성한 후 같은 `score.py` 명령에 `--review "$RUN/result/review.csv"`를 덧붙인다. API를 다시 호출할 필요가 없다. 자동 실패와 격리 위반은 검수 칸으로 없앨 수 없다. PDF 자체와 인용 범위, 가능·불가와 예외, 재질문, 후보 순서 및 본문 가독성을 대조한다. `screens.html`은 현행 HTML과 렌더러에 응답을 넣은 오프라인 재생본이다. 실제 PDF 응답과 대화 전환은 실서버에서 확인한다.

## 기존 결과만 대조할 때

아래 명령은 새 상담을 보내지 않는다. 앞의 두 명령은 같은 제품과 활성 공시가 있어야 비교할 수 있다. 회귀 시험은 모델 분류와 문장 생성을 모두 끄고 고객 입력만 순서대로 연결한다. 장애용 Spring 네 턴은 제외한다. `measurements.py`는 기본 실행에서 1·2차를, `--safety`에서 3차를 읽는다.

```bash
BNK_EVAL_CORPUS=replacement python scripts/holdout/regression.py
BNK_EVAL_CORPUS=safety python scripts/holdout/diagnose.py scripts/holdout/private/safety
python scripts/measurements.py
python scripts/measurements.py --safety
python scripts/holdout/report.py scripts/holdout/private/safety
```

### 검색 범위 재집계

3차 원본의 일부 상품 한정 검색이 은행 전체 검색으로 기록됐다. 기존에 수집한 응답을 새 폴더에 복사해 새 계측 기준으로 분리한다. 원본을 덮어쓰거나 Spring에 다시 요청하지 않는다. 활성 공시와 `34eaa2b`의 조항 색인을 사용한다. 이 재집계는 제품 변경 전인 `1a8c08b`의 동일한 색인에서 실행했다. `product_top5`만 관측된 턴의 은행 전체 순위는 미확인이다.

```bash
umask 077
export BNK_EVAL_CORPUS=safety
src=scripts/holdout/private/safety
D=$(mktemp -d scripts/holdout/private/scope-XXXXXXXX)
cp "$src"/{results.jsonl,stages.jsonl,run.json} "$D"
python scripts/holdout/traces.py "$D" "$D/stages.jsonl"
python scripts/holdout/score.py "$D" --trace "$D/trace.jsonl"
python scripts/holdout/report.py "$D"
python scripts/holdout/diagnose.py "$D"
```

실제 검수는 원래 위치의 `scripts/holdout/private/safety/review.html`을 브라우저로 연다. PDF가 상대 경로로 연결되어 있다. 검수표를 별도 CSV로 내려받은 뒤 `BNK_EVAL_CORPUS=safety`를 유지하고 해당 폴더와 `trace.jsonl`을 사용해 다시 채점한다. 로컬 검수 파일과 평가 로그는 Git에 포함하지 않는다.

## 유지 중인 로컬 시연 환경

2026-12-13 검증 종료 후 사용자 요청으로 구버전 기록과 시험 DB를 정리했다. 현재 18295와 18296이 최신 시연이다. 이미 열린 탭의 서명을 보존하기 위해 이전 시연 18287·18288과 18285·18286을 유지했다. 상담은 시연 간에 전달하지 않는다. 여러 포트에서 동시에 모델을 사용하면 응답이 늦어질 수 있다. 시연 전용 DB는 루프백 33318의 `/private/tmp/bnk08-01a26edd/scratchpad/mysql-preview`다. 이전 시험 DB와 구분된다. 공시만 옮긴 뒤 이 인스턴스의 `super_read_only`를 켰다. 시연 화면에서 이력을 쓰지 않으며, 이 DB에서는 구버전의 이력 저장과 동기화도 불가능하다. 자동 재시작은 설정하지 않았다. 사용자 상담 중에는 Python을 다시 시작하면 기존 탭 서명 검증이 풀리므로 주의한다.

나중에 시연을 중단하고 폐기할 때는 18295·18296, 18287·18288 및 18285·18286의 실제 리스너와 명령을 확인해 해당 시연 프로세스만 먼저 종료한다. `/Users/Joseph/.local/share/temp-mysql/README.md`를 읽고, 이 시연 경로와 데이터 폴더가 일치하는지 확인한 뒤에만 `/Users/Joseph/.local/bin/temp-mysql cleanup /private/tmp/bnk08-01a26edd/scratchpad/mysql-preview --timeout 30`을 사용한다. 종료·파일 확인에 실패하면 직접 삭제하지 않는다.

## 복구와 정리

- 문장 생성만 끌 때는 `RAG_REALIZE=0`으로 Python을 다시 시작한다. 질문 분류는 계속 모델을 사용할 수 있다.
- 이전 상담 로직은 `RAG_DIALOG_VERSION=07 RAG_GENERATION_MODE=local`로 Python을 다시 시작한다. Spring과 UI의 출처 검사까지 이전 버전으로 재현하려면 기존 작업을 보존한 뒤 `baseline/local-dialog-08`의 `7e92653`에서 빌드하고 해당 버전의 Python과 함께 실행한다. 기존 모델·공시 파일과 DB 스키마를 유지한다. 브라우저는 새로고침하고 은행을 다시 선택한다.
- 시험 부하, Python, 정상·장애용 Spring과 로컬 재생 서버를 종료한다. 그 뒤에만 임시 도구로 해당 시험 루트의 MySQL을 정리한다. 종료와 파일 사용 해제를 검증하지 못하면 데이터를 보존한다.
