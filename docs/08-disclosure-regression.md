# 08 상품 탐색과 상담 기억 회귀 검사

2026-12-13 · 제품 `33ecae8` · 계측 `6cf0f3f` · 당시 시연 주소는 [새 버전](08-saving-dialog.md)에서 재사용 · [전체 판정](08-local-model-results.md)

**출시 보류.** 이 버전은 로컬 4B로 일부 질문을 분류하고 공시에서 답을 발췌한다. 문장 생성을 껐다. 과거에 사용한 합성 상담을 고쳐 가며 반복 시험했으므로 아래 수치는 전체 출시 시험의 성공률을 나타내지 않는다.

## 무엇이 바뀌었나

- 상품명이 달라도 표지에 누락된 예금 종류가 확인되거나 약칭이 하나에만 대응하면 그 설명서를 쓴다. 두 설명서의 이름이 겹치면 다시 묻는다. 이체 출처와 우대 조건에 등장한 두 번째 통장을 무조건 비교하지 않는다.
- 상품명을 모르면 선택한 은행의 상품특징에서 드문 표현을 찾는다. 한 상품이 구별되면 다음 질문도 그 상품으로 이어간다. 예시로 부산에서 “반려동물 키우면 우대되는 적금 찾아줘” 뒤 “그거 자동이체 우대는?”을 입력해 볼 수 있다.
- 짧은 원문을 못 찾으면 상품 설명과 특약을 따로 색인하고, 드문 단어가 함께 등장하는 조항을 은행 안에서 찾는다. 문서 버전·상품·쪽·원문 범위가 확인되는 경우에만 인용한다. 가까운 문구만 확보한 경우 개인 적용 여부를 보류한다. 긴 우대 항목은 해당 항목과 공통 제한을 구분해서 인용한다.
- 월 납입액·목돈과 월급·소득·카드 실적·평균 잔액을 나눴다. “월급은 290만원이고 매달 18만원 넣으려고요” 뒤 “일 년”, “카드 실적은 47만원인데 우대받나요?”, “아니 36만원으로 수정해줘”를 보내면 정정할 항목을 묻는다. “카드 실적이요”, “내가 말한 조건 다시 알려줘” 순서로 확인한다. 이 값들은 같은 탭에서만 이어진다. 입력한 수치가 은행에서 확인된 실적이나 실제 가입 가능성을 뜻하지 않는다.

## 같은 질문에서의 변화

기존 세 평가 묶음의 360개 상담 중 장애 주입 12턴을 제외한 690턴을 각 버전의 Python에서 재생했다. 발화는 합성 문장을 순서대로 고정하고 매 턴 응답의 서명 상태를 다음 턴에 전달했다. 모델 분류와 문장 생성을 모두 끄고 시연 DB와 같은 공시를 읽었다. 세 묶음에서 비슷한 질문이 중복될 수 있다. 기대 원문·숫자는 응답 후 채점에만 쓴다.

| 측정 항목 | 이전 시연 5ddc8a5 | 시연 33ecae8 |
|---|---:|---:|
| 요구한 원문을 해당 문서에서 인용 | 493/1,033 | 543/1,033 |
| 해당 상품의 근거를 하나라도 인용 | 687/1,033 | 743/1,033 |
| 필요한 원문을 모두 인용한 턴 | 264/589 | 294/589 |
| 모두 인용하고 추가 문서가 없는 턴 | 208/589 | 238/589 |
| 기대 목록 밖의 문서를 인용한 턴 | 150/690 | 145/690 |
| 기대 목록 밖의 상품을 인용한 턴 | 49/690 | 36/690 |
| 답변에서 빠진 필수 수치 묶음 | 253 | 232 |
| 일반 대화의 불필요한 검색 횟수 | 2 | 0 |

[이전 1차](results/08/regression/first.json) · [이전 2차](results/08/regression/replacement.json) · [이전 3차](results/08/regression/safety.json) · [33ecae8 1차](results/08/regression/33ecae8/first.json) · [33ecae8 2차](results/08/regression/33ecae8/replacement.json) · [33ecae8 3차](results/08/regression/33ecae8/safety.json)

