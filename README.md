# CAIFE

**고령층과 디지털 취약계층을 위한 AI 음성 주문 카페 키오스크**

작은 글씨와 복잡한 화면 때문에 키오스크 앞에서 망설이는 손님이 "아아 두 잔 주세요"처럼 평소 말투로 주문할 수 있도록 돕는 웹 키오스크입니다. 음성과 큰 버튼 화면이 같은 주문 상태를 공유하고, GPT가 발화를 해석해 메뉴 담기·옵션 선택·수량 변경 같은 화면 동작을 대신 수행합니다. 운영자는 별도의 리뷰 화면에서 멀티에이전트 자동 평가 결과를 확인하고, 검증된 응대 사례는 RAG로 다음 주문에 바로 반영됩니다.

> SK네트웍스 Family AI 캠프 34기 최종 프로젝트 7팀 · [팀 제출 저장소](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-7TEAM)

## 주요 기능

| 구분 | 내용 |
| --- | --- |
| 음성·터치 주문 | 브라우저 Web Speech API(STT·TTS)로 듣고 말합니다. 음성과 터치가 같은 장바구니를 바꾸며, 큰 글씨·천천히 듣기 모드를 제공합니다. |
| GPT 주문 판단 | 메뉴·옵션, 현재 화면과 장바구니, 매장 정보, 승인 사례를 근거로 고객 답변과 구조화된 동작(메뉴 열기, 담기·삭제·수량 변경, 재질문 등)을 생성합니다. 서버와 프론트엔드가 메뉴 ID·옵션·동작 순서를 다시 검증합니다. |
| 접근 감지 | 카메라 영상 변화를 브라우저 안에서만 감지해 먼저 인사합니다. 영상은 저장하거나 전송하지 않습니다. |
| 주문 완료 | 매장/포장, 일회용품, 결제수단을 고르고 서버가 주문을 저장해 번호(001부터)를 발급합니다. 같은 요청의 재시도는 같은 주문을 돌려주고, 내용이 다르면 HTTP 409입니다. |
| 멀티에이전트 리뷰 | 질문 생성 → 행동 실행 → 평가 → 최종평가 교정 → 같은 초기 상태로 재검증 → 자동 승인 또는 감독자 검토. 에이전트별 시간·토큰·추정 비용을 기록합니다. |
| RAG 학습 루프 | 승인된 응대 사례를 PostgreSQL에 저장하고 Qdrant 벡터 검색으로 새 주문에 참고 사례를 최대 3건 제공합니다. 모델 가중치를 바꾸지 않고도 교정 내용이 즉시 반영됩니다. |
| RAG 성장 곡선 | 리뷰 화면의 'RAG 곡선' 탭에서 승인 사례 수에 따른 검색 품질과 응대 정확도 변화를 확인합니다. 승인 사례 100건마다 고정 발화로 자동 평가하며, 추론 강도·참고 사례 수 조건별 속도와 정확도도 비교할 수 있습니다. |

## 시스템 구성

```mermaid
flowchart LR
  U[손님] -->|음성·터치| K[키오스크<br/>React·TS·Vite]
  K -->|/api/assistant/turn| B[FastAPI 백엔드]
  B -->|Responses API| G[GPT 6.2-sol]
  B --> P[(PostgreSQL<br/>주문·리뷰·승인 원본)]
  B -->|후보 검색| V[vector-index<br/>MiniLM 384차원]
  V --> Q[(Qdrant<br/>caife_approved_v2)]
  V -. 15초마다 변경 반영 .-> P
  R[리뷰 앱<br/>멀티에이전트] --> B
  R --> P
  O[운영자] --> R
```

- **주문 판단**: 메뉴가 명확하면 후보를 좁히고, 추천·복합 요청은 넓은 메뉴 범위를 전달합니다. 영업시간 같은 단순 문의는 GPT 없이 매장 자료로 바로 답합니다.
- **승인 사례 검색**: Qdrant에서 후보 최대 15건을 찾고, 백엔드가 원본 버전·문자 유사도·장바구니와 대화 맥락으로 최대 3건을 고릅니다. 벡터 검색이 준비되지 않으면 문자 검색으로 이어가며, 취소·수정된 옛 버전은 원본 검증에서 제외합니다.
- **분류 모델**: 문자 TF-IDF + 로지스틱 회귀 단일 의도 모델은 비교 실험과 리뷰의 재학습에 사용합니다. 실시간 복합 주문 판단은 GPT가 담당합니다.

