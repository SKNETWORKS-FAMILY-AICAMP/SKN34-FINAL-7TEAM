# CAIFE

**고령층과 디지털 취약계층을 위한 AI 음성 주문 카페 키오스크**

작은 글씨와 복잡한 화면 때문에 키오스크 앞에서 망설이는 손님이 "아아 두 잔 주세요"처럼 평소 말투로 주문할 수 있도록 돕는 웹 키오스크입니다. 음성과 큰 버튼 화면이 같은 주문 상태를 공유하고, GPT가 발화를 해석해 메뉴 담기·옵션 선택·수량 변경 같은 화면 동작을 대신 수행합니다. 운영자는 별도의 리뷰 화면에서 멀티에이전트 자동 평가 결과를 확인하고, 검증된 응대 사례는 RAG로 다음 주문에 바로 반영됩니다.

> SK네트웍스 Family AI 캠프 34기 최종 프로젝트 7팀 · [팀 제출 저장소](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-7TEAM)

| 구분 | 주소 |
| --- | --- |
| 키오스크 데모 | `<배포 URL>` (브라우저 로그인 사용자 `demo`) |
| 운영자 리뷰 | AWS Session Manager 포트 포워딩으로 접속 (공개 주소 없음) |

## 주요 기능

| 구분 | 내용 |
| --- | --- |
| 음성·터치 주문 | 브라우저 Web Speech API(STT·TTS)로 듣고 말합니다. 음성과 터치가 같은 장바구니를 바꾸며, 큰 글씨·천천히 듣기 모드를 제공합니다. |
| GPT 주문 판단 | 메뉴·옵션, 현재 화면과 장바구니, 매장 정보, 승인 사례를 근거로 고객 답변과 구조화된 동작(메뉴 열기, 담기·삭제·수량 변경, 재질문 등)을 생성합니다. 서버와 프론트엔드가 메뉴 ID·옵션·동작 순서를 다시 검증합니다. |
| 접근 감지 | 카메라 영상 변화를 브라우저 안에서만 감지해 먼저 인사합니다. 영상은 저장하거나 전송하지 않습니다. |
| 주문 완료 | 매장/포장, 일회용품, 결제수단을 고르고 서버가 주문을 저장해 번호를 발급합니다. 주문번호는 영업일마다 001부터 다시 시작합니다(매일 21시 마감 기준). |
| 멀티에이전트 리뷰 | 질문 생성 → 행동 실행 → 평가 → 최종평가 교정 → 같은 초기 상태로 재검증 → 자동 승인 또는 감독자 검토. 에이전트별 시간·토큰·추정 비용을 기록합니다. |
| RAG 학습 루프 | 승인된 응대 사례를 PostgreSQL에 저장하고 Qdrant 벡터 검색으로 새 주문에 참고 사례를 최대 3건 제공합니다. 모델 가중치를 바꾸지 않고도 교정 내용이 즉시 반영됩니다. |
| RAG 성장 곡선 | 리뷰 화면의 'RAG 곡선' 탭에서 질문 100건 묶음별 첫 판정 통과율, 응답 시간 중앙값, 검색 품질(Hit@3)을 한눈에 봅니다. |

## 화면

| 평가 대기와 응대 검토 | RAG 성장 곡선 |
| --- | --- |
| ![평가 대기 화면](docs/images/review_inbox.png) | ![RAG 곡선 탭](docs/images/review_rag_curve.png) |

## 서비스 구성

```mermaid
flowchart LR
  U[손님] -->|음성·터치| GW[HTTPS 게이트웨이<br/>Caddy + 정적 키오스크]
  GW -->|허용된 /api만| B[backend<br/>FastAPI]
  B -->|Responses API| G[GPT 6.2-sol]
  B --> P[(postgres<br/>주문·리뷰·승인 원본)]
  B -->|후보 검색| V[vector-index<br/>MiniLM 384차원]
  V --> Q[(qdrant<br/>승인 질문 벡터)]
  V -. 15초마다 변경 반영 .-> P
  O[운영자] -->|포트 포워딩| R[review<br/>멀티에이전트]
  R --> B
  R --> P
```

