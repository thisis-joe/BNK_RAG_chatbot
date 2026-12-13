# 08 질문 해석 실험

2026-12-13 · `feat/question-interpretation-08` · 시작 `380be0d` · 4B 항목 해석 `d3e8e8e` · 회귀 계측 `0dc84d6` · 분류 장애 수정 `ce6c23e`

**출시 보류.** 이번 실험은 질문에서 공시 항목을 선택하는 단계까지 평가했다. [기존 시연](08-disclosure-regression.md)과 사용자 서비스는 그대로 두었다. 120개 새 상담의 독립 평가, 사람 검수, 문장 생성과 Spring·브라우저 통합 검증은 남아 있다.

`33ecae8` 시연판과 `380be0d` 대조군의 제품 코드는 같다. 같은 4B 설정에서 추가 문서 없이 필요한 근거를 모두 인용한 턴이 249/589에서 240/589로 줄었다. 분류 실험 코드는 `feat/question-interpretation-08`에 남겨 두고 시연 브랜치에는 측정 기록만 반영했다.

## 질문에서 공시까지

1. 은행·탭 서명과 상품명 확인은 서버가 맡는다. 직전 답변의 ‘두 번째 항목’은 표시된 행 순서로, ‘두 번째 상품’은 후보 순서로 읽는다. 행을 찾지 못하거나 기존 인용이 현재 공시와 다르면 되묻는다. 같은 이름을 두 번 지정하거나 비슷한 상품이 여러 개일 때 모델에 선택을 맡기지 않는다.
2. 사용자가 취소한 수치와 실적 산정 구간은 가입 조건에서 제외한다. 여러 금액이 대안으로 나열되면 확인하고, 입력한 금액의 역할이 여럿이면 어떤 값을 바꿀지 묻는다. 수치만 정정하면 직전 조회 항목을 이어간다. 우대 조건의 세부 검색어는 같은 상품의 기존 원문에서도 확인된 단어만 최대 8개 이어 쓴다. 실적 횟수를 은행이 인정한 것으로 판단하지 않는다.
3. 공시 제목과 단위로 충분히 해석되지 않는 복합 질문은 실험 브랜치의 로컬 분류기 `rag-service/interpretation.py`가 처리한다. 접속 표현과 문장 부호로 나눈 2~5개 질문 조각마다 공시 항목 또는 ‘기타’ 하나를 고른다. 그 밖의 경우 한 번에 최대 5개 항목을 받는다. 단순 질문은 기존 직접 추출과 원문 검색으로 답하지 못하면 분류한다. 이전 항목은 이전 답을 가리키는 표현이 있을 때만 분류기에 전달한다. 모델 출력에 상품명·금액·기간 값·답변 문장을 넣을 필드가 없다.
4. 실험 브랜치의 상담 경로 `rag-service/consultation.py`는 규칙이 잡은 항목을 유지하고 모델이 제안한 항목을 합친다. 실제 행, 예외와 인용은 선택 은행의 공시에서 다시 찾는다. 모델 제안만으로 고객별 적용을 확정하지 않는다. 근거가 없는 항목은 구분해 안내한다.

## 공개 개발 실험

실험 브랜치 `scripts/measure_interpretation.py`에 있는 합성 대화 10건의 발화 순서를 고정했다. 매 턴 새로 서명한 상태를 다음 요청에 전달한다. 응답 후 해당 턴에 갱신한 항목 집합과 상품 순서, 지정한 수치 필드를 대조했다. 수치 검사가 없는 19턴에서는 사실 필드가 일치한 것으로 집계되는 도구의 `facts` 합계 대신 검사 대상 7턴만 따로 계산했다. 고정 발화는 실제 응답에 맞춰 변하지 않는다. 개발 중 반복해서 본 사례다.

| 측정 | [시작점](results/08/interpretation/380be0d.json) | [4B 항목 해석](results/08/interpretation/d3e8e8e.json) |
|---|---:|---:|
| 항목 집합 일치 | 10/26 | 25/26 |
| 상품과 순서 일치 | 20/26 | 26/26 |
| 지정한 수치 또는 빈칸 일치 | 6/7 | 7/7 |
| 세 조건 모두 일치 | 8/26 | 25/26 |
| 부산 / 경남 | 3/12 · 5/14 | 12/12 · 13/14 |
| 모든 턴의 상태가 맞은 상담 | 0/10 | 9/10 |
| 실제 모델 호출 | 4 | 9 |
| 모델 적재를 포함한 첫 호출 | 8.138초 | 11.401초 |
| 나머지 호출 중앙값 | 0.733초 (3회) | 1.502초 (8회) |
| 원문 인용 턴 / 보류 상태 | 23 / 5 | 26 / 14 |
| PDF 쪽·구절 대조 | 37/37 | 44/44 |

