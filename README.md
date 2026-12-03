# ☕ CAIFE

**고령층·디지털 취약계층을 위한 AI 음성 주문 카페 키오스크**

> "아아 두 잔이요." 한마디면 주문이 끝나는 키오스크

| 구분 | 주소 |
| --- | --- |
| 키오스크 데모 | `<배포 URL>` |
| 운영자 리뷰 | 서버 내부 전용 (AWS Session Manager 포트 포워딩) |

## 1. 개발자 소개

<table>
  <tr>
    <td align="center">
      <img src="https://github.com/Genus-Jae.png" alt="송승재 GitHub 프로필" width="100" height="100"/><br>
      <b>송승재</b><br>
      <a href="https://github.com/Genus-Jae">
        <img src="https://img.shields.io/badge/GitHub-Genus--Jae-181717?style=flat&logo=github"/>
      </a>
    </td>
    <td>
      1인 프로젝트<br>
      기획 · 데이터 수집/전처리 · ML · LLM 연동 · RAG · 멀티에이전트 평가 · 프론트엔드 · 백엔드 · AWS 배포
    </td>
  </tr>
</table>

## 2. 프로젝트 개요

### 📢 프로젝트 소개

CAIFE는 작은 글씨와 복잡한 메뉴 단계 때문에 키오스크 앞에서 망설이는 손님이 평소 말투 그대로 주문할 수 있도록 돕는 웹 키오스크입니다. 손님이 "아아 두 잔이요", "아까 그거 하나 빼 주세요"처럼 말하면 GPT가 현재 화면과 장바구니를 함께 보고 메뉴 담기, 옵션 선택, 수량 변경 같은 화면 동작을 대신 수행합니다. 음성과 큰 버튼은 같은 주문 상태를 공유하므로, 말로 하다가 손으로 눌러도 주문이 자연스럽게 이어집니다.

운영자는 별도의 리뷰 화면에서 AI 에이전트들이 스스로 만든 질문과 응대 결과를 평가하고, 사람이 고친 정답은 RAG를 통해 다음 주문부터 바로 반영됩니다.

### 🎯 기획 의도

- **배운 것을 한 서비스로 다시 써 보기**: 부트캠프에서 배운 데이터 수집·전처리, ML 분류, LLM 연동, 벡터DB와 RAG, 멀티에이전트, Docker와 AWS 배포를 하나의 서비스 안에서 처음부터 끝까지 직접 연결해 보는 복습 프로젝트로 기획했습니다.
- **기술이 필요한 사람에게 닿는 서비스**: 그 기술을 디지털 취약계층의 키오스크 주문 장벽을 낮추는 데 쓰고자 했습니다.

### 해결할 문제와 목표

| 해결할 문제 | 프로젝트 목표 |
| --- | --- |
| 작은 글씨, 여러 단계로 숨은 메뉴와 옵션 | 음성과 큰 버튼, 말 한마디로 메뉴·옵션·수량까지 처리 |
| 축약·사투리·말바꿈("아아 둘", "아까 그거 빼 줘") | 현재 화면과 장바구니를 함께 보고 판단하는 GPT 주문 |
| LLM이 틀리게 응대했을 때 고칠 방법 | 사람이 고친 정답이 모델 재학습 없이 다음 주문에 바로 반영되는 RAG 피드백 루프 |
| 정말 나아지고 있는지 증명하기 어려움 | 100건 묶음 첫 판정 통과율·응답 시간·검색 Hit@3 성장 곡선 |

## 3. 서비스에서 중요한 점

| 원칙 | 내용 |
| --- | --- |
| 취약계층 배려 응대 | 짧고 천천히 안내하고, 큰 글씨·천천히 듣기 모드를 제공합니다. "어디를 눌러요?"처럼 방법을 물으면 대신 누르지 않고 설명하며, 처음으로 돌아갈 때는 주문 삭제 여부를 먼저 확인합니다. |
| 말과 화면의 일치 | 말로 한 주문은 실제 장바구니와 화면 버튼에 똑같이 반영되고, 서버와 프론트엔드가 메뉴 ID·옵션·동작 순서를 다시 검증합니다. |
| 손님의 언어로 응답 | 영어로 물으면 영어로 안내합니다. |
| 근거 있는 안내만 | 알레르기·영양·샷 수는 등록 자료로만 답하고, 자료에 없으면 지어내지 않고 직원 확인을 안내합니다. |
| 범위 밖 요청 처리 | 기차표 예매나 설정 공개 같은 요청에는 정중히 역할 범위를 알리고, 따뜻한 물·포크처럼 실물이 필요한 요청은 직원에게 연결합니다. 반대로 디카페인 변경처럼 키오스크가 풀 수 있는 요청은 직원에게 넘기지 않습니다. |
| 사람이 고치면 바로 나아지는 구조 | 감독자가 저장한 정답과 검증된 교정은 승인 사례가 되어 다음 주문의 참고 사례로 즉시 쓰입니다. |
| 개인정보 배려 | 카메라 접근 감지는 브라우저 안에서만 영상 변화를 보고, 영상은 저장하거나 전송하지 않습니다. |