| 서비스 | 역할 |
| --- | --- |
| `postgres` | 주문·주문번호, 리뷰 실행 기록, 감독자 피드백, 승인 사례 원본 |
| `qdrant` | 승인 질문의 384차원 벡터와 사례 ID·버전만 보관(코사인 거리) |
| `vector-index` | 다국어 MiniLM-L12-v2(FastEmbed)로 승인 사례를 색인하고 검색 API 제공 |
| `backend` | 메뉴·주문 API, GPT 주문 판단, 승인 사례 선택. 시작할 때 Alembic 마이그레이션 실행 |
| `review` | 질문 생성·실행·평가·교정 에이전트와 운영자 화면(8501) |
| `gateway` (AWS) | Caddy가 HTTPS 443으로 정적 키오스크와 허용된 API만 공개하고 브라우저 로그인을 요구 |
| `frontend` (로컬) | Vite 개발 서버(5173) |

- **주문 판단**: 메뉴가 명확하면 후보를 좁히고, 추천·복합 요청은 넓은 메뉴 범위를 전달합니다. 영업시간 같은 단순 문의는 GPT 없이 매장 자료로 바로 답합니다.
- **승인 사례 검색**: Qdrant에서 후보 최대 15건을 찾고, 백엔드가 원본 버전·문자 유사도·장바구니와 대화 맥락으로 최대 3건을 고릅니다. 질문과 근거가 겹치지 않는 사례(어떤 질문에나 가깝게 뜨는 허브 사례)는 차단하고, 맞는 사례가 없으면 참고 사례를 넣지 않습니다. 벡터 검색이 준비되지 않으면 문자 검색으로 이어갑니다.
- **AWS**: 서울 리전(`ap-northeast-2`) EC2 `t3.medium` 한 대에 위 서비스를 Docker Compose로 띄우고 Terraform으로 구성합니다.

### AWS 배포 구성

```mermaid
flowchart TB
  subgraph Internet
    C[손님 브라우저]
    A[발표자 PC]
  end
  subgraph AWS["AWS 서울 리전 (ap-northeast-2) · Terraform"]
    subgraph VPC["VPC · 공개 서브넷 · 인터넷 게이트웨이"]
      subgraph EC2["EC2 t3.medium · Amazon Linux 2023 · 고정 IPv4"]
        GW[gateway<br/>Caddy HTTPS 443<br/>로그인 + 정적 키오스크]
        BE[backend]
        VI[vector-index]
        PG[(postgres)]
        QD[(qdrant)]
        RV[review<br/>127.0.0.1:8501]
      end
      EBS[(암호화 EBS<br/>DB·색인·모델 캐시)]
    end
    S3[(비공개 S3<br/>릴리스·메뉴 자료·DB 덤프)]
    SSM[Systems Manager<br/>Session Manager]
    BUD[AWS Budgets<br/>월 예산 알림]
  end
  C -->|HTTPS 443| GW
  GW -->|/api| BE
  BE --> PG
  BE --> VI --> QD
  RV --> BE
  PG --- EBS
  QD --- EBS
  EC2 -->|IAM 역할로 읽기| S3
  A -->|세션·포트 포워딩| SSM --> EC2
  BE -->|HTTPS| OAI[OpenAI API]
```

공개 포트는 HTTPS 443 하나이며, 공개 SSH와 NAT Gateway는 없습니다. 관리와 리뷰 접속은 Session Manager로만 합니다.

## 데이터베이스 (ERD)

PostgreSQL 한 DB에 주문과 리뷰 데이터를 함께 둡니다. 스키마는 Alembic 마이그레이션(`0001_orders`, `0002_review_postgres`, `0003_daily_order_numbers`)으로 관리하고, 테이블은 외래 키 없이 ID 값으로 이어집니다. 아래는 주요 테이블과 논리적 관계입니다.

