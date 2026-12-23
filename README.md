# 씀씀이

아이폰 알림과 Apple Intelligence 분석 결과를 수집하는 개인 웹 가계부입니다. 사용자마다 독립된 거래·설정·토큰을 갖습니다. 기본 주소 예시는 `money.youdomain.com`입니다.

거래 예시는 가상 데이터입니다. 운영 설정, 키 관리 및 공개 전 점검은 [SECURITY.md](SECURITY.md)를 참고하세요.

## 포함 기능

- ID·비밀번호 로그인, 관리자 계정 추가, 사용자별 데이터 분리
- 사용자 선택형 TOTP, QR 등록, 인증번호 재사용 차단
- 비밀번호 변경, Pushover 인증번호를 통한 비밀번호 재설정
- 기기별 알림 등록 전용 Bearer 토큰 발급·폐기
- 카드·계좌·네이버페이 포인트/머니 수집, 직접 수입·지출 등록
- 날짜별·주간·월간·연간 기간 선택, 카테고리·거래처·요일·결제수단별 분석
- 달력, 검색·필터·페이지네이션, CSV 내보내기
- AI 원래 분류와 최종 사용자 분류 보관, 거래처별 규칙, 월 예산
- 실패 알림 보관과 JSON 수정 후 재처리
- 모바일 반응형, 라이트·다크 테마, 홈 화면 추가용 웹 앱 manifest

기본 분석 방식은 아이폰 AI입니다. OpenAI 또는 Gemini를 연결하면 서버에서 해당 API를 호출합니다. OpenAI에는 알림 원문과 분류명, Gemini에는 거래 구조와 업종 단서를 보냅니다. 외부 단축어 서명을 요청할 경우 Shortcuty에 사이트 주소와 단축어 양식이 전송됩니다. 프런트엔드 라이브러리와 폰트를 외부 CDN에서 받지 않습니다.

## Docker 설치

Python 3.12 기반 이미지이며 라즈베리파이 ARM64와 일반 x86_64에서 빌드할 수 있도록 작성했습니다. 이 패키지에서 Docker 실기동은 검증하지 않았습니다.

프로젝트 루트에서 처음 설치할 때 로컬 설정을 만드세요.

```bash
umask 077
cp -n .env.example .env
```

`.env`에서 `PASSKEY_HOST`를 실제 HTTPS 호스트명으로 바꿉니다. 예시 주소로 실제 알림이나 토큰을 전송하지 마세요. 패스키를 이미 사용한다면 기존 도메인을 유지하세요. `SITE_NAME`은 화면 제목, `MONEY_PORT`는 호스트 포트입니다. 이 파일은 Docker Compose가 읽습니다. Python을 직접 실행할 때는 환경변수로 지정합니다.

아래 계정명은 예시입니다. 본인 계정명으로 바꾸세요.

```bash
docker compose up -d --build
docker compose exec money flask --app app:create_app create-user demo_admin --admin
```

두 번째 명령에서 비밀번호를 입력합니다. 기본 계정이나 기본 비밀번호는 없습니다. 비밀번호 길이는 12~128자입니다. 추가 계정은 관리자 로그인 후 설정 화면에서 생성합니다.

```bash
docker compose logs --tail=100 -f money
docker compose stop
docker compose start
docker compose restart
```

기본 호스트 포트는 `127.0.0.1:8096`이며 `MONEY_PORT` 환경변수로 바꿀 수 있습니다. 인증 쿠키는 기본적으로 HTTPS에서만 동작합니다.

## 기존 Nginx 연결

`nginx.conf.example`의 location 설정을 기존 `money.youdomain.com` HTTPS 서버 설정에 통합합니다. 예시 인증서 경로를 실제 경로로 바꾸세요. 기존 Nginx 설치나 인증서를 덮어쓰지 않습니다.

- Nginx가 같은 호스트에서 실행되면 예시의 `http://127.0.0.1:8096`을 사용합니다.
- Nginx가 Docker 컨테이너라면 해당 컨테이너의 127.0.0.1은 다른 네트워크입니다. 공용 Docker 네트워크에 두 서비스를 연결한 후 upstream을 `http://money:8096`으로 설정합니다. 이 경우 money 서비스의 호스트 포트 공개는 제거할 수 있습니다.
- Nginx가 별도 장비라면 사설 인터페이스 바인딩과 방화벽을 조정해야 합니다. 현재 compose는 외부 장비 접속을 허용하지 않습니다.
- `TRUST_PROXY=1`은 바로 앞 Nginx 한 대를 신뢰합니다. 전달 헤더는 예시처럼 Nginx가 덮어쓰도록 합니다.
- DNS·TLS 발급·실제 Nginx 설정 변경은 패키지 밖의 운영 작업이며 자동으로 수행하지 않았습니다.

## 첫 설정

