# CAIFE

작은 글씨와 복잡한 화면이 어려운 고객이 음성과 쉬운 화면으로 카페 메뉴를 고르도록 돕는 키오스크 프로젝트입니다.

현재 React + FastAPI 기반의 메뉴 선택과 주문 확인 흐름을 구현했습니다. 메뉴·수량과 옵션, 매장 이용 방식, 일회용품 및 결제 방법을 선택하고 최종 금액을 확인할 수 있습니다. 제공된 참고 사진을 바탕으로 음료에 공통 옵션과 샷 선택을 적용하고 캔음료에는 추가 옵션을 제공하지 않습니다. 공통 옵션과 금액은 CAIFE 초기 설정이며, 프랜차이즈 메뉴별 공식 옵션을 확인한 값은 아닙니다. 푸드는 수량만 선택할 수 있습니다. 브라우저 음성 인식(STT)과 음성 안내(TTS)로 기본 메뉴 주문과 주문 확인 화면 이동을 지원합니다. 결제 서비스, 매장 POS와 GPT 대화 주문은 이어서 연결할 항목입니다.

## 주요 폴더

- `frontend/src`: React·TypeScript 키오스크 (Vite). `features/order`는 메뉴·주문, `features/checkout`은 결제, `features/voice`는 음성 인식·안내, `ui`는 공통 화면 요소
- `backend/app`: 메뉴·이미지·주문 저장과 서버 상태 API
- `review_app`: 질문·예상 행동 검토와 사용자 평가 화면
- `backend/tests`: 백엔드 API 테스트
- `scripts/mega`: 메가MGC커피 메뉴·이미지·지점 가격 수집기와 테스트
- `data/menus/mega`: 로컬 수집 데이터와 이미지 (Git 추적 제외)
- `docs/`: 프로젝트 문서

## 메뉴 데이터 준비

메뉴 화면은 `data/menus/mega/mega_menu.json`과 `data/menus/mega/images`의 로컬 데이터를 사용합니다. 수집 데이터와 사진은 GitHub에 포함되지 않으므로 별도로 준비해야 합니다. 데이터가 없으면 메뉴 API는 오류를 표시합니다.

아래 명령은 메뉴 데이터가 없는 새 환경에서 최초로 수집할 때 사용합니다. 이미 가격을 입력한 메뉴 파일이 있다면 덮어쓰므로 아래 명령을 그대로 실행하지 마세요. 가격 수집은 선택 사항이며, 고색산업단지점의 수집 당시 기본가 중 일치하는 메뉴에만 연결합니다.

```powershell
python -m pip install -r scripts/mega/requirements.txt
python scripts/mega/mega_collector.py --output-dir data/menus/mega
python scripts/mega/download_images.py --menu-file data/menus/mega/mega_menu.json --output-dir data/menus/mega/images
python scripts/mega/collect_passorder_prices.py --menu-file data/menus/mega/mega_menu.json --output-file data/menus/mega/mega_menu_priced.json
Move-Item -LiteralPath data/menus/mega/mega_menu_priced.json -Destination data/menus/mega/mega_menu.json -Force
```

사용자가 입력한 가격 엑셀은 다음과 같이 별도 파일로 적용할 수 있습니다. 엑셀은 개인 로컬에 보관하고, 결과를 확인한 후 메뉴 JSON을 교체하세요. 공식 메뉴 수집기는 결과 파일을 새로 만들므로 기존 메뉴 파일에 직접 재수집하면 수동 가격이 사라질 수 있습니다. 재수집 시 별도 폴더에 저장하고 가격 엑셀을 다시 적용하세요. 지점 가격 수집기는 수동 입력 가격을 보존합니다.

```powershell
python scripts/mega/import_prices.py --workbook <가격입력엑셀경로> --menu-file data/menus/mega/mega_menu.json --output-file data/menus/mega/mega_menu_updated.json
```

