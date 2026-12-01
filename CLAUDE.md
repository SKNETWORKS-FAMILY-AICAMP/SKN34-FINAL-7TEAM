# CAIFE 프로젝트 인수인계

2026-12-01 기준 · 클로드가 저장소에서 처음 읽을 문서

CAIFE는 고령층과 디지털 취약계층이 음성과 화면 버튼으로 카페 메뉴를 주문할 수 있도록 만든 웹 키오스크다. 주문 화면과 운영자 리뷰를 별도로 제공한다. 코드 변경에 착수하기 전에 [저장소 협업 지침](AGENTS.md)을 읽는다. 구현 여부는 소스, 실행 설정, 재현 가능한 테스트를 기준으로 판단한다. 기존 README와 초기 PDF에는 이전 SQLite 구성이나 GPT 연동 전 설명이 남아 있다.

## 현재 상태

| 항목 | 상태 |
| --- | --- |
| 고객 키오스크 | React·TypeScript·Vite. 음성·터치 주문, 메뉴·옵션·수량 수정, 매장/포장, 큰 글씨, 천천히 듣기, 주문 확인과 완료 화면 |
| 주문 판단 | OpenAI Responses API의 GPT 6.2-sol. 메뉴와 현재 주문 상태로 응대 또는 구조화된 동작을 생성 |
| 리뷰 자동화 | 질문 생성 → 행동 실행 → 평가 → 최종평가 교정 → 같은 초기 상태로 재검증 → 승인 또는 감독자 검토 |
| 운영 저장소 | Docker Compose에서 PostgreSQL에 주문·리뷰·승인 원본을 저장하고, Qdrant에 승인 질문 벡터를 색인 |
| 주문 완료 | 서버가 주문을 저장하고 번호를 발급하는 데모 흐름. 외부 PG, 실제 카드 승인, POS, 영수증 프린터 연동은 미구현 |
| ML | 문자 TF-IDF + 로지스틱 회귀 단일 의도 모델. 비교 실험과 리뷰의 단일 의도 재학습에 사용 |
| Qwen | CPU 비교와 LoRA 실험을 마치고 운영·학습 코드와 전용 Docker 서비스를 제거. 실시간 모델은 GPT 6.2-sol |
| 배포 | 서울 리전 EC2용 Terraform·Compose·Caddy 설정이 있다. 실제 AWS 실행 및 실물 기기의 시연 여부는 별도 확인 필요 |

## 저장소 지도

| 경로 | 먼저 볼 곳 |
| --- | --- |
| [frontend/src](frontend/src) | `App.tsx`가 주문 상태와 동작을 연결한다. `features/order`는 메뉴와 장바구니, `features/checkout`은 주문 확인과 완료, `features/voice`는 STT·TTS·접근 감지, `ui`는 공통 버튼·수량 조절이다. |
| [backend/app](backend/app) | `main.py`는 API 진입점, `assistant_turn.py`는 주문 요청과 동작 검증, `assistant_evidence.py`는 메뉴·매장 근거 조회, `openai_order.py`는 프롬프트·스키마·모델 호출을 담당한다. |
| [backend/app](backend/app) | `menus.py`는 메뉴·옵션·이미지, `orders.py`와 `order_storage.py`는 주문·번호 저장, `review_feedback.py`는 승인 조회·순위 결정, `vector_index.py`와 `vector_client.py`는 색인·검색을 담당한다. |
| [backend/migrations](backend/migrations) | Alembic 스키마. `import_legacy.py`에서 기존 SQLite 주문·리뷰 이관을 확인한다. |
| [review_app](review_app) | `app.py`는 진입점, `question_scenarios.py`는 질문, `run_review.py`·`kiosk_replay.mjs`는 실행·재현, `final_answer.py`는 교정, `review_records.py`는 대기와 기록을 맡는다. |
| [review_app](review_app) | `automatic.py`는 자동 작업, `batch_meter.py`는 비용, `run_training.py`는 단일 의도 재학습, `comparisons.py`·`holdout.py`는 전후 비교, `static`은 운영자 화면이다. |
| [scripts/mega](scripts/mega) | 공식 메뉴 수집, 이미지 다운로드, 수집 또는 수동 가격 병합 |
| [scripts/preprocessing](scripts/preprocessing) | 메뉴 정규화·별칭·영양 정보, 매장 안내, 합성 주문·승인 사례 가공, 의도 모델 학습 및 검색 실험 |
| [models/intent_baseline](models/intent_baseline) | 학습 모델 `intent_pipeline.joblib`, 분류 지표 `metrics.json`, 오분류 사례 `diagnostics.json` |
| [infra/aws](infra/aws) | Terraform, AWS Compose, Caddy, 서버 부트스트랩·배포 스크립트와 보안 테스트 |
| [docs](docs) | 제출 PDF와 설계 자료 |

