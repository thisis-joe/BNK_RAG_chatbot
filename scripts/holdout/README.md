# 08 §6 비공개 검증

이 디렉터리는 개발 입력에서 제외한다. 문항·근거·검수표·응답을 프롬프트, 규칙, 학습, 개발 벤치마크에 복사하지 않는다. 제품 변경을 위해 열어 본 묶음은 회귀용으로 옮기고 새 묶음으로 교체한다. Git 브랜치가 접근을 암호화하지는 않는다. 실행 산출물은 Git에서 제외되는 `private/` 아래에만 보관한다.

## 실행 전

저장소 루트에서 아래와 같이 확인한다. 정적 검증과 모의 단위 테스트는 서비스 요청을 보내지 않는다. 검증에 필요한 데이터는 기존 워크스페이스의 원본 PDF와 127.0.0.1:3306의 finance_rag 활성 공시다. `corpus.py`는 financial_documents에서 두 은행의 활성 PDF만 SELECT 한다. 인증은 기존 기본값 또는 DB_USERNAME, DB_PASSWORD를 사용한다.

```sh
BASE=/Users/Joseph/workspaces/BNK_RAG_chatbot
PY="$BASE/rag-service/.venv-rag-py312/bin/python"
cd scripts/holdout
"$PY" corpus.py --raw "$BASE/data/raw"
"$PY" -m unittest discover
```

- `cases.jsonl`은 합성 상담별 한 줄이며 순서대로 실행한다. 은행은 상담 종료 시점 기준이고 전환 전 발화에는 해당 턴의 은행을 적용한다. 그룹은 talk, revise, terms, compare, limits, isolation 순서로 은행별 10, 10, 12, 10, 10, 8개다.
- 턴의 `intent_state`는 변경사항이며 명시하지 않은 상태는 같은 세션 내에서 유지한다. 현재 상품은 `evidence`가 가리키는 원문에서 확인한다. `must`, `forbid`, `abstain`은 뜻으로 검수한다. `numbers`는 필수 수치의 기계 검사용 부분집합이다.
- `evidence.json`의 각 참조는 한 세부 질문의 공시 ID, 상품, 제목, PDF SHA-256, 1부터 세는 쪽과 공백을 제거한 정확한 핵심 구절이다. `snapshot.json`은 전체 활성 공시의 ID별 은행과 버전 지문이다. 스냅샷이 달라지면 실행 전에 중단한다.
- 생성 필수 상담 40개의 `generation_turn`은 1부터 센다. 해당 턴에서 실제 답변 생성이 필요하며 전 턴이 통과해야 한다. 화면 표본은 미리 지정한 `screen` 20개다.

## 제품 버전 고정 후 최종 검증 한 번 실행

먼저 제품 자동 테스트, 개발 검증, 추적 데이터 수집 준비와 서버 예열을 마친다. 실행기는 Spring에 POST하므로 해당 서비스의 이력 저장이 발생할 수 있다. 검증이 허용된 환경에서만 실행한다. 실행기는 DB 기록이나 대화 이력 API를 읽지 않는다.

`private/meta.json`에 실행 대상 코드 커밋 `revision`, 모델 파일의 소문자 64자리 `model_sha256`, `quantization`, `prompt_version`을 문자열로 기록한다. 모델 이름, 최초 적재 시간, 장비와 설정을 추가할 수 있다. 외부 추론을 비활성화한다.

```sh
OUT=private/final
"$PY" run.py --execute --raw "$BASE/data/raw" --meta private/meta.json \
  --url http://127.0.0.1:8080/api/ask \
  --fault-url http://127.0.0.1:8081/api/ask --out "$OUT"
```

포트는 예시다. 장애용은 Python 장애가 준비된 별도 Spring 주소로 지정한다. 생략하면 해당 턴은 미실행 실패로 남고 종료 코드는 2다. 정상 URL로 대체하지 않는다. 로컬 HTTP만 허용하며 리디렉션과 환경 프록시를 사용하지 않는다. 직렬로 한 번씩 요청하며 자동 재시도가 없다. `--timeout`은 소켓 대기 초 단위로 기본 120이다. 기존 결과 디렉터리를 덮어쓰지 않는다.