```mermaid
erDiagram
  orders ||--o| order_numbers : "결제 완료 시 번호 발급"
  order_daily_counters ||--o{ order_numbers : "영업일별 카운터"
  kiosk_runs ||--o{ kiosk_runs : "parent (재실행·교정)"
  kiosk_runs ||--o| run_approvals : "승인 사례"
  kiosk_runs ||--o| triage_log : "감독자 처리 결과"
  kiosk_runs ||--o{ supervisor_reviews : "감독자 의견·정답"
  kiosk_runs ||--o{ review_gpt_usage : "에이전트별 토큰"
  review_gpt_usage ||--o| review_gpt_prices : "응답별 비용"
  auto_jobs ||--o{ auto_samples : "자동 실행 사례"
  auto_samples |o--|| kiosk_runs : "run_id"
  run_models |o--o{ run_approvals : "재학습 모델"

  orders {
    text request_id PK
    text payload "주문 내용 JSON"
    text result "검증된 영수증 JSON"
  }
  order_numbers {
    bigint number PK
    text request_id UK
    text business_date "영업일"
    int daily_number "손님에게 보이는 번호"
  }
  order_daily_counters {
    text business_date PK
    int last_number
  }
  kiosk_runs {
    text id PK
    text kind "실행 종류"
    text text "손님 발화"
    text status "통과·실패·검토·오류"
    text detail "상태·행동·답변·시간 JSON"
    text parent
    text created
  }
  run_approvals {
    text run_id PK
    text text
    text intent
    text kind
    text feedback "감독자 정답"
    text sample_key UK
    text example "RAG 참고 사례 JSON"
    bigint model_id
  }
  triage_log {
    text run_id PK
    text disposition "평가 완료·학습 제외 등"
    text note
  }
  supervisor_reviews {
    bigint id PK
    text run_id
    text decision
    text feedback
  }
  review_gpt_usage {
    text response_id PK
    text run_id
    text role "질문·행동·평가·최종평가"
    bigint total_tokens
  }
  review_gpt_prices {
    text response_id PK
    text model
    bigint nanodollars
  }
  auto_jobs {
    text id PK
    int target
    bigint budget
    text state
    bigint spent
  }
  auto_samples {
    text fingerprint PK
    text run_id UK
    text job_id
  }
  run_models {
    bigint id PK
    text report
    bytea artifact "의도 분류 모델"
  }
  paired_evaluations {
    text id PK "비교 실험, curve:* 곡선 점·조정 기록"
    text report
  }
```

- **Qdrant** `caife_approved_v2` 컬렉션에는 승인 질문 벡터(384차원)와 `run_approvals`의 사례 ID·버전 지문만 저장합니다. 원본은 항상 PostgreSQL에서 다시 확인합니다.
- **RAG 곡선** 점과 실험 조정 기록은 별도 테이블 없이 `paired_evaluations`에 `curve:<건수>`, `curve:retrieval`, `curve:events` ID로 저장합니다.
- 기존 질문 검수용 `reviews`, `review_history`와 SQLite 이관 기록 `caife_imports` 등 보조 테이블은 생략했습니다.

## 리뷰와 RAG 평가 구조

1. **질문 생성**: 질문 에이전트가 고령층의 축약·사투리·말바꿈, 주문 중 변경·취소, 매장 문의, 범위 밖 요청을 최대 8건씩 만들고, 별도 호출로 초기 장바구니와 기대 행동을 붙입니다.
2. **실행**: 행동 에이전트가 실제 주문 처리 코드와 키오스크 상태 재현으로 응대하고, 주문 전후 상태·고객 답변·단계별 시간을 기록합니다.
3. **평가와 교정**: 평가 에이전트가 통과·실패·검토를 판정합니다. 최종평가 에이전트가 교정안을 만들고 같은 초기 상태에서 다시 실행해 검증합니다.
4. **승인 사례 RAG**: 검증을 통과한 사례는 자동 승인되어 PostgreSQL에 저장되고 Qdrant에 색인되어, 다음 주문부터 GPT의 참고 사례로 쓰입니다.
5. **감독자 검토**: 실패·검토·오류는 평가 대기에 쌓입니다. 감독자는 자연어 정답을 저장하거나 실제 응대를 그대로 승인할 수 있고, 학습에 넣지 않을 사례는 '학습 제외'로 처리합니다.
6. **유사 사례 재평가**: 감독자 정답이 저장되면 평가 대기 중 문장이 비슷한 질문(최대 5건)을 그 정답을 참고해 자동으로 다시 실행·평가합니다. 사람이 고친 내용이 비슷한 실패 사례까지 바로 해결하는지 확인할 수 있습니다.
7. **성장 곡선**: 자동 실행 100건마다 첫 판정 통과율과 응답 시간을 갱신하고, 검색 품질(Hit@3)은 승인 사례 일부를 질문으로 떼어 두고 나머지를 쌓아 가며 계산합니다(GPT 호출 없음).

## RAG 평가 결과