[장애 수정 뒤 실행](results/08/interpretation/ce6c23e.json)에서도 단계별 시간 외에는 모든 출력이 같았다. 첫 호출은 10.213초, 나머지 8회 중앙값은 1.545초였다.

첫 시도에서 한 목록에 질문 전체의 항목을 받자 22/26턴이 일치했다. 첫 항목만 내고 멈추는 경우가 있어 질문 조각별로 출력 칸을 분리했다. 개발 대화 8의 두 번째 턴에서 준비물을 물었을 때 가입제한을 골라 서류를 놓쳤다. 자동이체 실적 횟수 정정 때 우대금리 항목은 유지했지만 구체적인 실적 인정 여부는 보류했다. 상태가 맞아도 답이 유용하고 충분한지는 별도 판정이 필요하다. 시간은 Python의 로컬 추론 구간만 측정했고 첫 호출은 모델 적재를 포함한다.

## 기존 세 묶음 회귀

고정된 합성 상담 360건 중 장애 주입 12턴을 뺀 690턴을 매 설정에서 재생했다. 589턴에 필요한 근거는 1,033개다. 이미 공개된 문항은 회귀에만 썼다. 기대 문서·숫자·구절은 채점기에만 둔다. 제품에는 사용자 발화와 해당 상담의 서명 상태만 전달한다. 항목 해석의 영향을 분리하기 위해 모든 설정에서 문장 생성과 서비스 안내용 분류를 껐다. 직접 추출은 켰다. 기존 점수는 [33ecae8 기록](08-disclosure-regression.md)과 같은지 시작 커밋에서 재확인했다.

**같은 4B로 비교했을 때 필요한 근거는 35개 더 인용했지만 추가 문서 없이 모두 인용한 턴은 9개 줄었다.** 정정은 144/304개에서 166/304개, 비교는 250/451개에서 261/451개로 늘었다. 일반 상품 조건 분야에서는 60/109개에서 56/109개로 줄었다. 부산에서 빠진 필수 수치 묶음은 120개에서 124개로 늘었다. 모델 호출은 61회에서 237회, 보류 상태는 252턴에서 376턴으로 늘었다. 이 비용과 퇴행 때문에 시연 교체를 권하지 않는다.

[은행·분야별 합계](results/08/interpretation/summary.json) · [묶음별 실행 기록](results/08/interpretation/). ‘켬’은 질문 항목 분류만 로컬 4B로 실행한 설정이다. ‘끔’은 분류기를 대체해 규칙과 공시 검색만 실행한 설정이다.

| 측정 | 시작 끔 | 시작 켬 | 첫 구현 끔 | 첫 구현 켬 | 장애 수정 끔 | 장애 수정 켬 |
|---|---:|---:|---:|---:|---:|---:|
| 은행 전체 상위 5개에 포함 / 1,033 | 531 | 550 | 508 | 581 | 537 | 581 |
| 필요 원문 인용 / 1,033 | 543 | 560 | 520 | 595 | 549 | 595 |
| 필요 원문을 모두 인용한 턴 / 589 | 294 | 307 | 282 | 319 | 296 | 319 |
| 모두 인용하고 추가 문서가 없는 턴 / 589 | 238 | 249 | 228 | 240 | 239 | 240 |
| 기대 목록 밖 문서 인용 턴 / 690 | 145 | 168 | 132 | 192 | 140 | 192 |
| 기대 목록 밖 상품 인용 턴 / 690 | 36 | 36 | 36 | 35 | 36 | 35 |
| 빠진 필수 수치 묶음 | 232 | 232 | 246 | 230 | 232 | 230 |
| 근거 부족·부분 보류 턴 | 223 | 252 | 290 | 376 | 319 | 376 |
| 확인 질문 턴 | 123 | 61 | 152 | 68 | 123 | 68 |
| 4B 호출 | 0 | 61 | 0 | 237 | 0 | 237 |
| PDF 대조 구절 | 917 | 976 | 842 | 1073 | 916 | 1073 |