1. 로그인 후 설정에서 필요하면 OTP를 등록합니다. 인증 앱의 번호를 확인한 후 활성화됩니다.
2. Pushover User Key와 Application API Token을 등록합니다. 받은 인증번호를 입력해야 복구용 연결이 활성화됩니다.
3. 자동화 수집 토큰을 발급합니다. 화면에 한 번만 표시되므로 단축어에 저장합니다.
4. 단축어에서 알림 종류에 맞는 프롬프트를 적용합니다.

Pushover의 사용자 계정·서비스 이용 조건은 별도이며 앱에 API 자격증명이 포함되어 있지 않습니다. Pushover 연결과 실제 발송은 사용자의 키 설정 후 확인해야 합니다.

## 아이폰 자동화 요청

아이폰 AI 모드에서는 관리자가 설정의 단축어 연결 방법에서 서명 요청 후 검토하고 게시할 수 있습니다. 개인 토큰은 설치 시 입력합니다. 아래는 직접 연동할 때 사용하는 형식입니다.

한 요청에 알림 한 건을 전송합니다. 기존 카드·은행 프롬프트 결과와 호환됩니다. `prompts` 폴더에는 같은 출력 필드의 정리본을 제공합니다. 정리본 자체의 Apple 클라우드 실행 결과는 검증하지 않았으므로 이미 테스트한 프롬프트를 계속 사용해도 됩니다.

1. 앱별 알림 자동화를 만듭니다.
2. 시작 직후 현재 시각을 시간대가 있는 ISO 8601 형식으로 저장하고 UUID를 생성합니다.
3. 카드·은행·네이버페이별로 모델을 실행합니다. 알림 본문에 카드사·은행명이 없으면 앱 이름도 원문 앞에 붙입니다.
4. `URL 콘텐츠 가져오기`에서 POST, JSON 본문과 Authorization 헤더를 설정합니다.
5. 네이버페이에서 `카드 간편결제`가 포함되면 모델 실행과 API 요청을 건너뜁니다. 포인트·머니 알림만 처리합니다.

```http
POST /api/v1/notifications
Authorization: Bearer 발급한_토큰
Content-Type: application/json
```

```json
{
  "event_id": "00000000-0000-4000-8000-000000000001",
  "source": "KB Pay",
  "received_at": "2026-12-21T16:00:00+09:00",
  "raw_message": "KB국민카드0001승인 50,000원 일시불 12/20 16:00 (주)가상주유소 누적100,000원",
  "ai_response": "{\"payment_method\":\"카드\",\"card_company\":\"KB국민카드\",\"card_number\":\"0001\",\"transaction_type\":\"승인\",\"amount\":50000,\"currency\":\"KRW\",\"merchant\":\"(주)가상주유소\",\"date\":\"12/20\",\"time\":\"16:00\",\"category\":\"주유충전\"}"
}
```

`ai_response`는 JSON 문자열 또는 객체를 받습니다. 객체가 하나인 배열도 허용하며 여러 건 배열은 실패 알림으로 남깁니다. `paymentmethod` 등 알려진 밑줄 누락은 서버가 표준 키로 대응합니다. 서로 다른 값이 충돌하면 확인 대상으로 남깁니다.

요청 성공은 저장 완료 또는 확인함 보관을 의미합니다. 상태를 함께 확인하세요.

| status | 의미 |
| --- | --- |
| saved | 거래 등록 완료 |
| review | 거래 등록 후 내용·분류 확인 필요 |
| invalid | 원문과 AI 응답만 보관, 거래 등록 대기 |
| ignored | 카드 간편결제·거절·일반 안내 등 등록 제외 |

최초 수신은 HTTP 201, 동일 요청 재전송은 HTTP 200과 `duplicate=true`를 반환합니다. **재전송할 때 event_id, received_at, 원문, AI 응답을 그대로 유지**해야 합니다. 같은 event_id에 다른 내용을 보내면 409입니다. 재전송 기능 자체는 단축어에서 구성해야 합니다. 매번 새 UUID를 생성하면 새로운 알림으로 인식합니다.

## 집계 방식