## 기술 스택

| 영역 | 사용 기술 |
| --- | --- |
| 프론트엔드 | React, TypeScript, Vite, Web Speech API |
| 백엔드 | Python 3.12, FastAPI, SQLAlchemy, Alembic |
| AI | OpenAI Responses API(GPT 6.2-sol), scikit-learn, FastEmbed(paraphrase-multilingual-MiniLM-L12-v2) |
| 데이터 | PostgreSQL, Qdrant |
| 인프라 | Docker Compose, Terraform, AWS EC2·S3·Budgets, Caddy(HTTPS) |

## 실험 결과

수치는 측정 시점의 스냅샷이며 범위를 넘어서 해석하지 않습니다.

| 항목 | 결과 |
| --- | --- |
| 단일 의도 ML | 합성 문장 576건(학습 288·검증 144·시험 144). 로지스틱 회귀의 합성 시험 144/144, Macro F1 1.000. 별도 짧은 표현 12건에서는 7/12(정확도 58.3%, Macro F1 0.567)로, 실제 축약 표현에는 한계가 있어 GPT 판단을 채택했습니다. |
| GPT 주문 로직 | 같은 5건에서 기대 상태 일치 5/5 → 5/5. 텍스트 요청부터 상태 적용까지 중앙값 3.20초 → 3.48초, 영업시간 문의 2.99초 → 0.21초. |
| Qdrant 구축 | 12월 1일 기준 PostgreSQL 원본·색인 대상·Qdrant 포인트 각 557건. 아이스 카페라떼 샷 추가 문의에서 관련 교정 사례가 최종 참고 사례에 포함됨을 확인했습니다. |
| RAG 검색 품질 곡선 | 승인 사례 559건 중 의도 라벨이 있는 평가 질문 60건으로, 참고 가능한 승인 사례 수를 늘려 가며 검색 Hit@3·MRR을 쟀습니다(5회 평균, GPT 호출 없음). 아래 표 참고. |
| 로컬 소형 모델 | Qwen3-0.6B LoRA(519건 학습)는 CPU 추론 중앙값 1.67초였지만 기대 주문 상태 통과 1/7건이라 운영에서 제외했습니다. |
| 자동 테스트 | 프론트엔드 12건, 백엔드 응대 10건, 리뷰 45건, 벡터 연동 4건. |

**RAG 검색 품질 곡선** (승인 사례 수별, 평가 질문 60건 × 5회 평균)

| 승인 사례 수 | 벡터+문자 Hit@3 | 벡터+문자 MRR | 문자 검색만 Hit@3 |
| ---: | ---: | ---: | ---: |
| 100 | 74.3% | 0.677 | 59.7% |
| 200 | 84.7% | 0.768 | 75.3% |
| 300 | 87.3% | 0.797 | 81.3% |
| 400 | 89.0% | 0.807 | 81.0% |
| 499 | 89.0% | 0.802 | 82.7% |

승인 사례가 쌓일수록 검색 적중률이 오르다가 400건부터 평평해집니다. 모든 구간에서 벡터 검색을 함께 쓴 쪽이 문자 검색만 쓴 쪽보다 높습니다.