## 고객 주문과 화면 동작

1. 첫 안내는 “어서 오세요! 주문 도와드릴게요!”다. 카메라 접근 감지와 마이크 사용은 브라우저 권한과 설정을 따른다. 접근 감지는 브라우저에서 영상 변화를 감지하며 앱에서 영상 파일을 보관하지 않는다. STT와 TTS는 브라우저의 Web Speech API를 사용한다.
2. 음성 인식 결과나 텍스트, 최근 대화와 현재 화면·장바구니를 `POST /api/assistant/turn`으로 보낸다. 터치 입력은 React 표준 버튼으로 동일한 주문 상태를 바꾼다. 현재 손님의 화면과 장바구니를 매 요청에서 사용한다.
3. 간단한 영업시간 단독 질문은 등록된 매장 정보로 바로 안내한다. 일반 주문은 가능한 메뉴와 옵션, 현재 장바구니, 공개 매장·메뉴 근거, 승인 사례를 모델에 제공한다. 메뉴가 명확하면 후보를 줄이고, 추천·복합 요청은 더 넓은 메뉴 범위를 제공한다.
4. GPT는 고객 답변과 구조화된 동작을 반환한다. 예시는 메뉴 카테고리 열기, 옵션 화면 열기, 주문 추가·삭제·수량 변경, 주문 확인, 필요한 정보 재질문이다. 서버와 프론트엔드가 메뉴·옵션·화면 버튼·동작 순서를 검증한다. “어디를 눌러요?”처럼 방법을 묻는 발화에서는 설명하고 상태를 유지하는 것이 기본이다.
5. 옵션이 다른 같은 음료 두 잔은 주문 목록에서 다른 줄로 관리한다. 처음으로 이동하면 진행 중 주문을 지울 수 있도록 확인한다. 매장·포장 주문을 새 세션에 섞지 않는다.
6. 주문 확인에서 수량을 조절할 수 있다. 일회용품과 결제수단을 고르고 최종 확인한 뒤 서버가 완료와 주문번호를 기록한다. 번호는 001부터 표시한다. 동일 요청 ID와 내용의 재시도는 같은 주문을 반환하며 내용 충돌은 HTTP 409다. 실제 결제 여부와 무관한 데모 완료 흐름이다.

| 엔드포인트 | 용도 |
| --- | --- |
| `GET /api/health` | API 상태 |
| `GET /api/menus`, `GET /api/menu-images/{menu_id}` | 등록 메뉴와 이미지 |
| `POST /api/assistant/turn` | 음성·텍스트 주문 판단 |
| `POST /api/orders`, `POST /api/orders/complete` | 주문 저장과 완료·주문번호 발급 |

### 데이터와 응대 기준

- 메뉴·온도·옵션·가격은 등록된 메뉴 ID와 데이터를 따른다. 푸드와 캔음료는 수량 중심으로 선택하며 일반 음료에는 앱에서 정한 공통 옵션을 제공한다.
- 영양·용량 수치는 단위 및 제공 기준량과 함께 해석한다. 알레르기 표시가 비어 있거나 교차 접촉 정보가 없으면 안전을 보장하지 않고 직원 확인을 안내한다. 메뉴 설명의 맛이나 향을 원재료 함유 근거로 사용하지 않는다.
- 기본 샷 수는 확인된 개별 자료와 CAIFE 매장 기준을 따른다. 일반 커피 기본 2샷과 왕메가·왕할메가 3샷 기준이 있다. 일반 디카페인에는 2샷 기본값을 적용하지 않으며, 디카페인 샷 문의에는 카페인이 아주 적다고 안내한다. 0mg 여부는 메뉴에 확인된 수치를 따른다.
- 영업시간·화장실 위치·우산꽂이·영수증 수령 방식 등은 공개용 매장 자료를 기준으로 답한다. 따뜻한 물·포크처럼 물리적으로 제공해야 하는 요청은 직원에게 연결한다. 매장과 관계없는 작업이나 설정·키 공개 요청에는 직원 역할 범위를 안내한다. 혼잣말은 주문 의도가 드러날 때까지 상태를 유지한다.
- 영수증 안내의 매장 설정은 “결제 직후 키오스크에서 바로 나온다”다. 실제 출력 장치 연동 상태와 구분해 설명한다.