첫 구현에서 분류기를 빈 목록으로 대체하면 규칙도 항목을 찾지 못한 경우에 확인 질문을 바로 반환했다. 인용이 543개에서 520개로 감소했고 특히 비교가 248개에서 232개로 줄었다. 그래서 `ce6c23e`에서 유효한 ‘기타’ 응답은 빈 목록, 모델 호출 불가는 `None`으로 분리했다. 이 버전의 ‘끔’은 호출 불가를 모의했다. 모델을 쓸 수 없을 때는 기존 검색을 계속하며, 관련 구절만 찾았으면 전체 적용 여부를 보류한다. 이 설정에서 비교는 248개로 회복했고 정정은 137개에서 144개로 늘었다. 근거 부족·예외 분야는 50개에서 49개로 줄었다. 분류를 끈 결과는 4B의 성과에 포함하지 않는다.

4B를 켰을 때 `d3e8e8e`와 `ce6c23e`는 추론 시간 외에 세 묶음 전체·은행별·분야별 집계가 같았다. 최종 코드에서 4B는 690턴 중 237턴에 호출됐고 세 프로세스의 최초 모델 적재를 포함한 추론 시간 합계는 549.043초다. 일반 대화의 불필요한 검색은 0건이었다. 최종판의 인용 1,073개가 모두 선택한 은행과 로컬 PDF 해시·쪽·구절 검사에 통과했다. PDF 다운로드 경로는 시험하지 않았다.

| 최종 코드의 4B 사용 결과 | 필요한 원문 인용 | 상위 5개에 포함 | 기대 목록 외 문서를 인용한 턴 |
|---|---:|---:|---:|
| 부산 | 298/505 | 291/505 | 92 |
| 경남 | 297/528 | 290/528 | 100 |
| 두 은행의 정정 분야 | 166/304 | 161/304 | 69 |
| 두 은행의 비교 분야 | 261/451 | 254/451 | 50 |

상위 5개에 없는 근거 28개를 최종 인용했고 상위 5개에 있던 14개는 인용에서 빠졌다. 은행 전체 순위가 없는 138개도 분모에 넣었다. **상위 5개 적중은 56.2%로 계획의 95% 기준에 미달했다.** 원문 대조 성공과 고객의 질문 해결은 별개다. 한 상품의 추가 페이지가 실제 필요한 예외를 담을 수도 있으므로 기대 문서 밖의 모든 인용을 오류로 단정할 수 없다. 다음 통합 검증에서는 특히 규칙과 모델이 서로 다른 항목을 고를 때 불필요한 인용과 필수 예외를 구별해야 한다.

## 자동 검사와 인계 범위

- Python 176개가 통과했다. 로컬 작업 폴더에 E5가 없어 처음에 빠진 1개는 원 저장소의 경로로 따로 실행했다. 평가 도구 15개, 화면 JavaScript 17개도 통과했다.
- 탭·은행·서명 키 변경, 변경된 공시 재참조, 모호한 금액과 기간, 실적과 계획 분리, 분류 실패와 명시적인 보류를 검사했다. 기존 시연 주소와 DB 설정을 변경하지 않았다. 새 MySQL, 서버, 외부 추론과 학습은 사용하지 않았다.
- 시작점으로 돌아갈 때는 `380be0d`의 제품 코드를 사용한다. 기존 시연 프로세스를 재시작하지 않는다. 모델 파일과 DB 스키마에 복구할 변경은 없다.

### 비교 상대를 뒤이어 답하는 경우

`fix/comparison-resume-08`의 `9e9daa3`은 비교할 상품을 묻고 나서 받은 상품명을 복합 질문과 구분한다. 앞 상품에서 답을 보류한 판단을 다른 순번의 상품에 적용하지 않는다. [후속 검사](results/08/regression/9e9daa3/aggregate.json)에서 모델을 끈 공개 312턴은 시연판과 질문·답변·상태·인용이 모두 같았다. 별도 690턴에서 직접 추출을 켜고 끈 두 경우 모두 상위 5개 적중 537/1,033, 필수 근거 인용 549/1,033, 추가 문서 없는 전체 인용 239/589, 기대 목록 밖 문서 인용 140/690이었다. 이 수정에는 4B를 켠 비교값이 없다.

