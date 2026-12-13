# MacBook Pro 공개 시연 운영

[챗봇](https://bnkchatbot.thisis-joe.com/)은 MacBook Pro의 Docker Desktop에서 실행한다. Mac mini는 개발과 패키징에 사용한다. 맥북의 `~/workspaces/BNK_RAG_chatbot`은 다른 프로젝트이므로 배포 대상에서 제외한다.

| 구성 | 연결과 데이터 |
| --- | --- |
| 공용 `thorp-cloudflared` | 기존 사이트와 공유하는 터널. `bnkchatbot-edge`를 통해 `http://bnkchatbot-web:8080`으로 연결 |
| `bnkchatbot-web` | Spring Boot, 정적 화면, 탭 상담, 검증한 PDF 다운로드. `public` 프로필에서 이력 및 피드백 경로 제외 |
| `rag` | Python 단일 프로세스. 로컬 Qwen3 4B 분류에 1.2초 제한을 두고 답변 문장 생성은 끈다. 매일 한국 시간 02시에 공시 갱신을 시도한다. |
| `db` | MySQL 8.4. 내부 네트워크 전용. 영속 볼륨은 `bnkchatbot_mysql` |

챗봇 컨테이너는 호스트 포트 공개 없이 실행한다. Docker Desktop이 실행되고 맥북이 깨어 있어야 한다. 로그아웃, 절전, 네트워크 단절, 공용 터널 중지는 가용성에 영향을 준다. RAG 프로세스가 다시 시작되면 기존 탭의 서명 상태를 새로 발급받아야 한다.

## 상태 확인

맥북의 로그인 계정에서 실행한다. 공개 검사에는 양행 합성 질문과 PDF 다운로드가 포함된다. 상담 상태와 질문 원문은 출력하지 않는다.

```sh
export PATH=/Applications/Docker.app/Contents/Resources/bin:$PATH
export DOCKER_CONTEXT=desktop-linux
cd ~/.local/bnkchatbot
docker compose ps
docker compose logs --tail 40 rag
docker compose exec -T rag python - http://bnkchatbot-web:8080 < check.py
python3 check.py https://bnkchatbot.thisis-joe.com
```

## 앱 갱신

자동 배포 대상에 포함되지 않는다. Mac mini 저장소 루트에서 JDK 21로 `deploy/package.sh > build-release.tar`를 실행하고 결과를 맥북의 `~/.local/bnkchatbot/release.tar`로 복사한다. 패키지에는 모델, DB, PDF, 비밀번호가 들어가지 않는다. 맥북에서 위 경로와 Docker 설정을 사용해 다음을 실행한다. 이전 패키지는 복구를 위해 보관한다.

```sh
set -eu
stage=$(mktemp -d ./app.XXXXXXXX)
tar -xf release.tar -C "$stage"
cp "$stage/deploy/.dockerignore" "$stage/.dockerignore"
cp "$stage/deploy/compose.yaml" "$stage/deploy/check.py" .
if [ -d app ]; then mv app "previous-$(date +%Y%m%d%H%M%S)"; fi
mv "$stage" app
docker compose config -q
docker compose build rag bnkchatbot-web
docker compose up -d --no-deps --wait rag bnkchatbot-web
docker compose exec -T rag python - http://bnkchatbot-web:8080 < check.py
```

실패 시 직전 패키지로 동일한 절차를 실행한다. 앱 교체 중 짧은 중단이 생길 수 있다. DB 스키마 변경과 공시 갱신은 이미지 복원으로 되돌릴 수 없다.

## 최초 구성과 복구

- 맥북의 `~/.local/bnkchatbot`은 계정 전용 디렉터리다. `.env`에는 `APP_UID`, `APP_GID`에 해당 사용자의 숫자 ID를 지정하고 `DB_PASSWORD`, `MYSQL_ROOT_PASSWORD`에는 각각 무작위 비밀번호를 넣는다. 운영 비밀값은 Git에 넣지 않는다.
- `models/`에는 [모델 준비 스크립트](../scripts/download_dialog_models.py)로 검증한 Qwen과 E5를 둔다. `pdf/`는 RAG가 쓸 수 있고 웹이 읽을 수 있어야 한다. `init/disclosures.sql`은 빈 MySQL 볼륨에서만 적용한다. 최초에는 동일 시점의 활성 공시 행과 해당 PDF만 사용했다. 예를 들어 원본 DB에서 다음 명령으로 최초 적재 파일을 만든다.

  ```sh
  mysqldump --single-transaction --skip-lock-tables --no-tablespaces --set-gtid-purged=OFF \
      --skip-add-drop-table --skip-triggers --default-character-set=utf8mb4 \
      finance_rag financial_documents --where="source='BNK 예적금 공시 PDF'" > disclosures.sql
  ```

  DB와 PDF는 함께 백업한다. 초기 적재 파일에는 이후 공시 변경이 포함되지 않는다.
- `docker network create --internal bnkchatbot-edge`로 네트워크를 한 번 만들고 위 패키지를 푼 뒤 최초에는 `docker compose up -d --build --wait`로 DB까지 시작한다. 운영 중에는 `down -v`나 볼륨 일괄 삭제를 피한다.
- 기존 커넥터에 `docker network connect --gw-priority -1 bnkchatbot-edge thorp-cloudflared`로 연결한다. 맥북 `~/colima-migration.YyvCYq/thorp.json`에도 동일한 외부 네트워크와 우선순위가 반영돼 있다. 커넥터를 재생성할 때는 이 외부 네트워크가 먼저 존재해야 한다.
- Cloudflare의 thorp 터널에 공개 호스트 `bnkchatbot.thisis-joe.com`만 추가한다. 기존 호스트들과 기본 404 규칙을 유지한다. 연결을 해제할 때는 해당 공개 경로와 전용 DNS 레코드만 제거하고 `docker network disconnect bnkchatbot-edge thorp-cloudflared`를 실행한다. 운영 JSON에서 해당 네트워크 항목만 제거하고 `audit/compose.sha256`을 갱신한다. 변경 전 파일은 맥북의 `audit/bnkchatbot-20261214/`에 있다. 이후 변경이 있으면 전체 파일을 덮어쓰지 않는다.