| 지표 | 결과 |
| --- | --- |
| 첫 판정 통과율 | 새로 생성한 질문 1,400건(100건 묶음 14개). 초기 약 70%에서 최근 4묶음 평균 약 86%로 올랐습니다. |
| 응답 시간 | 행동 에이전트 응답 중앙값 약 2.4초로, 승인 사례가 늘어도 느려지지 않았습니다. |
| 검색 품질 | 승인 사례 1,097건을 참고할 때 Hit@3 93.1%(Wilson 95% 신뢰구간 약 88~96%), MRR 0.856. 평가 질문 150건 × 시드 3회 평균입니다. |

- 800~1,000건 구간의 통과율 하락은 품질 저하가 아니라, 이 구간부터 9개 유형을 고르게 섞은 **유형 균형 시험**을 투입했기 때문입니다. 일반 랜덤 질문보다 어려운 유형(외국어, 알레르기, 범위 밖 요청, 미등록 옵션 등)이 많아져 일시적으로 낮아졌고, 응대 기준을 보완한 뒤 다시 회복했습니다.
- 묶음마다 문제를 새로 만들기 때문에 한 묶음 값은 ±4%p 안팎으로 흔들립니다. 추세는 3~4묶음 평균으로 봅니다.

### 기타 실험

| 항목 | 결과 |
| --- | --- |
| 단일 의도 ML | 합성 문장 576건(학습 288·검증 144·시험 144). 로지스틱 회귀의 합성 시험 144/144, Macro F1 1.000. 별도 짧은 표현 12건에서는 7/12(정확도 58.3%)로, 실제 축약 표현에는 한계가 있어 GPT 판단을 채택했습니다. |
| GPT 주문 로직 | 같은 5건에서 기대 상태 일치 5/5. 영업시간 문의는 GPT를 거치지 않도록 바꿔 2.99초 → 0.21초. |
| 로컬 소형 모델 | Qwen3-0.6B LoRA(519건 학습)는 CPU 추론 중앙값 1.67초였지만 기대 주문 상태 통과 1/7건이라 운영에서 제외했습니다. |

## 기술 스택

| 영역 | 사용 기술 |
| --- | --- |
| 프론트엔드 | React, TypeScript, Vite, Web Speech API |
| 백엔드 | Python 3.12, FastAPI, SQLAlchemy, Alembic |
| AI | OpenAI Responses API(GPT 6.2-sol), scikit-learn, FastEmbed(paraphrase-multilingual-MiniLM-L12-v2) |
| 데이터 | PostgreSQL, Qdrant |
| 인프라 | Docker Compose, Terraform, AWS EC2·S3·Budgets·Systems Manager, Caddy(HTTPS) |

## 로컬 실행 (Docker)

Python 3.12, Node.js 24, Docker Desktop 기준이며 명령은 저장소 루트의 Windows PowerShell 예시입니다.

1. `.env.example`을 `.env`로 복사하고 값을 채웁니다. `.env`는 Git에서 제외됩니다.
   - `CAIFE_POSTGRES_ADMIN_PASSWORD`, `CAIFE_POSTGRES_PASSWORD`: 서로 다른 무작위 값
   - `OPENAI_API_KEY`: GPT 주문과 리뷰에 사용
2. 메뉴 데이터 `data/menus/mega/mega_menu.json`, 이미지, `processed_v2` 전처리 파일을 준비합니다. 준비 방법은 [메뉴 수집 가이드](scripts/mega/README.md)와 [전처리 가이드](scripts/preprocessing/README.md)를 참고하세요.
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

### 주문번호

결제 완료 시 서버가 영업일별 카운터를 원자적으로 올려 001부터 번호를 발급합니다. 마감 시각(기본 21시, 한국 시간) 이후 주문은 다음 영업일로 보고 다시 001부터 셉니다. `CAIFE_ORDER_RESET_HOUR`, `CAIFE_BUSINESS_UTC_OFFSET`으로 바꿀 수 있습니다. 같은 요청 ID의 재시도는 같은 번호를 돌려주고, 내용이 다르면 HTTP 409입니다.

## 테스트

```powershell
node --test frontend/tests/voiceOrder.test.js frontend/tests/orderAssistant.test.js frontend/tests/approachCamera.test.js

$env:PYTHONPATH = 'backend'
python -m unittest discover -s backend/tests
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

python -m unittest discover -s review_app
terraform -chdir=infra/aws validate
terraform -chdir=infra/aws test
```

실제 GPT 연동 확인은 Docker 실행 후 `$env:CAIFE_LIVE_TEST_URL = 'http://127.0.0.1:5173'`을 설정하고 `node --test frontend/tests/orderAssistant.live.test.js`를 실행합니다(유료 GPT 요청 2회, 주문 저장·결제 없음).