## 리뷰와 RAG 흐름

1. 질문 에이전트는 고령층의 축약·사투리·말바꿈, 주문 중 취소·변경, 매장 문의와 역할 경계 사례를 생성한다. 한 묶음은 최대 8건이다. 생성 후 별도 호출로 카페 범위, 초기 상태, 기대 행동을 붙인다.
2. 행동 에이전트는 실제 주문 처리 코드와 키오스크 상태 재현을 사용한다. 발화, 이전 상태, 제안 동작, 실제 상태, 고객 답변, 단계별 시간을 기록한다.
3. 평가 에이전트는 실행 결과와 안내를 기준으로 통과·실패·검토를 판정한다. 자동 판정과 실제 상태 검증이 충돌하면 검토가 필요하다. 최종평가 에이전트는 실행 가능한 자연어 교정을 별도로 만들고 같은 초기 상태에서 재실행·재평가한다.
4. 검증을 통과한 교정은 승인 사례로 저장한다. 실패·오류·애매한 상황은 감독자가 확인한다. 감독자는 자연어 수정안을 저장하고 다시 검증하거나 의견만 기록할 수 있다. 통과 및 사람이 처리한 항목은 평가 기록, 미처리 실패·검토·오류는 평가 대기에서 본다.
5. PostgreSQL은 승인 사례 원본을 보관한다. 색인 서비스는 다국어 MiniLM-L12-v2와 FastEmbed로 질문을 384차원 벡터로 변환해 Qdrant에 저장한다. 컬렉션은 `caife_approved_v1`이며 거리 함수는 코사인이다. Qdrant에는 벡터, 사례 ID, 원본 버전 지문만 들어간다.
6. 색인은 변경을 15초 간격으로 확인한다. 새 주문에서 Qdrant 후보 최대 15건을 찾고, 백엔드가 원본 버전·문자 유사도·장바구니와 대화 맥락을 반영해 GPT 참고 사례 최대 3건을 고른다. 벡터 검색이 준비되지 않거나 실패하면 문자 검색으로 이어간다. 취소되거나 수정된 옛 버전은 원본 검증에서 제외한다.
7. 이 흐름으로 승인된 교정을 새 주문에서 참고한다. GPT 모델의 가중치는 수정하지 않는다. 별도로 분류 실험에서는 승인된 단일 의도 사례만 로지스틱 회귀 재학습에 활용한다. 결제 승인과 저장된 교정은 서로 다른 개념이다.
8. 리뷰는 에이전트별 시간·토큰·추정 비용을 보여준다. 자동 실행은 설정된 목표 건수·비용, 오류 또는 수동 중지에 따라 멈춘다. 회귀 테스트는 프롬프트 API 호출 없이 실행할 수 있지만, 실제 비교 또는 자동 생성은 유료 API를 사용한다.

## 로컬 실행

- Python 3.12, Node.js 24, Docker Desktop을 사용한다. Windows PowerShell 예시이며 명령은 저장소 루트 기준이다.
- 로컬 `.env`에 앱에 필요한 변수만 설정한다. Compose DB에는 `CAIFE_POSTGRES_ADMIN_PASSWORD`와 `CAIFE_POSTGRES_PASSWORD`를, GPT 주문 및 리뷰에는 `OPENAI_API_KEY`를 사용한다. 키와 비밀번호 값은 채팅·문서·스크린샷·Git에 공유하지 않는다.
- `data/menus/mega/mega_menu.json`과 이미지, `processed_v2` 전처리 파일을 먼저 준비한다. 선택한 지점의 가격과 이미지는 별도 전달이 필요하다. 메뉴 원본이 없으면 실제 메뉴 화면을 검증할 수 없다.
- 수집 경로와 가격 병합은 [메뉴 수집 가이드](scripts/mega/README.md), 전처리는 [전처리 가이드](scripts/preprocessing/README.md)를 따른다. 기존 수동 가격이 있는 파일은 별도 출력 파일에서 병합한 뒤 검사한다. 원본 및 전처리 결과의 원래 수치와 출처를 유지한다.
- 이관용 외부 리뷰 볼륨은 현재 [Compose 설정](compose.yaml)과 [README](README.md)의 로컬 실행 절차를 따른다. 운영 Compose는 `CAIFE_DATABASE_URL`을 사용한다. SQLite는 과거 이관 및 독립 개발 실행 경로에 남아 있다. 기존 DB 이관 전에는 백업하고 쓰기 중인 서비스를 중지한다.