출처는 [메가MGC커피 공식 메뉴](https://www.mega-mgccoffee.com/menu/menu.php?category=1&menu_category1=1&menu_category2=1&page=1)와 [패스오더 고색산업단지점 메뉴](https://app.passorder.co.kr/normal/4d1abd73-c5bb-45d0-b787-ff341b9f84f9/menus)입니다. 가격과 이미지의 이용 범위는 해당 자료의 이용 조건을 따릅니다. 수집 방법과 저장 필드는 `scripts/mega/README.md` 및 `scripts/mega/README_images.md`를 참고하세요.

## 주문 저장

`POST /api/orders`는 결제 대기 주문을 저장하고, `POST /api/orders/complete`는 키오스크 결제 완료 처리와 주문번호를 기록합니다. 두 경로 모두 서버에서 메뉴, 옵션, 금액을 검증합니다. 동일한 요청 ID와 내용의 재시도에는 같은 영수증을 반환하며, 같은 ID로 주문 내용이나 결제 단계가 달라지면 HTTP 409를 반환합니다. 실제 결제 승인이나 POS 전송은 연결되어 있지 않습니다.

주문 저장은 SQLAlchemy로 처리하고 스키마는 Alembic으로 관리합니다. 기본 SQLite 경로는 `data/orders/caife.sqlite3`이며 `CAIFE_ORDER_DB_FILE`로 변경할 수 있습니다. 최초 마이그레이션은 기존 SQLite 주문과 발급 번호를 그대로 사용합니다. 여러 키오스크에서 주문을 받는 환경은 같은 PostgreSQL DB를 바라보도록 `CAIFE_ORDER_DATABASE_URL`에 `postgresql+psycopg://사용자:비밀번호@호스트/데이터베이스` 형식의 연결 주소를 설정합니다. 결제 완료 번호는 DB에서 발급하며 실패나 롤백으로 번호가 건너뛸 수 있습니다.

Docker Compose는 주문, 리뷰 실행, 감독자 피드백, 승인 사례와 기존 학습 결과를 한 PostgreSQL DB에 저장합니다. DB 포트는 호스트에 공개하지 않습니다. 백엔드는 시작할 때 Alembic을 실행하고, 처음 연결할 때 기존 주문과 리뷰 SQLite를 읽기 전용으로 복사합니다. 기존 영수증 번호, 평가 이력과 학습 모델 ID를 유지합니다. 이관 전에 쓰기 중인 백엔드와 리뷰를 종료하세요. 이관은 비어 있는 대상으로 실행되며, 한 번 완료한 원본은 이후 재시작에서 다시 복사하지 않습니다.

공용 연결 변수는 `CAIFE_DATABASE_URL`입니다. 독립 실행 백엔드에서 PostgreSQL 연결 주소를 지정하지 않으면 로컬 SQLite 설정으로 실행할 수 있습니다.


## 승인 응대 사례 검색

PostgreSQL은 승인 사례의 원본을 저장합니다. `vector-index`는 다국어 MiniLM 임베딩으로 승인된 질문을 벡터화하고, Qdrant는 384차원 코사인 검색을 수행합니다. 모델은 첫 실행 때 내려받아 별도 볼륨에 보관합니다. Qdrant에는 벡터, 사례 ID와 원본 버전만 저장합니다.

색인은 15초 간격으로 새 승인·교체·삭제를 반영합니다. 키오스크가 결과를 사용할 때 PostgreSQL의 현재 원본과 버전을 확인하므로 취소되거나 이전 버전인 사례는 바로 제외됩니다. 벡터 서비스가 준비 중이거나 응답하지 않으면 기존 문자 검색으로 이어갑니다.

## Qwen 자동 파인튜닝

로컬 Docker의 `qwen-trainer`가 PostgreSQL 승인 상태를 확인합니다. 리뷰가 진행 중이면 대기하고, 새 승인 또는 기존 승인 교정이 있으면 주문 동작을 다시 실행하여 기대 장바구니·화면과 일치하는 사례로 Qwen3-0.6B LoRA 학습을 시작합니다. 별도 학습 버튼이나 OpenAI API 키가 필요하지 않습니다.

학습에는 검증된 사례가 12건 이상 필요합니다. 기본값은 동작 재현과 입력 길이 검증을 통과한 전체 사례를 한 번씩 학습하는 것입니다. 짧은 실험에만 `CAIFE_QWEN_MAX_STEPS`를 양수로 지정합니다. 평가 전용 주문은 학습에서 제외합니다. 완료 후 어댑터와 전후 검증 결과는 `caife_qwen_training` 볼륨에 남고, 리뷰의 **학습 결과와 전후 비교**에서 승인 사례, 주문 검증 통과 사례, 실제 학습 건수를 확인할 수 있습니다.

## Docker로 실행하기

Docker Desktop을 실행하고 프로젝트 루트의 로컬 `.env`에 서로 다른 무작위 16진수 비밀번호를 `CAIFE_POSTGRES_ADMIN_PASSWORD`, `CAIFE_POSTGRES_PASSWORD`로 설정합니다. 다음 명령은 기존 SQLite 리뷰 볼륨을 준비하고 PostgreSQL을 시작합니다.

```powershell
docker volume create caife-review_caife_review_data
docker compose up --build
```

- 화면: http://localhost:5173
- 질문 검토실: http://127.0.0.1:8501
- API 상태: http://localhost:8000/api/health
- 메뉴 API: http://localhost:8000/api/menus
- API 문서: http://localhost:8000/docs

종료할 때 터미널에서 `Ctrl+C`를 누릅니다. `docker compose down`은 컨테이너를 정리하며 PostgreSQL 데이터 볼륨을 보존합니다. 정기 백업은 PostgreSQL의 `pg_dump`로 생성하고 복원 가능한지 확인하세요.

GPT 주문을 사용하려면 프로젝트 루트의 로컬 `.env`에 `OPENAI_API_KEY`를 설정합니다. 필요하면 같은 파일에 `CAIFE_FRONTEND_PORT`와 `CAIFE_BACKEND_PORT`로 포트를 지정할 수 있습니다. Git은 `.env`와 `.env.*` 파일을 제외합니다.

## 키오스크 자동 음성 응대

Docker를 실행한 뒤 Windows PowerShell에서 아래 명령으로 키오스크 화면을 엽니다. CAIFE 전용 Chrome 프로필을 사용하고, 마이크 권한은 시연 기기에서 처음 한 번 허용합니다.

```powershell
.\scripts\start_kiosk.ps1
```

첫 화면에서 인사를 한 뒤 마이크가 켜집니다. 듣는 중 상태를 확인하고 “아아 두 잔 주세요”처럼 말씀하세요. 응답이 없으면 듣기를 종료하며, 매장 또는 포장 버튼으로 주문을 계속할 수 있습니다.

```powershell
.\scripts\start_kiosk.ps1 -Camera
```

일반 실행은 카메라가 꺼져 있습니다. 개발 중에는 첫 화면 헤더의 카메라 버튼으로 켜거나 끌 수 있습니다. `-Camera` 옵션을 사용하면 카메라를 켠 상태로 시작합니다. 처음 켤 때 카메라 권한을 허용하고 정면을 잠시 비워 기준 화면을 잡습니다. 정면의 영상 변화가 지속되면 인사합니다. 감지는 브라우저에서 실행하며, CAIFE는 카메라 영상을 저장하거나 전송하지 않습니다. 카메라 버튼을 끄거나 메뉴 화면으로 이동하면 카메라를 끕니다. 음성 인식은 브라우저의 음성 서비스를 사용합니다.

## Docker 없이 개발하기

Python 3.12와 Node.js 24 기준입니다. 각각 별도 터미널에서 실행합니다.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m alembic upgrade head
uvicorn app.main:app --reload
```

```powershell
cd frontend
npm ci
npm run dev
```

개발용 Docker 포트는 이 PC의 `127.0.0.1`에서 접속합니다. 프론트엔드는 `/api` 요청을 백엔드로 전달합니다. Compose는 로컬 설정 중 `OPENAI_API_KEY`와 `CAIFE_OPENAI_ORDER_MODEL`만 백엔드에 전달합니다. Python을 직접 실행할 때는 셸 환경변수로 설정합니다.

## 다음 개발 순서

1. 메뉴 정보와 주문 발화를 연결해 텍스트 대화를 구현합니다.
2. 음성 입력을 붙이고 손님이 내용을 확인·수정할 수 있도록 합니다.
3. 음성 주문에서 메뉴와 옵션이 빠지면 질문하고, 확인된 주문을 목록에 담습니다.
4. 결제 테스트 연동을 진행합니다.

## 주문 도우미 연동

키오스크는 음성 인식 결과, 최근 대화와 현재 주문 상태를 `POST /api/assistant/turn`으로 보냅니다. 서버에 `OPENAI_API_KEY`가 설정되어 있으면 GPT가 매장 메뉴를 보고 허용된 주문 동작을 제안합니다. 서버는 메뉴와 옵션을 검증하고, 키오스크는 기존 장바구니 코드로 가격을 계산하고 화면을 바꿉니다. 등록 정보 문의는 기존 자료로 답하며 GPT에 매장 안내 원문을 전달하지 않습니다. 응답의 `source: "openai"`로 GPT 경로를 구분합니다. 키가 없으면 기존 규칙으로 동작하고, 호출 실패 시 주문을 변경하지 않고 터치 선택을 안내합니다. 모델은 `CAIFE_OPENAI_ORDER_MODEL`(기본 `gpt-5.4`)로 설정합니다.

검색은 `data/menus/mega/processed_v2`의 `menus.normalized.json`과 `menus.aliases.json`, 그리고 `data/store/store.facts.json`을 사용합니다. 경로는 `CAIFE_MENU_FACTS_DIR`과 `CAIFE_STORE_FACTS_FILE`로 변경할 수 있습니다. 자료 생성은 [전처리 안내](scripts/preprocessing/README.md)를 참고하세요. 영양 정보를 찾지 못하면 확인이 어렵다고 안내하며, 가상 매장 정보는 공개 설정이 적용된 항목만 사용합니다.

GPT 판단을 실행할 때는 같은 주소에서 `mode: "decision"`과 `actions`를 반환합니다. 예를 들어 필요한 온도만 물을 때는 다음 형식을 사용합니다. `items`의 각 항목은 처리 중인 메뉴 ID 후보와 해당 수량을 담습니다.

```json
{
  "version": 1,
  "mode": "decision",
  "actions": [
    { "type": "ask", "field": "temperature", "text": "나머지 한 잔은 어떤 온도로 드릴까요?", "choices": ["아이스", "따뜻하게"] }
  ]
}
```

실제 GPT 응답과 장바구니 연결을 확인하려면 Docker 실행 후 PowerShell에서 `$env:CAIFE_LIVE_TEST_URL = 'http://127.0.0.1:5173'`을 설정하고 `node --test frontend/tests/orderAssistant.live.test.js`를 실행합니다. GPT 요청 2회가 발생하며 주문 저장이나 결제는 진행하지 않습니다.

키오스크는 [주문 동작의 형식과 검증](frontend/src/features/order/orderAssistant.js)을 기준으로 요청을 검사한 뒤 화면에 반영합니다. `node --test frontend/tests/orderAssistant.test.js`로 온도가 다른 두 잔 주문과 잘못된 응답을 검증할 수 있습니다.

## 데이터 전처리

메뉴 검색 문서와 합성 주문 문장 분할은 [전처리 안내](scripts/preprocessing/README.md)에 따라 생성합니다.

프로젝트 루트에서 `python scripts/preprocessing/train_intents.py`를 실행하면 학습 세트로 문자 TF-IDF와 두 분류기를 학습하고 검증 Macro F1로 모델을 선택합니다. `python scripts/preprocessing/probe_intents.py`는 짧은 표현 12건을 별도로 평가합니다.

[학습 결과서](docs/CAIFE_ML_학습_결과서.pdf)와 [모델·실측 지표](models/intent_baseline/)를 제공합니다. scikit-learn 1.5.2 환경에서 `joblib.load("models/intent_baseline/intent_pipeline.joblib").predict(["메뉴판을 크게 보여주세요"])`로 분류할 수 있습니다.

이 모델은 단일 의도 분류 실험에 사용합니다. 키오스크의 복합 주문 판단은 GPT가 담당합니다.

## AWS 발표 배포

EC2 한 대의 Terraform 구성과 HTTPS, 데이터 전달, Docker 배포 절차는 [AWS 배포 가이드](infra/aws/README.md)에 정리했습니다.