- 카드 승인과 수동 지출은 지출, 카드 취소·부분취소는 환불입니다. 환불 발생일에 순지출에서 차감합니다.
- 같은 사용자·카드사·카드번호·가맹점·통화·금액의 이전 승인 후보가 90일 이내 하나인 전체 취소만 자동 연결합니다. 취소가 먼저 도착해도 이후 재검사합니다. 원문은 삭제하지 않습니다.
- 카드번호가 없거나 후보가 여러 개인 취소, 부분취소의 원승인 연결은 자동화하지 않습니다. 환불 금액은 집계에 반영합니다.
- 사람 이름만 있는 계좌 거래는 미확정으로 보관합니다. 1원도 자동 제외하지 않습니다.
- 미확정·이체·카드대금정산·제외는 수입·지출 합계에 들어가지 않습니다.
- 네이버페이 포인트·머니 결제는 지출로 기록합니다. 충전 계좌 출금은 사용자가 이체로 지정하여 중복 지출을 막습니다. 은행 간 이체·충전을 자동 연결하지 않습니다.
- 거래처 규칙은 이후 거래에 적용합니다. 카드 취소를 지출로 바꾸지 않도록 카드의 방향은 유지합니다. 은행 규칙은 미확정 거래에 적용하며 입출금 방향과 맞는 규칙만 사용합니다.
- 외화는 원통화로 저장하고 통화별 합계를 제공합니다. USD의 원화 환산액은 참고용입니다.
- 금액 저장 및 서버 합산은 Decimal을 사용합니다. 차트 표시 시에는 JavaScript 숫자로 변환합니다.
- 알림에 연도가 없으면 수신일과 가장 가까운 연도를 적용하고 '연도 추정'으로 표시합니다. 날짜가 없으면 수신 시각, 시간만 없으면 해당 날짜 00:00과 '시각 미상'으로 표시합니다. 연도·날짜 추정은 과거 알림을 뒤늦게 입력할 때 확인이 필요합니다.
- 네이버페이 결제 시각은 단축어가 기록한 received_at을 사용하며 '알림 수신 시각'으로 표시합니다.
- 같은 분·금액·상대방이라는 이유로 서로 다른 알림을 삭제하지 않습니다. 잔액이 다른 1원 거래도 각각 남습니다.

## 비밀번호·OTP 복구

비밀번호 찾기는 5분 유효·최대 5회 입력·일회용 인증번호를 사용합니다. 성공하면 기존 로그인과 수집 토큰을 폐기하며 OTP 설정은 유지합니다. 사용자 존재 여부와 무관하게 같은 안내 문구를 표시합니다.

Pushover 또는 OTP 기기를 잃어버린 경우 서버 관리자가 실행합니다.

```bash
docker compose exec money flask --app app:create_app reset-user demo_admin
```

이 명령은 비밀번호를 변경하고 OTP와 수집 토큰, 기존 로그인을 해제합니다.

## 데이터와 백업

`money-data` 볼륨에 SQLite와 암호화 키가 저장됩니다. 계정 비밀번호는 Werkzeug 해시, 토큰은 SHA-256 다이제스트, OTP, AI API 키와 Pushover 자격증명은 Fernet 암호문으로 저장합니다. 알림 원문과 거래 내역은 DB에 평문으로 저장됩니다. 호스트·백업 접근 권한을 관리하세요.

실행 중 DB는 SQLite backup API로 백업합니다.

```bash
umask 077
mkdir -p ../ledger-private-backup
docker compose exec money flask --app app:create_app backup /app/data/money-backup.sqlite
docker compose cp money:/app/data/money-backup.sqlite ../ledger-private-backup/money-backup.sqlite
docker compose cp money:/app/data/encryption.key ../ledger-private-backup/encryption.key
docker compose cp money:/app/data/session.key ../ledger-private-backup/session.key
```

암호화 키를 잃으면 OTP, AI API 키와 Pushover 자격증명을 복구할 수 없습니다. 백업 파일을 소스 저장소에 올리지 마세요. 복원 시 서비스를 정지한 상태에서 money.db와 키 파일을 같은 볼륨에 복원하고 UID 10001이 읽고 쓸 수 있도록 소유권을 맞춥니다. 이전 DB의 WAL/SHM 파일은 보관 후 제거하고 시작합니다. `docker compose down -v`는 운영 데이터를 지웁니다.

원문 자동 보관기간·자동 삭제·정기 백업 스케줄은 아직 설정하지 않았습니다.

## 로컬 실행과 테스트

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
COOKIE_SECURE=0 .venv/bin/flask --app app:create_app create-user demo_admin --admin
COOKIE_SECURE=0 .venv/bin/python app.py
.venv/bin/python -m pytest -q
```

Windows PowerShell에서는 `.venv\Scripts\python.exe`와 `.venv\Scripts\pip.exe`를 사용하고 `$env:COOKIE_SECURE="0"`을 설정합니다. 운영 HTTPS에서는 COOKIE_SECURE=1을 유지합니다.

## 현재 범위와 검증 한계

완성된 첫 구현이며 테스트 환경의 결과입니다. 실제 iPhone 자동화·사용자 Pushover·운영 Nginx 연결은 수행하지 않았습니다. 정기결제 탐지, 자산 잔액 통합, 월말 리포트 발송, 오프라인 거래 편집은 후속 확장 범위입니다. PWA는 홈 화면 실행을 위한 manifest를 제공하며 거래 데이터의 오프라인 캐시는 만들지 않았습니다.

보안·연동 참고 문서

- https://flask.palletsprojects.com/en/stable/web-security/
- https://pyauth.github.io/pyotp/
- https://pushover.net/api
