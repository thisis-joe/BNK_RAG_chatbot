# BNK 예적금 상품공시 RAG

BNK부산은행과 BNK경남은행의 예적금 상품설명서·약관을 기반으로 질문 의도에 맞는 답변을 생성하는 Spring Boot MVC + Python RAG 학습 프로젝트입니다.

## 은행 선택

첫 화면에서 부산은행 또는 경남은행을 선택하면 해당 은행의 예적금 문서만 검색합니다. 상담을 닫고 은행을 다시 선택하면 대화가 초기화됩니다. 다른 은행을 지정하거나 두 은행을 비교하는 질문에는 은행 변경 방법을 안내합니다.

Spring `POST /api/ask`와 Python `POST /ask` 모두 `bank`에 `BNK부산은행` 또는 `BNK경남은행`을 지정해야 합니다.

```json
{"bank":"BNK경남은행","question":"정기예금 가입기간은?"}
```

브라우저에서는 상품을 몰라도 ‘어떤 상품이 있나요?’로 시작할 수 있습니다. 월 예산을 말씀하신 뒤 기간을 덧붙이거나, 두 후보 중 하나를 고르고 설명서의 어느 쪽인지 물어보세요. [사용자와 평가자 관점의 시연](docs/08-visitor-dialog.md)에서 이어지는 예를 확인할 수 있습니다.

**상담 내용은 현재 탭에서만 이어집니다.** 일반 새로고침은 복원을 시도합니다. 새 상담, 은행 변경, 상담 종료를 누르면 저장한 상태를 비웁니다. 창을 닫았다가 새로 열면 새 상담으로 시작합니다. 공용 기기에서는 창을 닫기 전에 ‘상담 종료’를 누르세요.

새 브라우저는 첫 요청에 UUID 형식의 `sessionId`와 빈 문자열 `tabState`를 보내고 이후 같은 은행·UUID와 함께 직전 응답의 상태를 보냅니다. 이 요청은 상담 DB에 기록하지 않습니다. 위 예시처럼 `tabState`를 생략하는 기존 API는 질문과 답변을 DB에 저장합니다. [탭 상태와 호환 경로](rag-service/README.md)를 참고하세요.

현재 로컬 상담은 **검증 중**입니다. 일반 대화는 공시를 조회하지 않도록 분기하고, 상품 질문은 선택한 은행의 설명서 조항을 찾아 답합니다. ‘답변근거’에서 문서·쪽수·인용문과 PDF를 확인하세요. 실시간 판매 상태나 개별 가입 승인을 확정할 수 없습니다. [08 검증 결과와 실행·복구 절차](docs/08-local-model-results.md)를 먼저 확인하세요.

## 예적금 공시 자동 갱신

Python RAG 서버가 실행 중이면 매일 **한국 시간 02:00**에 별도 프로세스로 두 은행의 PDF를 확인한다. 서버가 꺼져 있던 시간의 작업은 자동으로 보충하지 않는다. 여러 서버를 운영할 때는 같은 MySQL과 PDF 저장소를 사용하고 스케줄러 한 곳만 활성화한다. 자동 실행을 끄려면 서버 시작 전에 `BNK_SYNC_ENABLED=false`로 설정한다.