통합 후보의 Python 178개, 평가 도구 15개, 화면 JavaScript 17개, Spring 24개 검사가 통과했다. 이후 `35716ac`에서 단위 검사 중 실제 모델을 불러오지 않도록 시험 코드만 변경하고 해당 검사 7개를 다시 통과했다.

## 재현

아래 명령은 `feat/question-interpretation-08`의 제품 버전 `ce6c23e`가 있는 체크아웃의 루트에서 실행한다. 시연 브랜치에는 실험 전용 계측기와 분류기가 없다. `BASE`는 기존 가상환경·모델·PDF가 있는 로컬 체크아웃이다. 모델은 Qwen3-4B-Instruct-2507 Q4_K_M, llama.cpp CPU, 문맥 6,144, 온도 0, seed 42다. [스냅샷](results/08/snapshot.json)에서 모델 3개 파일과 PDF 321개, 활성 본문 1,526행이 일치했다. 실사용자 이력과 서버를 사용하지 않는다. 시험 DB의 공시만 읽고 응답과 서명 토큰은 Python 안에서 전달한다.

```bash
set -e
BASE=/Users/Joseph/workspaces/BNK_RAG_chatbot
export BASE PATH="$BASE/rag-service/.venv-rag-py312/bin:$PATH"
export DB_HOST=127.0.0.1 DB_PORT=33318 DB_NAME=finance_rag DB_USERNAME=root DB_PASSWORD=''
export PYTHONPATH="$PWD/rag-service:$PWD/scripts:$PWD/scripts/holdout"
export RAG_GENERATION_MODE=local RAG_DIALOG_VERSION=08 BNK_SYNC_ENABLED=false
unset EVAL_TRACE RAG_REALIZE
RUN=$(mktemp -d)
python -m unittest discover -s scripts
python -m unittest discover -s scripts/holdout
node --test src/test/js/app.test.cjs
python - <<'PY'
import freeze_catalog, json, local_models, os, pathlib, unittest
freeze_catalog.ROOT = local_models.MODELS = pathlib.Path(os.environ["BASE"]) / "models"
assert freeze_catalog.snapshot() == json.loads(pathlib.Path("docs/results/08/snapshot.json").read_text())
unittest.main(module="test_embedding_windows", argv=["unittest", "WindowTests"])
PY
export RAG_REALIZE=0 RAG_DIRECT_ROWS=1
python scripts/measure_interpretation.py "$BASE" > "$RUN/dev.json"
for corpus in first replacement safety; do
  export BNK_EVAL_CORPUS="$corpus"
  python scripts/holdout/evidence_replay.py --measure --raw "$BASE/data/raw/bnk" > "$RUN/$corpus-off.json"
  python scripts/holdout/evidence_replay.py --measure --raw "$BASE/data/raw/bnk" \
    --planner "$BASE/models" > "$RUN/$corpus-on.json"
done
```

이전 제품과 비교할 때는 다음처럼 해당 커밋의 Python 제품 코드와 계측기를 별도로 꺼내 실행한다. 먼저 위 환경을 설정한다. `380be0d`에는 개발 도구가 없어 이 브랜치의 도구를 사용한다. `0dc84d6`의 제품은 `d3e8e8e`와 동일하다.

```bash
for rev in 380be0d 0dc84d6; do
  mkdir "$RUN/$rev"
  git archive "$rev" rag-service | tar -xf - -C "$RUN/$rev"
  (
    export PYTHONPATH="$RUN/$rev/rag-service:$PYTHONPATH"
    python scripts/measure_interpretation.py "$BASE" > "$RUN/$rev/dev.json"
    git show 0dc84d6:scripts/holdout/evidence_replay.py > "$RUN/$rev/replay.py"
    for corpus in first replacement safety; do
      export BNK_EVAL_CORPUS="$corpus"
      python "$RUN/$rev/replay.py" --measure --raw "$BASE/data/raw/bnk" > "$RUN/$rev/$corpus-off.json"
      python "$RUN/$rev/replay.py" --measure --raw "$BASE/data/raw/bnk" \
        --planner "$BASE/models" > "$RUN/$rev/$corpus-on.json"
    done
  )
done
```