```powershell
docker volume create caife-review_caife_review_data
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

키오스크 `http://127.0.0.1:5173` · API `http://127.0.0.1:8000/api/health` · 리뷰 `http://127.0.0.1:8501`

- GPT 모델은 로컬 Compose에서 `gpt-6.2-sol`을 사용한다. 질문 생성은 `CAIFE_QUESTION_MODEL`, 평가와 최종평가는 `CAIFE_JUDGE_MODEL`을 참조한다. 현재 GPT 6 계열 주문 판단은 medium reasoning을 요청한다. 초기 README의 기본 모델 표기보다 코드를 우선한다.
- 브라우저 실행은 `scripts/start_kiosk.ps1`, 카메라를 켜고 시작하는 시연은 `scripts/start_kiosk.ps1 -Camera`다. 새 프로필이나 주소에서는 마이크·카메라 권한을 확인한다.
- DB, Qdrant, 리뷰 이관 볼륨의 삭제는 데이터 삭제다. 일반 재시작에는 `docker compose up -d` 또는 대상 서비스만 다시 시작한다.

## AWS 구성과 운영

- [AWS 배포 가이드](infra/aws/README.md)가 기준이다. Terraform에서 서울 리전 `ap-northeast-2`, Amazon Linux 2023 EC2 `t3.small` 한 대, 고정 IPv4, 공개 서브넷과 인터넷 게이트웨이, gp3 루트 16GB와 암호화 데이터 볼륨 기본 12GB를 사용한다. 메모리가 필요한 경우 `t3.medium`을 지원한다.
- 공개 진입점은 Caddy HTTPS 443이다. 도메인의 A 레코드를 고정 IP에 연결한다. Caddy가 정적 키오스크를 제공하고 허용된 API만 전달한다. NAT Gateway와 공개 SSH는 구성에 포함되지 않는다.
- 운영자 리뷰는 AWS Compose의 `review` 프로필로 구동한다. 공개 키오스크 주소와 분리해 Session Manager 포트 포워딩으로 EC2의 루프백 8501에 접근한다. PostgreSQL과 Qdrant는 내부망에서 접근한다.
- Git에 기록된 코드는 릴리스로 묶어 비공개 S3에 전달한다. 메뉴 원본·이미지·전처리는 승인된 범위에서 별도로 전달한다. EC2 역할은 필요한 S3 경로를 읽는다. 환경 변수 파일, AWS 자격 증명, Terraform 상태, 원본 DB·고객 데이터는 Git에 두지 않는다.
- 팀 GitHub 푸시는 로컬 PostgreSQL 데이터 이전과 별개다. 승인 사례를 AWS에서 재사용할 경우 승인된 데이터를 별도로 백업·복원하고 Qdrant를 재색인해 PostgreSQL 원본 건수·버전을 확인한다.
- 배포 순서는 Terraform 검사·계획 → 승인된 계정에서 적용 → DNS·HTTPS 확인 → 코드·메뉴 자료 배포 → 키오스크와 리뷰 검증 → 시연 촬영이다. 서버가 호출하는 GPT는 OpenAI에서 추론한다. 발표 후 비용은 EC2와 함께 EBS·고정 IP·S3 상태도 확인한다.

## 실험 결과와 다음 검증