33ecae8의 은행 전체 검색 상위 5개에 필요한 근거가 **531/1,033개(51.4%)** 있었다. 부산은 278/505개, 경남은 253/528개다. 상위 다섯에 있었지만 최종 인용에 없는 근거가 20개, 상위 다섯 밖에서 인용한 근거가 32개였다. 순위가 비어 있던 206개도 분모에 포함했다. 여기에는 상품 한정으로만 검색한 20개가 들어 있다. 직접 추출을 꺼도 같은 집계였다. 이 시험에서 정답 근거가 있는 질문 중 직접 추출만으로 답한 경우가 없어 직접 추출의 일반적인 효과는 판단할 수 없다. [끄고 실행한 1차](results/08/regression/33ecae8/first-no-direct.json) · [2차](results/08/regression/33ecae8/replacement-no-direct.json) · [3차](results/08/regression/33ecae8/safety-no-direct.json)

부산은 285/505개, 경남은 258/528개의 필요 원문을 최종 인용했다. 두 설정에서 각각 인용된 917개 구절은 로컬 PDF 해시와 해당 쪽 본문에 대조했다. 인용이 실제 원문이어도 다른 질문의 답일 수 있다. 정정 분야는 필요 근거 304개 중 137개, 비교는 451개 중 248개를 인용했다. 청약 전환 시 과거 납입 회차를 묻는데 가입금액을 내놓거나, 자동이체의 실적 횟수 정정 뒤 기존 우대 요건을 놓치는 문제가 남는다. 새 독립 검증과 사람 검수는 남아 있다.

## 실제 화면 경로와 복구

[공개 상담 88건](results/08/regression/33ecae8/visitors.json)의 Spring 요청 312턴 중 인용 180턴, 추가 확인 53턴, 근거 부족 65턴이었다. 전체 중앙값 17ms, p95 153ms, 최대 11.662초다. 최초 모델 호출과 다른 테스트의 동시 실행을 포함하며 생성 상담 속도 기준으로 해석할 수 없다. [인용 540개](results/08/regression/33ecae8/citations.json)와 [새 후속 질문 23턴에서 나온 인용 24개](results/08/regression/33ecae8/roles.json)는 모두 로컬 PDF 해당 쪽과 일치했다. 이 두 시험에서 파일 다운로드는 다시 수행하지 않았다. [세션 검사](results/08/regression/33ecae8/session.json)에서 은행 및 탭 재사용 4건을 거절했고 합성 이력이 추가되지 않았다.

[환경 설정](08-local-runbook.md) 후 저장소 루트에서 다음 명령을 실행한다. 서버 검사는 새 시연 주소에서 탭 요청만 사용한다. 기존 이력 저장용 평가 도구를 시연 DB에 연결하지 않는다.

```bash
unset EVAL_TRACE
export PYTHONPATH="$PYTHONPATH:$PWD/scripts/holdout"
for mode in 1 0; do
  for corpus in first replacement safety; do
    BNK_EVAL_CORPUS="$corpus" RAG_DIRECT_ROWS="$mode" python scripts/holdout/evidence_replay.py --measure
  done
done
folder=$(mktemp -d)
python scripts/check_tab_session.py --port 18287
python scripts/check_product_context.py --port 18287 "$folder/roles.jsonl"
python scripts/visitor_dialog.py --url http://127.0.0.1:18287/api/ask > "$folder/visitors.jsonl"
python scripts/verify_citations.py "$folder/visitors.jsonl"
python scripts/visitor_report.py "$folder/visitors.jsonl" "$folder/visitors.html" --revision 33ecae8
```

자동 검사 218개가 통과했다. Python 162개, 평가 도구 15개, 화면 JavaScript 17개, Spring 24개다. 기존 공시·모델 스냅샷과 일치했다. 이전 탭의 서명 상태를 지키기 위해 18285의 기존 프로세스를 유지했다. 새 버전은 18287에서 새 상담으로 시작한다. 두 주소 모두 공시 전용 읽기 전용 DB를 사용한다. 동일 기기에서 두 시연 서버를 동시에 사용하는 경우의 장시간 메모리 안정성은 확인하지 않았다.