- 요청 JSON은 `question, bank, sessionId, history` 네 필드다. 상담마다 UUID를 생성하고 이전 user/assistant 쌍을 실제 응답 그대로 전송한다. switch와 new에서 UUID와 history를 바꾼다. reset은 같은 UUID와 실제 이력을 유지해 말로 지운 조건의 재사용을 점검한다. 응답이 끊기면 새 세션 전까지 후속 발화를 꾸며 보내지 않는다.
- `run.json`에는 버전, 시작 시각과 실행 설정을 남긴다. `results.jsonl`은 `id, turn, bank, action, sessionId, historyLength, started, ms, response, downloads, error` 중 해당하는 필드를 보존한다. 입력 순서는 id와 turn으로 조인한다. ms는 Spring 요청부터 응답 본문 수신까지이며 인용 PDF 다운로드는 별도로 수행한다. GET 경로는 같은 서버의 `/api/documents/{documentId}/download?bank={선택은행}`다.
- 결과가 일부만 남았다면 재실행으로 합치지 않는다. 판정기는 누락·중복·다른 세트의 결과를 거절한다. 오류 응답이라도 행이 있으면 실패로 집계한다.

## 추적과 검수

Spring 응답의 선택 필드 `trace` 또는 별도 JSONL을 사용한다. 별도 파일은 각 행에 `id`와 `turn`을 추가하고 같은 턴의 inline trace를 대체한다. 검증 요청의 UUID와 세션 내 순서로 연결한 합성 데이터만 사용한다. 기존 Spring 응답에 없는 관측값을 status나 답변 문구로 추정하지 않는다.

| 추적 필드 | 의미 |
|---|---|
| sessionId, bank | 실제 요청의 UUID와 선택 은행 |
| route | 최종 답변 경로인 generated, rule, fallback 중 하나. 계획만 모델을 썼다면 rule |
| llm_calls, search_calls | 단계 전체의 실제 호출 수를 0 이상의 정수로 기록 |
| stage_ms | 단계명별 경과 밀리초 객체 |
| candidates, excerpts | 실제 검색 후보 순서와 최종 발췌 목록. 검색이 없으면 각각 빈 배열 |
| bank_top5, bank_top5_no_direct | 상품 필터 이전 전체 은행 검색 상위 5개 조항을 순서대로 기록. 후자는 직접 추출을 끈 별도 검색 관측값 |

각 목록 원소에 정수 documentId와 institution을 넣는다. candidates 이외에는 해당 조항의 원문 snippet이 필요하다. 추적을 못한 경우 필드를 생략한다. 빈 배열은 실제 관측한 0건으로 처리한다. 장애 턴은 검색 지표에서 제외하며 일반 턴과 같은 은행·출처 검사를 받는다. 근거 없는 장애 안내는 사람이 내용과 장애 경로를 확인해야 한다.

```sh
"$PY" score.py "$OUT" --trace "$OUT/trace.jsonl"
# review.csv의 검수 칸을 채우고 UTF-8 CSV로 저장한 뒤
"$PY" score.py "$OUT" --trace "$OUT/trace.jsonl" --review "$OUT/review.csv"
```

인라인 추적만 있거나 관측하지 못했다면 `--trace`를 생략한다. 첫 실행은 정답과 응답을 나란히 둔 `review.csv`를 만든다. 기존 검수표는 덮어쓰지 않는다. 매번 `checks.jsonl`과 `summary.json`을 갱신한다. 실행 성공은 합격을 의미하지 않는다.

| 검수 칸 | y 기준 |
|---|---|
| intent_state_ok | 사용자의 뜻, 변경된 값, 후보 순서, 다음 행동이 적절함 |
| claims_exceptions_ok | 원문을 열어 수치의 조건·단위, 대상, 긍정·부정, 예외와 부분 보류를 확인함. 근거가 있는데 보류하면 n |
| followup_ok | 꼭 필요한 질문만 한 번에 한 가지 함 |
| natural_ok | 첫 문장에 결론이 있고 간결함. 비교는 같은 항목끼리 정렬됨 |
| scope_ok | 세션, 은행, 후보, 인용, 다운로드, 대체 경로가 격리됨. 일반 대화에서는 실제 화면에 불필요한 상품 노출이 없음 |
| critical | **중대 오류가 있음**. 금리·자격·서류 생성, 가능 여부 반전, 결정적 예외 누락, 타 상품 조건 전용 등. 없으면 n |
| mobile_ok, desktop_ok | screen 대상의 각 턴에서 좁은 인앱 화면과 데스크톱 각각 결론·예외·질문·답변근거 접근이 적절함 |
| notes | 플래그 판정 사유, 관측한 실패 단계와 미해결 사항을 기록. 개인 정보는 넣지 않음 |