- 부산은행은 [적립식](https://www.busanbank.co.kr/ib20/mnu/BHPCSC319002001), [거치식](https://www.busanbank.co.kr/ib20/mnu/BHPCSC320002002), [입출금](https://www.busanbank.co.kr/ib20/mnu/BHPCSC321002003), [주택청약](https://www.busanbank.co.kr/ib20/mnu/BHPCSC322002004), [외화](https://www.busanbank.co.kr/ib20/mnu/BHPCSC323002005) 공시에서 PDF 링크를 읽는다.
- 경남은행은 [예금 약관·상품설명서](https://www.knbank.co.kr/ib20/mnu/BHPCSC030205000)의 모든 페이지를 순회하고 행 번호가 연속인지 검사한다.
- 두 은행 모두 판매중단·종료 표시가 있는 항목을 제외한다. 공시 목록만으로 실제 가입 가능 여부를 확정할 수 없다.
- 동일 URL의 파일 교체도 감지하도록 매번 PDF를 내려받아 SHA-256을 비교한다. 원본은 `data/raw/bnk/<SHA256>.pdf`로 보관한다. 경로를 변경하려면 Spring과 Python에 동일한 절대 경로를 `BNK_PDF_DIR`로 지정한다.
- 신규·변경 문서만 PyMuPDF로 분할한다. 다운로드 오류, 잘린 PDF, 추출 본문이 없는 PDF 또는 은행별 분류 내 기존 항목의 25% 초과 누락 시 전체 반영을 중단한다. 대량 개정 시 원본 목록과 서버 로그를 확인한다. 이미지 전용 PDF에는 별도 OCR이 필요하다.
- 활성 버전은 MySQL 트랜잭션으로 함께 전환한다. 삭제·변경된 이전 버전은 과거 질문의 다운로드를 위해 유지하므로 디스크 사용량을 주기적으로 확인한다. 기존 시연 데이터와 고정 답변은 첫 동기화 후 예적금 검색에서 제외한다.

프로젝트 루트에서 Python 3.12 환경으로 실행한다. Spring이 먼저 `financial_documents` 테이블을 생성해야 한다. DB 접속 설정은 RAG 서버와 같은 `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USERNAME`, `DB_PASSWORD`를 사용한다.

```bash
source rag-service/.venv-rag-py312/bin/activate
python -m pip install -r rag-service/requirements.txt
python scripts/sync_deposits.py           # 원격 목록과 PDF 검증만 수행
python scripts/sync_deposits.py --apply   # 최초 적재 또는 수동 갱신
PYTHONPATH=rag-service:scripts python -m unittest discover -s scripts
```

## 구성

- Spring Boot MVC: 정적 챗봇 화면, RAG REST API, 질문 기록 저장
- Spring Data JPA에서 기존 API의 질문 이력과 답변 피드백 저장
- MySQL: 상품설명 자료와 질문 기록 저장
- Python FastAPI는 08 로컬 모드에서 세션 상태, 공시 조항 검색, Qwen3 문장 생성·검증을 담당합니다. 기존 LangGraph 혼합 검색 경로는 별도로 유지합니다.
- Frontend: `index.html`, `style.css`, `app.js` 정적 파일 3개
- 공개 시연은 [MacBook Pro Docker Compose와 공용 Cloudflare Tunnel](deploy/README.md)에서 운영합니다.

## 실행 순서

로컬 MySQL에 DB와 계정을 준비합니다.

```bash
mysql -uroot -e "CREATE DATABASE IF NOT EXISTS finance_rag CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
mysql -uroot -e "CREATE USER IF NOT EXISTS 'finance'@'localhost' IDENTIFIED BY 'finance';"
mysql -uroot -e "GRANT ALL PRIVILEGES ON finance_rag.* TO 'finance'@'localhost'; FLUSH PRIVILEGES;"
```

Spring Boot를 실행합니다.

```bash
./gradlew bootRun
```

다른 터미널에서 프로젝트 루트를 기준으로 대화형 RAG를 실행합니다. Python 3.12를 사용하며 최초 설치 시 Qwen3 4B와 multilingual-e5-small 모델 파일 약 2.6GB를 내려받습니다. 기존에 설치했다면 다운로드 단계는 생략할 수 있습니다.

```bash
source rag-service/.venv-rag-py312/bin/activate
python -m pip install -r rag-service/requirements.txt
python -m pip install -r rag-service/requirements-local.txt
# Metal을 사용할 수 없는 macOS 환경에서만 CPU 전용으로 재빌드
python scripts/build_llama_cpu.py
python scripts/download_dialog_models.py
cd rag-service
RAG_RETRIEVAL_MODE=hybrid RAG_GENERATION_MODE=local python -m uvicorn app:app --port 8000
```

브라우저에서 `http://localhost:8080`에 접속합니다.

## 공개 시연 배포

[비공식 예적금 챗봇](https://bnkchatbot.thisis-joe.com/)은 Spring이 화면과 API를 같은 주소에서 제공합니다. 공개용 프로필에서는 탭 상태가 필수이며 이력과 피드백 API는 비활성화됩니다. [맥북 운영 및 복구 방법](deploy/README.md)을 참고하세요.

### 이전 Vercel 구성

프론트엔드는 Vercel에 정적 사이트로 배포하고, API는 항상 켜져 있는 개인 Mac의 Spring Boot 서버를 Cloudflare Tunnel로 공개한다.

- Vercel 프로젝트 루트: `src/main/resources/static`
- API 도메인: `https://api.bnkaichat.xyz`
- 프론트 API 연결: 루트 `vercel.json` 또는 `src/main/resources/static/vercel.json`의 `/api/*` rewrite

Vercel에서 404가 뜨면 프로젝트가 정적 파일 폴더를 output으로 못 잡은 경우가 많다. 현재는 repo 루트로 배포해도 루트 `vercel.json`이 `src/main/resources/static`을 output으로 지정한다. Cloudflare에서 도메인 활성화를 기다리라는 상태라면, 가비아에 입력한 Cloudflare nameserver가 전파되는 중이다. 활성화 뒤 `api.bnkaichat.xyz`를 Cloudflare Tunnel에 연결하고, Vercel에는 프론트 도메인만 연결한다. 자세한 절차는 `docs/01-runbook.md`를 따른다.

## 학습 문서

문서는 번호 순서대로 읽으면 자연스럽게 이해되도록 정리했습니다.

- [대화형 RAG, PDF 청킹과 임베딩 실측](docs/07-dialog-rag.md)
- [로컬 예적금 상담 챗봇 개선 계획과 합격 기준](docs/08-local-model-plan.md)
- `docs/00-project-guide.md`: 전체 개요와 읽는 순서
- `docs/01-runbook.md`: 실행, 빌드, API 확인
- `docs/02-architecture-and-rag.md`: 도메인, Spring, RAG, LangGraph, embedding, Gemma, LoRA/QLoRA
- `docs/03-phase-thinking.md`: 1차부터 현재까지의 문제 발견과 해결 흐름
- `docs/04-installment-deposit-comparison-insights.md`: 적립식예금 비교분석과 인사이트
- `docs/rag/deposit-chatbot-knowledge.md`: 상담용 상품 지식, 추천 규칙, 대화 맥락 처리 규칙
- `docs/05-lora-qlora-dataset.md`: LoRA/QLoRA 학습 데이터셋 포맷
- `docs/06-interview-qa.md`: 면접 예상 질문과 답변

## 기존 부산은행 적금 시연 자료 재현

시연 재현을 위해 부산은행 적립식예금 원본 PDF는 `data/raw/busanbank/product-disclosure/deposit/installment` 아래에 포함한다.
`data/processed` 산출물은 Git에 포함하지 않고 필요할 때 다시 생성한다.

```bash
python3 scripts/extract_busanbank_zip.py \
  --zip /Users/Joseph/Desktop/적립식예금.zip \
  --dest data/raw/busanbank/product-disclosure/deposit/installment

rag-service/.venv-rag/bin/python scripts/import_busanbank_installment_pdfs.py \
  --pdf-dir data/raw/busanbank/product-disclosure/deposit/installment \
  --processed-dir data/processed/busanbank/product-disclosure/deposit/installment \
  --replace
```