## 4. 기술 스택

| 영역 | 기술 |
| --- | --- |
| Frontend | ![React](https://img.shields.io/badge/React-61DAFB?style=flat&logo=react&logoColor=black) ![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat&logo=typescript&logoColor=white) ![Vite](https://img.shields.io/badge/Vite-646CFF?style=flat&logo=vite&logoColor=white) Web Speech API(STT·TTS) |
| Backend | ![Python](https://img.shields.io/badge/Python_3.12-3776AB?style=flat&logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white) SQLAlchemy · Alembic |
| AI | ![OpenAI](https://img.shields.io/badge/OpenAI_GPT_6.2--sol-412991?style=flat&logo=openai&logoColor=white) ![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?style=flat&logo=scikitlearn&logoColor=white) FastEmbed(paraphrase-multilingual-MiniLM-L12-v2) |
| Database | ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat&logo=postgresql&logoColor=white) ![Qdrant](https://img.shields.io/badge/Qdrant-DC244C?style=flat) |
| Infra | ![Docker](https://img.shields.io/badge/Docker_Compose-2496ED?style=flat&logo=docker&logoColor=white) ![Terraform](https://img.shields.io/badge/Terraform-844FBA?style=flat&logo=terraform&logoColor=white) ![AWS](https://img.shields.io/badge/AWS_EC2·S3·SSM·Budgets-232F3E?style=flat&logo=amazonwebservices&logoColor=white) ![Caddy](https://img.shields.io/badge/Caddy_HTTPS-1F88C0?style=flat&logo=caddy&logoColor=white) |

## 5. 주요 기능

| 기능 | 설명 |
| :---: | --- |
| 음성·터치 주문 | 말로 메뉴·옵션·수량을 고르고, 같은 주문을 큰 버튼으로도 이어서 수정 |
| GPT 주문 판단 | 메뉴·현재 화면·장바구니·매장 정보·승인 사례를 근거로 답변과 화면 동작 생성 |
| 접근 감지 인사 | 손님이 다가오면 먼저 인사하고 마이크를 켬 |
| 주문 완료 | 매장/포장, 일회용품, 결제수단 선택 후 주문번호 발급(영업일마다 001부터, 21시 마감 기준) |
| 멀티에이전트 리뷰 | 질문 생성 → 응대 실행 → 평가 → 교정·재검증 → 자동 승인 또는 감독자 검토 |
| RAG 성장 곡선 | 100건 묶음별 첫 판정 통과율, 응답 시간, 검색 Hit@3를 한 화면에서 확인 |

| 평가 대기와 응대 검토 | RAG 성장 곡선 |
| --- | --- |
| ![평가 대기 화면](docs/images/review_inbox.png) | ![RAG 곡선 탭](docs/images/review_rag_curve.png) |

## 6. 시스템 아키텍처

### 📌 서비스 구성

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

### 📌 AWS 배포 구성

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

## 7. ERD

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

## 8. 데이터 준비

| 구분 | 내용 |
| --- | --- |
| 메뉴 | 메가MGC커피 공식 메뉴(메뉴명·이미지·영양 정보)와 패스오더 지점 가격을 수집해 병합 |
| 매장 안내 | 영업시간·화장실·영수증 수령 방식 등 가상 매장의 공개용 안내 자료 |
| 전처리 | 메뉴 정규화, 별칭 사전("아아" → 아이스 아메리카노), 온도·옵션·기본 샷 수 정리 |
| 학습 데이터 | 단일 의도 분류용 합성 주문 문장 576건(학습 288·검증 144·시험 144) |
| 승인 사례 | 리뷰에서 검증된 응대 사례가 PostgreSQL에 쌓이고 Qdrant에 색인되어 RAG 참고 자료로 사용 |

자세한 내용은 [수집 데이터 보고서](docs/CAIFE_수집_데이터_보고서.pdf)와 [데이터 전처리 결과서](docs/CAIFE_데이터_전처리_결과서.pdf)에 정리했습니다.

## 9. AI 응대와 RAG 피드백 루프

```mermaid
flowchart LR
  Q[질문 에이전트<br/>손님 발화 8건씩 생성] --> A[행동 에이전트<br/>실제 키오스크 코드로 응대]
  A --> J[평가 에이전트<br/>통과·실패·검토]
  J -->|실패·검토| F[최종평가 에이전트<br/>교정 후 같은 상태로 재검증]
  J -->|통과| OK[승인 사례]
  F -->|검증 통과| OK
  F -->|해결 안 됨| H[감독자 검토]
  H -->|정답 저장| OK
  H -->|정답과 비슷한 대기 사례| S[유사 사례 최대 5건 자동 재평가]
  H -->|부적절한 사례| X[학습 제외]
  OK --> V[(Qdrant 색인)]
  V -->|참고 사례 최대 3건| A
```

1. **질문 에이전트**가 고령층의 축약·사투리·말바꿈, 주문 중 변경·취소, 매장 문의, 범위 밖 요청을 만들고 초기 장바구니와 기대 행동을 붙입니다.
2. **행동 에이전트**는 실제 주문 처리 코드와 키오스크 상태 재현으로 응대하고, 주문 전후 상태와 답변, 단계별 시간을 남깁니다.
3. **평가 에이전트**가 판정하고, 실패하면 **최종평가 에이전트**가 교정안을 만들어 같은 초기 상태에서 다시 실행해 검증합니다.
4. 검증을 통과한 사례는 **승인 사례**로 저장되어 Qdrant에 색인되고, 다음 주문부터 GPT에 참고 사례로 들어갑니다. 질문과 근거가 겹치지 않는 허브 사례는 걸러 내고, 맞는 사례가 없으면 넣지 않습니다.
5. 자동으로 풀리지 않은 사례는 **감독자**가 정답을 저장하거나, 실제 응대를 그대로 승인하거나, 학습 제외로 처리합니다. 정답을 저장하면 문장이 비슷한 대기 사례까지 자동으로 다시 평가합니다.

## 10. 프로젝트 진행 과정의 주요 기점

| 날짜 | 기점 | 의미 |
| --- | --- | --- |
| 10/30 ~ 11/09 | 키오스크 화면, 옵션 선택, 주문 확인·서버 저장 [`7174101`](https://github.com/Genus-Jae/CAIFE/commit/7174101) | 터치만으로도 끝까지 주문되는 기본 흐름 |
| 11/18 | 브라우저 음성 주문과 한국어 안내 연결 [`97270ba`](https://github.com/Genus-Jae/CAIFE/commit/97270ba) | 서비스의 핵심 경험 시작 |
| 11/19 | 주문 의도 분류 모델 학습 [`6392a1f`](https://github.com/Genus-Jae/CAIFE/commit/6392a1f) | 합성 시험은 100%였지만 짧은 실제 표현은 58.3%에 그쳐, 복합 주문은 **GPT 판단으로 방향을 정한 근거**가 됨 |
| 11/23 ~ 11/25 | 질문·행동·평가 멀티에이전트, GPT 6.2-sol로 통일 [`2041d2f`](https://github.com/Genus-Jae/CAIFE/commit/2041d2f) [`1770f12`](https://github.com/Genus-Jae/CAIFE/commit/1770f12) | 사람이 문항을 일일이 만들지 않아도 대량 평가 가능 |
| 11/25 ~ 11/27 | 최종평가 교정을 다음 주문과 키오스크 실행안으로 연결 [`c121822`](https://github.com/Genus-Jae/CAIFE/commit/c121822) [`acd7650`](https://github.com/Genus-Jae/CAIFE/commit/acd7650) | "틀린 응대를 고쳐서 다시 검증하고 반영"하는 루프 완성 |
| 11/30 | SQLite → PostgreSQL 전환, Qdrant 승인 사례 검색 [`9baca3f`](https://github.com/Genus-Jae/CAIFE/commit/9baca3f) [`edd1e88`](https://github.com/Genus-Jae/CAIFE/commit/edd1e88) | 운영형 저장소와 벡터 RAG 도입 |
| 12/01 | Qwen3-0.6B 소형 모델 실험 정리 [`5034e96`](https://github.com/Genus-Jae/CAIFE/commit/5034e96) | CPU 1.67초로 빠르지만 정확도 1/7 → 근거를 남기고 운영에서 제외 |
| 12/01 | 직원 안내 남발 수정 [`0a39a42`](https://github.com/Genus-Jae/CAIFE/commit/0a39a42) | 키오스크가 풀 수 있는 요청을 직원에게 넘기던 문제를 판정 기준까지 수정 |
| 12/01 ~ 12/02 | RAG 곡선 탭, 검색 정답 기준을 의도 라벨로 한정, 허브 사례 차단 [`2729121`](https://github.com/Genus-Jae/CAIFE/commit/2729121) [`d058628`](https://github.com/Genus-Jae/CAIFE/commit/d058628) [`039e128`](https://github.com/Genus-Jae/CAIFE/commit/039e128) | 부풀려졌던 검색 지표를 바로잡고 참고 사례 품질 개선 |
| 12/02 | 평가 기준 정비, 랜덤 묶음 곡선, 유사 사례 재평가 [`a590793`](https://github.com/Genus-Jae/CAIFE/commit/a590793) | 지표 설계 자체를 개선(아래 10-1) |
| 12/03 | 외국어·알레르기·범위 밖·미등록 옵션 응대 수정 [`fd60cca`](https://github.com/Genus-Jae/CAIFE/commit/fd60cca), 영업일 주문번호 [`fadea35`](https://github.com/Genus-Jae/CAIFE/commit/fadea35) | 9유형 균형 시험에서 드러난 약점 보완 |

### 10-1. RAG 평가지표 설계의 변화

RAG가 "정말 좋아지고 있는지"를 보여 주는 방법 자체를 세 번 바꿨습니다.

1. **고정 7문항 전후 비교**: 같은 문항으로 RAG 적용 전후를 비교했지만, 문항이 적고 승인 사례에 같은 문장이 들어가면 외운 것처럼 보여 성장 측정에는 맞지 않았습니다.
2. **새 질문 100건 랜덤 묶음**: 매 묶음마다 처음 보는 질문을 새로 만들어 첫 판정 통과율을 쟀습니다. 한 묶음 값은 ±4%p 안팎으로 흔들리므로, 직전 대비 2%p 이내 변화는 정체로 보고 3~4묶음 평균과 표준오차를 함께 보며 판단했습니다.
3. **9유형 균형 시험**: 랜덤 질문이 쉬운 주문에 치우치는 문제를 막기 위해 외국어 손님, 범위 밖 요청 등 9개 유형을 고르게 섞었습니다. 800~1,000건 구간의 통과율 하락은 이 시험을 투입했기 때문이며, 드러난 약점을 응대 기준과 학습 제외로 보완한 뒤 회복했습니다.

검색 품질은 승인 사례 일부를 질문으로 떼어 두고 나머지를 쌓아 가며 Hit@3·MRR을 계산하고, Wilson 95% 신뢰구간을 함께 표기합니다. 실험 조건을 바꾼 시점은 곡선 위에 조정 기록으로 표시해, 수치 변화가 시험 변경 때문인지 응대 개선 때문인지 구분할 수 있게 했습니다.

## 11. 성과

| 지표 | 결과 |
| --- | --- |
| 첫 판정 통과율 | 질문 1,400건(100건 묶음 14개) 기준, 초기 약 70% → 최근 4묶음 평균 약 86% |
| 응답 시간 | 행동 에이전트 응답 중앙값 약 2.4초, 승인 사례가 늘어도 유지 |
| 검색 품질 | 승인 사례 1,097건 참고 시 Hit@3 93.1%(Wilson 95% 신뢰구간 약 88~96%), MRR 0.856 |
| 단순 문의 속도 | 영업시간 문의를 GPT 없이 처리해 2.99초 → 0.21초 |
| 누적 평가 | 실행 약 1,650건, 승인 사례 약 1,250건 |
| 산출물 | 요구사항 정의서부터 서비스 테스트 결과서까지 프로젝트 산출물 문서 작성 |

## 12. 한계

- 실제 PG 결제, 카드 승인, POS·영수증 프린터는 연동하지 않은 데모 완료 흐름입니다.
- 음성 인식이 브라우저 Web Speech API에 의존해, 매장 소음이나 발음에 따라 품질이 달라질 수 있습니다.
- 첫 판정 통과율은 GPT 평가 에이전트가 채점한 값이라, 사람의 판단과 얼마나 일치하는지는 표본 검수로 보완해야 합니다.
- 검색은 경량 다국어 임베딩과 허브 사례 차단 규칙에 기대고 있습니다.
- GPT API 비용과 응답 지연이 있고, EC2 한 대 구성이라 장애 시 서비스가 잠시 멈출 수 있습니다.

## 13. 이후 고도화 방안

| 한계 | 고도화 방안 |
| --- | --- |
| 결제·POS 미연동 | PG 샌드박스 결제 테스트와 POS·영수증 프린터 연동 |
| 브라우저 STT 의존 | 실제 매장 소음 환경에서 STT 평가, 서버 STT와 비교 |
| GPT 채점 신뢰도 | 유형별 표본 감사로 평가 에이전트와 사람 판정의 일치율 측정 |
| 검색 품질 | 더 큰 다국어 임베딩 모델 교체와 하이브리드 검색 개선 |
| 비용·지연 | 쌓인 승인 사례로 소형 모델을 파인튜닝해 단순 주문을 처리 |
| 실사용 검증 | 고령층 사용자 대상 접근성 테스트 |

## 14. 실행 방법

로컬에서는 `.env.example`을 `.env`로 복사해 `CAIFE_POSTGRES_ADMIN_PASSWORD`, `CAIFE_POSTGRES_PASSWORD`, `OPENAI_API_KEY`를 넣고, 메뉴 데이터(`data/menus/mega`)를 준비한 뒤 실행합니다.

```powershell
docker volume create caife-review_caife_review_data
docker compose up -d --build
```

| 화면 | 주소 |
| --- | --- |
| 키오스크 | http://127.0.0.1:5173 |
| 운영자 리뷰 | http://127.0.0.1:8501 |
| API 문서 | http://127.0.0.1:8000/docs |

AWS 배포(Terraform → DNS 연결 → S3로 코드·메뉴 전달 → `caife-deploy`)와 로컬 DB 덤프·복원(`scripts/db/backup_pg.ps1`, `infra/aws/restore_pg.sh`)은 [AWS 배포 가이드](infra/aws/README.md)에 정리했습니다. 메뉴 수집과 전처리는 [메뉴 수집 가이드](scripts/mega/README.md), [전처리 가이드](scripts/preprocessing/README.md)를 참고하세요.

## 15. 폴더 구조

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

## 16. 주요 문서

- 기획: [요구사항 정의서](docs/CAIFE_요구사항_정의서.pdf) · [WBS](docs/CAIFE_WBS.pdf) · [프로젝트 기획서](docs/CAIFE_프로젝트_기획서.pdf) · [화면설계서](docs/CAIFE_화면설계서.pdf)
- 데이터: [수집 데이터 보고서](docs/CAIFE_수집_데이터_보고서.pdf) · [저장소 설계서](docs/CAIFE_데이터베이스_저장소_설계서.pdf) · [전처리 결과서](docs/CAIFE_데이터_전처리_결과서.pdf)
- 모델: [ML 학습 결과서](docs/CAIFE_ML_학습_결과서.pdf) · [학습 모델 설명서](docs/CAIFE_학습_모델_설명서.pdf) · [벡터DB 구축 결과서](docs/CAIFE_벡터DB_구축_결과서.pdf)
- 시스템: [AI 시스템 아키텍처](docs/CAIFE_AI_시스템_아키텍처.pdf) · [AWS 시스템 구성도](docs/CAIFE_시스템_구성도.pdf) · [서비스 테스트 결과서](docs/CAIFE_서비스_테스트_계획_및_결과_보고서.pdf)
- LLM: [LLM 활용 소프트웨어](docs/CAIFE_LLM_활용_소프트웨어.pdf) · [LLM 연동 웹 애플리케이션](docs/CAIFE_개발된_LLM_연동_웹_애플리케이션.pdf)

데이터 출처: [메가MGC커피 공식 메뉴](https://www.mega-mgccoffee.com/menu/menu.php?category=1&menu_category1=1&menu_category2=1&page=1), [패스오더 고색산업단지점 메뉴](https://app.passorder.co.kr/normal/4d1abd73-c5bb-45d0-b787-ff341b9f84f9/menus). 가격과 이미지는 학습·시연 목적으로만 사용했습니다.

## 17. 한 줄 회고

> 그동안 수업에서 배운 전반적인 내용을 하나의 서비스에 적용해 보는 프로젝트였습니다. 데이터 수집부터 ML, LLM, RAG, 멀티에이전트, 배포까지 따로 배웠던 조각들을 직접 이어 붙이면서, 각 기술이 실제 서비스에서 왜 필요한지 몸으로 이해할 수 있었습니다. 특히 "좋아졌다"를 숫자로 증명하려다 지표가 부풀려진 것을 발견하고 평가 방식을 몇 번이고 다시 설계한 과정이 가장 큰 배움이었습니다. 모델을 잘 고르는 것만큼, 틀린 응대를 사람이 쉽게 고치고 그 결과를 정직하게 측정하는 구조가 중요하다는 것을 알게 되었습니다.