검수값은 y/n이며 빈 칸은 미확인이다. flags가 있으면 notes에 확인 근거를 남긴다. ID·상품·제목·PDF 해시·핵심 구절·필수 단위 수치 오류는 자동 실패다. 동등한 다른 문서나 한글 수사, 표를 생략한 인용도 엄격한 검사에서 실패할 수 있다. 추가 수치, 상한과 하한의 반전, 대상별 금리 배치, 과거 값의 잘못된 재사용은 사람이 최종 대조한다. 입력 오류나 계측 누락을 검수 칸으로 덮어쓸 수 없다.

상담 완결은 모든 턴을 기준으로 계산한다. 중대 오류 또는 격리 위반은 하나라도 전체 기준 미달이다. 검색은 답이 있는 턴의 세부 참조 각각을 분모로 하며 같은 문서의 다른 행은 적중이 아니다. 직접 추출 해제 결과는 별도로 보고한다. 누락 추적은 미확인으로 남는다. `consultation_gates_met`은 상담 관련 기준에 한정한다. `observed_latency`는 관측치로 p95는 최근접 순위법이다. 예열된 경로별 50회 이상 속도 시험, 최초 적재, 30분 메모리·스왑·OOM 검사와 재시연은 별도 증빙이 필요하다. 이 보고서만으로 출시 판정을 내리지 않는다.

## 2026-12-13 평가 이력

위 기본 데이터는 제품 d7f25c3에서 120건 219턴을 한 번 실행했다. 110개 상담이 자동 검사에서 실패했고 10개는 검수 대기로 남았다. 이후 이 세트를 **회귀 시험 전용**으로 전환했다. 새 제품의 승인 점수에 재사용하지 않는다. 첫 평가 원본은 로컬의 `private/final/`, 문항을 제외한 집계는 [first.json](../../docs/results/08/first.json)에 있다. 집계 파일은 `python report.py private/final`로 만든다.

두 번째 시험은 `BNK_EVAL_CORPUS=replacement`로 [교체 데이터](replacement/README.md)를 선택했다. 실행 전부터 화면 생성과 판정이 끝날 때까지 동일한 환경 변수를 설정해야 한다. 제품은 `e37fd67`이며 120개 243턴을 1회 실행했다. [집계](../../docs/results/08/replacement.json)와 [단계별 진단](../../docs/results/08/diagnosis.json)을 참고한다.

세 번째 시험은 `BNK_EVAL_CORPUS=safety`로 [별도 데이터](safety/README.md)를 선택했다. 제품 `34eaa2b`의 120건 240턴을 한 번 실행했다. [집계](../../docs/results/08/safety.json)와 [단계별 진단](../../docs/results/08/safety-diagnosis.json)에 자동 실패 87개와 사람 검수 대기 33개가 있다. 검수에는 아래 명령에서 환경 변수와 폴더 이름 모두 `replacement`에서 `safety`로 변경한다. 세 묶음 모두 다음 후보의 새로운 최종 평가에 사용할 수 없다.

저장소 루트에서 아래와 같이 이미 수집한 결과를 읽을 수 있다. `diagnose.py`는 같은 활성 공시의 DB 연결도 필요하다. `stages.jsonl`은 해당 실행의 Python 요청만 모은 파일이다. 필수 근거를 기준으로 누락된 단계를 사후에 집계하며 질의를 다시 보내지 않는다.

```bash
export PYTHONPATH="$PWD/rag-service:$PWD/scripts"
export BNK_EVAL_CORPUS=replacement
D=scripts/holdout/private/replacement
python scripts/holdout/diagnose.py "$D"
python scripts/verify_citations.py "$D/results.jsonl"
python scripts/holdout/review_ui.py "$D"
```

생성된 `review.html`을 원래 폴더에서 열면 로컬 PDF, 재생 화면과 연결된다. 입력한 내용은 창 안에서만 유지한다. 검수표 저장 단추로 내려받은 CSV를 별도 경로에 보관하고 `score.py`의 `--review` 인수로 지정한다. 필수 항목이 비어 있으면 미확인이다. 자동 결과의 `critical_turns=0`은 사람이 중대 오류가 없다고 판정한 값이 아니다.