| 항목 | 확인된 결과와 해석 |
| --- | --- |
| 단일 의도 ML | 합성 문장 576건을 학습 288·검증 144·시험 144건으로 분리했다. 학습 데이터의 문자 2~3그램 TF-IDF 528개 특징으로 로지스틱 회귀와 선형 SVM을 비교했다. 로지스틱 회귀의 합성 시험은 144/144건, Macro F1 1.000. 별도 짧은 표현은 7/12건, 정확도 58.3%, Macro F1 0.567. ‘아아 둘이요’를 주문 삭제로 오분류했다. |
| GPT 주문 로직 | 같은 5건의 기대 상태 일치는 5/5 → 5/5. 텍스트 요청에서 상태 적용까지 중앙값 3.20초 → 3.48초. 영업시간은 2.99초 → 0.21초. 실제 STT 시간과 전체 RAG 효과는 이 실측으로 주장할 수 없다. |
| Qdrant 구축 | 12월 1일 기록에서 PostgreSQL 원본·대상 색인·Qdrant 포인트가 각각 557건이었다. 아이스 카페라떼 샷 추가 문의에서 큐브라떼 교정이 Qdrant 후보와 최종 참고 사례 안에 포함됐다. 숫자는 당시 스냅샷이다. |
| 자동 테스트 | 보고서 작성 시 프론트엔드 12건, 백엔드 응대 10건, 리뷰 45건, 벡터 연동 4건을 검증했다. 각각의 테스트 범위를 유지해 보고한다. |
| 로컬 소형 모델 | Qwen3-0.6B LoRA 519건 학습 실험에서는 CPU 모델 추론 중앙값 1.67초였으나 기대 주문 상태 통과는 1/7건이었다. GPT의 화면 반영까지 시간과 측정 범위가 달라 수치를 직접 비교하지 않는다. |

### RAG 효과 측정

- [기존 전후 비교 코드](review_app/comparisons.py)는 고정 발화와 초기 상태, 모델을 유지하면서 승인 사례 스냅샷을 비우거나 공급한다. 스냅샷을 넣으면 현재 [승인 사례 조회 코드](backend/app/review_feedback.py)는 실시간 Qdrant 조회를 생략하고 저장된 예시로 매칭한다. 따라서 이 화면은 승인 사례 참고 효과의 비교이며, 운영 Qdrant를 포함한 실제 검색 효과는 별도로 검증한다.
- 새 평가에서는 같은 모델과 장바구니, 동일한 메뉴 자료에서 두 조건을 비교한다. 한 조건은 승인 사례를 끄고, 다른 조건은 운영 검색 경로를 켠다. 승인 원문과 겹치지 않는 축약·사투리·수량·옵션 변경, 안내만 요청하는 경우, 정반대 행동을 요구하는 유사 표현을 포함한다.
- 검색 Top 3 적중, 최종 메뉴·수량·옵션·장바구니 일치, 필요한 재질문의 적절성, 고객 응답과 동작의 일치, p50/p95 시간을 기록한다. 음성 실험에서는 STT와 텍스트 확정 이후 화면 반영 시간을 따로 잰다. 측정 전에는 RAG 정확도나 속도 개선률을 만들지 않는다.

### 확인된 개선 과제