## AWS 배포

자세한 절차는 [AWS 배포 가이드](infra/aws/README.md)에 있습니다. 요약하면 다음과 같습니다.

1. **인프라 생성**: `infra/aws/terraform.tfvars.example`을 복사해 `demo_domain`(배포 주소로 쓸 도메인)과 필요하면 `budget_alert_email`을 넣고 `terraform plan` → `apply`. 서울 리전 EC2 `t3.medium`, 고정 IPv4, 암호화 EBS, 비공개 S3 버킷이 만들어집니다. 월 예산(기본 20달러)을 넘으면 이메일 알림이 옵니다.
2. **DNS 연결**: 도메인의 A 레코드를 `terraform output`의 `public_ipv4`에 연결하면 Caddy가 HTTPS 인증서를 자동 발급합니다.
3. **코드·메뉴 전달**: `git archive`로 묶은 소스와 메뉴 자료를 S3에 올립니다.
4. **서버 배포**: Session Manager로 EC2에 접속해 OpenAI 키와 데모 로그인 비밀번호 해시를 서버 파일에만 입력하고 `caife-deploy`를 실행합니다. 키와 비밀번호는 Git·Terraform·S3에 남기지 않습니다.
5. **확인**: `<배포 URL>`에서 로그인 후 음성 주문부터 주문 완료까지 확인합니다. 리뷰는 필요할 때만 `review` 프로필로 띄우고 포트 포워딩으로 접속합니다.

### DB 덤프와 복원

승인 사례와 평가 기록은 로컬 PostgreSQL에 있으므로 최초 배포 직후 한 번 서버로 옮깁니다. Qdrant는 옮기지 않고 `vector-index`가 승인 사례로 다시 만듭니다. 덤프 파일(`backups/`)은 Git에서 제외됩니다.