이후 일부 사례가 거의 모든 질문에 가깝게 뜨는 허브 현상을 막기 위해 **근거 없는 사례 차단**을 운영 검색에 적용했습니다([이슈 #25](https://github.com/Genus-Jae/CAIFE/issues/25)). 499건 기준 Hit@3는 89.0% → 85.3%, MRR은 0.802 → 0.777로 조금 낮아졌지만, GPT가 받는 참고 사례가 깨끗해졌습니다. 예를 들어 '글씨 크게' 질문의 참고 사례가 엉뚱한 3건에서 맞는 3건으로 바뀌었고, 맞는 사례가 없으면 참고 사례를 넣지 않습니다.

## 빠른 시작 (Docker)

Python 3.12, Node.js 24, Docker Desktop 기준이며 명령은 저장소 루트의 Windows PowerShell 예시입니다.

1. 프로젝트 루트의 `.env`에 다음 값을 설정합니다. 값은 Git·문서·스크린샷에 공유하지 않습니다.
   - `CAIFE_POSTGRES_ADMIN_PASSWORD`, `CAIFE_POSTGRES_PASSWORD`: 서로 다른 무작위 값
   - `OPENAI_API_KEY`: GPT 주문과 리뷰에 사용
2. 메뉴 데이터 `data/menus/mega/mega_menu.json`, 이미지, `processed_v2` 전처리 파일을 준비합니다. 수집 데이터는 Git에 포함하지 않습니다. 준비 방법은 [메뉴 수집 가이드](scripts/mega/README.md)와 [전처리 가이드](scripts/preprocessing/README.md)를 참고하세요.
3. 실행합니다.

```powershell
docker volume create caife-review_caife_review_data
docker compose up -d --build
docker compose ps
```

| 화면 | 주소 |
| --- | --- |
| 키오스크 | http://127.0.0.1:5173 |
| API 상태 / 문서 | http://127.0.0.1:8000/api/health · http://127.0.0.1:8000/docs |
| 운영자 리뷰 | http://127.0.0.1:8501 |

- 시연용 키오스크 창: `.\scripts\start_kiosk.ps1` (카메라 접근 감지까지 켜려면 `-Camera`). 처음 한 번 마이크·카메라 권한을 허용합니다.
- 모델은 Compose 환경 변수 `CAIFE_OPENAI_ORDER_MODEL`, `CAIFE_QUESTION_MODEL`, `CAIFE_JUDGE_MODEL`로 바꿀 수 있습니다(기본 `gpt-6.2-sol`).
- `docker compose down`은 데이터 볼륨을 보존합니다. DB·Qdrant 볼륨 삭제는 데이터 삭제이므로 주의하세요.

### 주요 API

| 엔드포인트 | 용도 |
| --- | --- |
| `GET /api/health` | API 상태 |
| `GET /api/menus`, `GET /api/menu-images/{menu_id}` | 등록 메뉴와 이미지 |
| `POST /api/assistant/turn` | 음성·텍스트 주문 판단 |
| `POST /api/orders`, `POST /api/orders/complete` | 주문 저장, 완료와 주문번호 발급 |

## 테스트

```powershell
node --test frontend/tests/voiceOrder.test.js frontend/tests/orderAssistant.test.js frontend/tests/approachCamera.test.js

$env:PYTHONPATH = 'backend'
python -m unittest discover -s backend/tests -p test_assistant_evidence.py
python -m unittest discover -s backend/tests -p test_vector_feedback.py
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

python -m unittest discover -s review_app
terraform -chdir=infra/aws validate
terraform -chdir=infra/aws test
```

실제 GPT 연동 확인은 Docker 실행 후 `$env:CAIFE_LIVE_TEST_URL = 'http://127.0.0.1:5173'`을 설정하고 `node --test frontend/tests/orderAssistant.live.test.js`를 실행합니다(유료 GPT 요청 2회, 주문 저장·결제 없음).

## AWS 배포

[AWS 배포 가이드](infra/aws/README.md)에 Terraform 구성과 배포 절차를 정리했습니다.

- 서울 리전(`ap-northeast-2`) Amazon Linux 2023 EC2 한 대, 기본 `t3.medium`(PostgreSQL·Qdrant·임베딩을 함께 구동), 고정 IP, 암호화 데이터 볼륨
- Caddy가 HTTPS 443으로 키오스크와 허용된 API만 공개합니다. 공개 SSH와 NAT Gateway는 없습니다.
- 운영자 리뷰는 공개 주소와 분리해 Session Manager 포트 포워딩으로만 접근합니다.
- 코드는 비공개 S3 릴리스로 전달하고, `budget_alert_email`을 지정하면 월 예산(기본 20 USD) 초과 알림을 받습니다.

## 폴더 구조

```text
frontend/src     키오스크 화면 (order: 메뉴·장바구니, checkout: 주문 확인·완료, voice: STT·TTS·접근 감지)
backend/app      FastAPI (assistant_turn·openai_order: 주문 판단, review_feedback·vector_*: 승인 사례 검색, orders: 주문 저장)
backend/migrations  Alembic 스키마
review_app       멀티에이전트 리뷰 (질문 생성·실행·평가·교정, 자동 실행, 비용 집계, RAG 곡선)
scripts          메뉴 수집(mega), 전처리·의도 모델 학습(preprocessing), 키오스크 실행
models           단일 의도 분류 모델과 지표
infra/aws        Terraform, AWS Compose, Caddy, 배포 스크립트
docs             제출 산출물 PDF
```

## 한계와 향후 과제

- 실제 PG 결제, 카드 승인, POS·영수증 프린터 연동은 구현하지 않은 데모 흐름입니다.
- 음성 인식은 브라우저 Web Speech API에 의존하므로 브라우저와 네트워크 환경에 따라 품질이 달라집니다.
- RAG 성장 곡선은 검색 품질(Hit@3·MRR) 기준입니다. 400건 이후 정체됩니다. 허브 현상은 근거 없는 사례 차단으로 줄였지만 그만큼 적중률이 조금 낮아졌으며(Hit@3 85.3%), 임베딩 모델 교체로 적중률과 정확성을 함께 높이는 것이 다음 과제입니다.
- 참고 사례가 최종 주문 정확도와 응답 속도를 얼마나 바꾸는지는 평가 문항을 늘려 추가로 검증할 과제입니다.
- GPT API 호출 비용과 응답 지연이 있습니다. 추론 강도·참고 사례 수 조절과 소형 모델 파인튜닝은 제출 이후 고도화 항목입니다.

## 산출물

- 기획: [요구사항 정의서](docs/CAIFE_요구사항_정의서.pdf) · [WBS](docs/CAIFE_WBS.pdf) · [프로젝트 기획서](docs/CAIFE_프로젝트_기획서.pdf) · [화면설계서](docs/CAIFE_화면설계서.pdf)
- 데이터: [수집 데이터 보고서](docs/CAIFE_수집_데이터_보고서.pdf) · [저장소 설계서](docs/CAIFE_데이터베이스_저장소_설계서.pdf) · [전처리 결과서](docs/CAIFE_데이터_전처리_결과서.pdf)
- 모델: [ML 학습 결과서](docs/CAIFE_ML_학습_결과서.pdf) · [학습 모델 설명서](docs/CAIFE_학습_모델_설명서.pdf) · [벡터DB 구축 결과서](docs/CAIFE_벡터DB_구축_결과서.pdf)
- 시스템: [AI 시스템 아키텍처](docs/CAIFE_AI_시스템_아키텍처.pdf) · [AWS 시스템 구성도](docs/CAIFE_시스템_구성도.pdf) · [서비스 테스트 결과서](docs/CAIFE_서비스_테스트_계획_및_결과_보고서.pdf)
- LLM: [LLM 활용 소프트웨어](docs/CAIFE_LLM_활용_소프트웨어.pdf) · [LLM 연동 웹 애플리케이션](docs/CAIFE_개발된_LLM_연동_웹_애플리케이션.pdf)

## 데이터 출처

[메가MGC커피 공식 메뉴](https://www.mega-mgccoffee.com/menu/menu.php?category=1&menu_category1=1&menu_category2=1&page=1), [패스오더 고색산업단지점 메뉴](https://app.passorder.co.kr/normal/4d1abd73-c5bb-45d0-b787-ff341b9f84f9/menus). 가격과 이미지는 해당 자료의 이용 조건을 따르며 학습·시연 목적으로만 사용합니다. 공통 옵션과 금액은 CAIFE 초기 설정입니다.