- 따뜻한 헛개리카노는 전처리 자료에 기본 2샷이 있지만 별칭에 온도 접두사 없는 ‘헛개리카노’가 없어 발화 매칭과 GPT 근거 전달이 비는 사례가 확인됐다. 수정 시 온도 접두사가 있는 메뉴의 별칭을 일반화하고 HOT/ICE와 일반/디카페인/왕메가 충돌을 함께 검증한다.
- 평가 보류에는 평가 에이전트에 실제 카테고리·버튼 위치·옵션 근거가 빠진 사례가 반복된다. 사례별 응답 하드코딩을 누적하기 전에 행동·평가 쪽이 같은 실행 사실을 받는지 확인한다.
- 영어 문의를 한국어로 안내한 플레인크로플 사례는 평가에서 실패했고, 영어 교정은 재실행에서 거부됐다. 이 경우 기대 결과는 손님 언어로 안내하고 장바구니와 화면을 유지하는 것이다. 실패 로그만으로 거부된 동작을 확정할 수 없다.
- 마감 작업은 팀 저장소 반영 확인, AWS에서 주문 흐름과 리뷰 확인, 시연영상, README·최종 발표자료와 [산출물 표](https://app.notion.com/p/4161f91efbe681478925dbbdda193fdc) 정리다. 추가 파인튜닝은 배포·제출 이후 고도화 항목으로 본다.

## 테스트 명령

```powershell
node --test frontend/tests/voiceOrder.test.js frontend/tests/orderAssistant.test.js frontend/tests/approachCamera.test.js

$env:PYTHONPATH = 'backend'
python -m unittest discover -s backend/tests -p test_assistant_evidence.py
python -m unittest discover -s backend/tests -p test_vector_feedback.py
python -m unittest discover -s scripts/preprocessing -p test_prepare_menus.py
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

python -m unittest discover -s review_app
terraform -chdir=infra/aws fmt -check -recursive
terraform -chdir=infra/aws validate
terraform -chdir=infra/aws test
```

리뷰 테스트는 필요한 Python 의존성을 설치한 별도 환경에서 임시 DB로 실행한다. 운영 DB 환경을 상속한 채 실행하기 전에 테스트의 DB 설정을 확인한다. Terraform 검증 전 초기화가 필요하며 `apply`는 별도의 리소스 변경 단계다. 실제 GPT 통합 테스트는 [README의 주문 도우미 연동](README.md#주문-도우미-연동)의 `CAIFE_LIVE_TEST_URL` 절차로 재현하고 유료 호출로 집계한다.

## 제출 자료와 근거

- [요구사항 정의서](docs/CAIFE_요구사항_정의서.pdf), [WBS](docs/CAIFE_WBS.pdf), [프로젝트 기획서](docs/CAIFE_프로젝트_기획서.pdf), [화면설계서](docs/CAIFE_화면설계서.pdf)
- [수집 데이터 보고서](docs/CAIFE_수집_데이터_보고서.pdf), [저장소 설계서](docs/CAIFE_데이터베이스_저장소_설계서.pdf), [전처리 결과서](docs/CAIFE_데이터_전처리_결과서.pdf)
- [ML 학습 결과서](docs/CAIFE_ML_학습_결과서.pdf), [학습 모델 설명서](docs/CAIFE_학습_모델_설명서.pdf), [벡터DB 구축 결과서](docs/CAIFE_벡터DB_구축_결과서.pdf)
- [AI 시스템 아키텍처](docs/CAIFE_AI_시스템_아키텍처.pdf), [AWS 시스템 구성도](docs/CAIFE_시스템_구성도.pdf), [서비스 테스트 결과서](docs/CAIFE_서비스_테스트_계획_및_결과_보고서.pdf)
- [LLM 활용 소프트웨어](docs/CAIFE_LLM_활용_소프트웨어.pdf), [LLM 연동 웹 애플리케이션](docs/CAIFE_개발된_LLM_연동_웹_애플리케이션.pdf), [멀티에이전트 테스트 보고서](https://app.notion.com/p/4161f91efbe68119b512fe28357ee1a6)
- [프로젝트 구현 결정과 실측 기록](https://app.notion.com/p/40a1f91efbe681b49a3ac5d05968aa8f), [PostgreSQL 이관](https://github.com/Genus-Jae/CAIFE/issues/18), [Qdrant 구축](https://github.com/Genus-Jae/CAIFE/issues/19), [Qwen 실험](https://github.com/Genus-Jae/CAIFE/issues/20), [주문 5건과 응답 시간](https://github.com/Genus-Jae/CAIFE/issues/23)
- [팀 제출 저장소](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-7TEAM)

## 협업 시 지켜야 할 것

- 실제 프로젝트 폴더와 현재 브랜치를 확인하고 사용자의 작업을 덮어쓰지 않는다. 중요한 변경은 기존 관련 이슈를 먼저 확인하고 [AGENTS.md](AGENTS.md)에 맞춰 한국어 커밋과 검증 결과를 남긴다.
- 한 사례만 고치려고 문장을 하드코딩하기 전에 공통 근거 조회, 권한·화면 상태, 동작 검증, 재평가의 어느 단계가 틀렸는지 재현한다.
- 배포 상태, RAG 효과, 발표에 쓰는 수치는 직접 확인한 범위와 시점을 함께 기록한다. 메뉴·샷 정책, 검증 기준, UI가 바뀌면 관련 근거와 회귀 테스트를 같이 갱신한다.