로컬 PC (`docker compose up` 실행 중):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\db\backup_pg.ps1
aws s3 cp backups\caife_<시각>.dump "s3://$bucket/backup/caife.dump" --region ap-northeast-2
```

서버 (`caife-deploy` 이후):

```bash
sudo -i
source /etc/caife/deploy.env
aws s3 cp "s3://$CAIFE_BUCKET/backup/caife.dump" /root/caife.dump --only-show-errors
bash /opt/caife/current/infra/aws/restore_pg.sh /root/caife.dump
rm -f /root/caife.dump
```

복원 스크립트는 쓰기 서비스를 잠시 멈추고 덤프를 덮어쓴 뒤 `kiosk_runs`, `run_approvals` 건수를 출력하고 백엔드와 색인 서비스를 다시 띄웁니다. 리뷰 화면에서 "검색 품질 다시 계산"을 누르면 Hit@3가 서버 기준으로 다시 계산됩니다.

## 폴더 구조

```text
CAIFE/
├── compose.yaml                 로컬 Docker Compose (postgres, qdrant, vector-index, backend, frontend, review)
├── .env.example                 환경 변수 예시 (.env는 Git 제외)
├── frontend/                    키오스크 (React·TypeScript·Vite)
│   ├── src/App.tsx              주문 상태와 동작 연결
│   ├── src/features/order/      메뉴·장바구니, GPT 동작 검증(orderAssistant.js), 음성 주문 해석
│   ├── src/features/checkout/   주문 확인·결제수단·완료
│   ├── src/features/voice/      STT·TTS, 카메라 접근 감지, 주문 안내
│   ├── src/ui/                  공통 버튼·대화상자·수량 조절
│   └── tests/                   node --test 단위·연동 테스트
├── backend/
│   ├── app/main.py              FastAPI 진입점
│   ├── app/assistant_turn.py    주문 요청 처리와 동작 검증
│   ├── app/openai_order.py      프롬프트·응답 스키마·GPT 호출
│   ├── app/assistant_evidence.py 메뉴·매장 근거 조회
│   ├── app/review_feedback.py   승인 사례 선택(허브 차단 포함)
│   ├── app/vector_index.py      vector-index 서비스(색인·검색·검색 품질 평가)
│   ├── app/vector_client.py     백엔드 → vector-index 호출
│   ├── app/rag_eval.py          Hit@3·MRR 검색 품질 계산
│   ├── app/menus.py, orders.py, order_storage.py  메뉴·주문·영업일 주문번호
│   ├── migrations/versions/     Alembic 0001~0003
│   └── tests/
├── review_app/                  멀티에이전트 리뷰 (FastAPI + 정적 화면)
│   ├── question_scenarios.py    질문 에이전트
│   ├── run_review.py            실행·평가·승인·유사 사례 재평가 API
│   ├── kiosk_replay.mjs         키오스크 상태 재현
│   ├── final_answer.py          최종평가 교정
│   ├── automatic.py, batch_meter.py  자동 실행과 비용 한도
│   ├── rag_curve.py             RAG 곡선(통과율·응답 시간·Hit@3)
│   ├── comparisons.py, holdout.py, run_training.py  전후 비교·의도 모델 재학습
│   └── static/runs.*            운영자 화면
├── scripts/
│   ├── mega/                    메가MGC커피 메뉴·이미지·가격 수집
│   ├── preprocessing/           메뉴 정규화·별칭, 합성 문장, 의도 모델 학습
│   ├── db/backup_pg.ps1         로컬 PostgreSQL 덤프
│   └── start_kiosk.ps1          시연용 키오스크 창
├── models/                      의도 분류 모델(intent_baseline)과 검색 실험 지표
├── infra/
│   ├── aws/                     Terraform, compose.aws.yaml, Caddy, deploy.sh, restore_pg.sh
│   └── postgres/init.sql        앱 DB 사용자 초기화
├── data/                        메뉴 원본·이미지·전처리 자료 (Git 제외)
└── docs/                        제출 산출물 PDF, README 이미지
```

## 한계와 향후 과제

- 실제 PG 결제, 카드 승인, POS·영수증 프린터 연동은 구현하지 않은 데모 흐름입니다.
- 음성 인식은 브라우저 Web Speech API에 의존하므로 브라우저와 마이크 환경에 따라 품질이 달라집니다.
- 첫 판정 통과율은 GPT 평가 에이전트의 판정이므로, 감독자 표본 검수로 판정 신뢰도를 함께 관리해야 합니다.
- 검색은 다국어 MiniLM 임베딩과 허브 사례 차단 규칙에 기대고 있어, 더 큰 임베딩 모델로 교체하는 것이 다음 개선 과제입니다.
- GPT API 호출 비용과 응답 지연이 있습니다. 소형 모델 파인튜닝은 제출 이후 고도화 항목입니다.
- EC2 한 대 구성이라 장애 시 서비스가 일시 중단될 수 있습니다.

## 산출물

- 기획: [요구사항 정의서](docs/CAIFE_요구사항_정의서.pdf) · [WBS](docs/CAIFE_WBS.pdf) · [프로젝트 기획서](docs/CAIFE_프로젝트_기획서.pdf) · [화면설계서](docs/CAIFE_화면설계서.pdf)
- 데이터: [수집 데이터 보고서](docs/CAIFE_수집_데이터_보고서.pdf) · [저장소 설계서](docs/CAIFE_데이터베이스_저장소_설계서.pdf) · [전처리 결과서](docs/CAIFE_데이터_전처리_결과서.pdf)
- 모델: [ML 학습 결과서](docs/CAIFE_ML_학습_결과서.pdf) · [학습 모델 설명서](docs/CAIFE_학습_모델_설명서.pdf) · [벡터DB 구축 결과서](docs/CAIFE_벡터DB_구축_결과서.pdf)
- 시스템: [AI 시스템 아키텍처](docs/CAIFE_AI_시스템_아키텍처.pdf) · [AWS 시스템 구성도](docs/CAIFE_시스템_구성도.pdf) · [서비스 테스트 결과서](docs/CAIFE_서비스_테스트_계획_및_결과_보고서.pdf)
- LLM: [LLM 활용 소프트웨어](docs/CAIFE_LLM_활용_소프트웨어.pdf) · [LLM 연동 웹 애플리케이션](docs/CAIFE_개발된_LLM_연동_웹_애플리케이션.pdf)

## 데이터 출처

[메가MGC커피 공식 메뉴](https://www.mega-mgccoffee.com/menu/menu.php?category=1&menu_category1=1&menu_category2=1&page=1), [패스오더 고색산업단지점 메뉴](https://app.passorder.co.kr/normal/4d1abd73-c5bb-45d0-b787-ff341b9f84f9/menus). 가격과 이미지는 해당 자료의 이용 조건을 따르며 학습·시연 목적으로만 사용합니다. 공통 옵션과 금액은 CAIFE 초기 설정입니다.
