# ☕ CAIFE

**고령층·디지털 취약계층을 위한 AI 음성 주문 카페 키오스크**

> 평소 말하듯 주문하면 끝나는 키오스크

| 구분 | 주소 |
| --- | --- |
| 키오스크 데모 | `<배포 URL>` |
| 운영자 리뷰 | 서버 내부 전용 (AWS Session Manager 포트 포워딩) |

## 1. 개발자 소개

<table align="center">
  <tr>
    <td align="center" width="260">
      <img src="https://github.com/Genus-Jae.png" alt="송승재 GitHub 프로필" width="100" height="100"/><br>
      <b>송승재</b><br>
      <a href="https://github.com/Genus-Jae"><img src="https://img.shields.io/badge/GitHub-Genus--Jae-181717?style=flat&logo=github"/></a><br>
      기획 · 데이터 · AI · 프론트엔드 · 백엔드 · 배포
    </td>
  </tr>
</table>

## 2. 프로젝트 개요

### 📢 프로젝트 소개

CAIFE는 작은 글씨와 복잡한 메뉴 단계 때문에 키오스크 앞에서 망설이는 손님이 평소 말투 그대로 주문할 수 있도록 돕는 웹 키오스크입니다. 손님이 줄임말이나 일상적인 표현으로 말해도 일반적인 주문을 그대로 수행할 수 있도록, GPT가 현재 화면과 장바구니를 함께 보고 메뉴 담기, 옵션 선택, 수량 변경 같은 화면 동작을 대신 수행합니다. 음성과 큰 버튼은 같은 주문 상태를 공유하므로, 말로 하다가 손으로 눌러도 주문이 자연스럽게 이어집니다.

운영자는 별도의 리뷰 화면에서 AI 에이전트들이 스스로 만든 질문과 응대 결과를 평가하고, 사람이 고친 정답은 RAG를 통해 다음 주문부터 바로 반영됩니다.

### 🎯 기획 의도

- **배운 것을 한 서비스로 다시 써 보기**: 부트캠프에서 배운 데이터 수집·전처리, ML 분류, LLM 연동, 벡터DB와 RAG, 멀티에이전트, Docker와 AWS 배포를 하나의 서비스 안에서 처음부터 끝까지 직접 연결해 보는 복습 프로젝트로 기획했습니다.
- **기술이 필요한 사람에게 닿는 서비스**: 그 기술을 디지털 취약계층의 키오스크 주문 장벽을 낮추는 데 쓰고자 했습니다.

### 해결할 문제와 목표

| 해결할 문제 | 프로젝트 목표 |
| --- | --- |
| 작은 글씨, 여러 단계로 숨은 메뉴와 옵션 | 음성과 큰 버튼, 말 한마디로 메뉴·옵션·수량까지 처리 |
| 줄임말·사투리·말바꿈 같은 일상 표현 | 일상적인 표현으로도 일반적인 주문을 수행하도록 현재 화면과 장바구니를 함께 보고 판단하는 GPT 주문 |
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
| Frontend | ![React](https://img.shields.io/badge/React-61DAFB?style=flat&logo=react&logoColor=black) ![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat&logo=typescript&logoColor=white) ![Vite](https://img.shields.io/badge/Vite-646CFF?style=flat&logo=vite&logoColor=white) ![Web Speech API](https://img.shields.io/badge/Web_Speech_API-4285F4?style=flat&logo=googlechrome&logoColor=white) ![STT·TTS](https://img.shields.io/badge/STT·TTS-5A6B63?style=flat) |
| Backend | ![Python 3.12](https://img.shields.io/badge/Python_3.12-3776AB?style=flat&logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white) ![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?style=flat&logo=sqlalchemy&logoColor=white) ![Alembic](https://img.shields.io/badge/Alembic-6BA81E?style=flat) |
| AI | ![OpenAI GPT 6.2-sol](https://img.shields.io/badge/OpenAI_GPT_6.2--sol-412991?style=flat&logo=openai&logoColor=white) ![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?style=flat&logo=scikitlearn&logoColor=white) ![FastEmbed](https://img.shields.io/badge/FastEmbed-7A4BD6?style=flat) ![MiniLM-L12-v2](https://img.shields.io/badge/MiniLM--L12--v2-FFD21E?style=flat&logo=huggingface&logoColor=black) |
| Database | ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat&logo=postgresql&logoColor=white) ![Qdrant](https://img.shields.io/badge/Qdrant-DC244C?style=flat) |
| Infra | ![Docker Compose](https://img.shields.io/badge/Docker_Compose-2496ED?style=flat&logo=docker&logoColor=white) ![Terraform](https://img.shields.io/badge/Terraform-844FBA?style=flat&logo=terraform&logoColor=white) ![AWS EC2·S3·SSM·Budgets](https://img.shields.io/badge/AWS_EC2·S3·SSM·Budgets-232F3E?style=flat&logo=amazonwebservices&logoColor=white) ![Caddy HTTPS](https://img.shields.io/badge/Caddy_HTTPS-1F88C0?style=flat&logo=caddy&logoColor=white) |

## 5. 주요 기능

| 기능 | 설명 |
| :---: | --- |
| 음성·터치 주문 | 말로 메뉴·옵션·수량을 고르고, 같은 주문을 큰 버튼으로도 이어서 수정 |
| GPT 주문 판단 | 메뉴·현재 화면·장바구니·매장 정보·승인 사례를 근거로 답변과 화면 동작 생성 |
| 접근 감지 인사 | 손님이 다가오면 먼저 인사하고 마이크를 켬 |
| 주문 완료 | 매장/포장, 일회용품, 결제수단 선택 후 주문번호 발급(영업일마다 001부터, 21시 마감 기준) |
| 멀티에이전트 리뷰 | 질문 생성 → 응대 실행 → 평가 → 교정·재검증 → 자동 승인 또는 감독자 검토 |
| RAG 성장 곡선 | 100건 묶음별 첫 판정 통과율, 응답 시간, 검색 Hit@3를 한 화면에서 확인 |

### 🖥️ 키오스크 주문 흐름

시작부터 결제 완료까지 실제 키오스크 화면입니다. 음성으로 주문한 메뉴와 터치로 고른 메뉴가 같은 장바구니에 담기고, 주문 확인 → 일회용품 → 결제 방법 → 최종 확인 4단계로 결제를 마칩니다.

<table>
  <tr><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/01_start.png" alt="① 시작 화면" width="100%"/><br><b>① 시작 화면</b><br><sub>매장/포장 선택, 큰 글씨·천천히 듣기</sub></td><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/02_menu.png" alt="② 메뉴 화면" width="100%"/><br><b>② 메뉴 화면</b><br><sub>카테고리·검색·큰 메뉴 카드</sub></td><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/03_voice_order.png" alt="③ 음성 주문" width="100%"/><br><b>③ 음성 주문</b><br><sub>"아이스 아메리카노 두 잔 주세요" → 장바구니에 바로 반영</sub></td></tr>
  <tr><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/04_options.png" alt="④ 옵션 선택" width="100%"/><br><b>④ 옵션 선택</b><br><sub>터치로 메뉴 추가, 샷·텀블러 등 옵션</sub></td><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/05_confirm.png" alt="⑤ 주문 확인" width="100%"/><br><b>⑤ 주문 확인</b><br><sub>메뉴·수량·이용 방법 확인, 수량 조절</sub></td><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/06_disposables.png" alt="⑥ 일회용품" width="100%"/><br><b>⑥ 일회용품</b><br><sub>빨대·캐리어 필요 여부</sub></td></tr>
  <tr><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/07_payment.png" alt="⑦ 결제 방법" width="100%"/><br><b>⑦ 결제 방법</b><br><sub>카드·간편결제 등 선택</sub></td><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/08_final_check.png" alt="⑧ 최종 확인" width="100%"/><br><b>⑧ 최종 확인</b><br><sub>메뉴·금액·결제 방법 마지막 확인</sub></td><td align="center" width="33%" valign="top"><img src="docs/images/kiosk/09_complete.png" alt="⑨ 결제 완료" width="100%"/><br><b>⑨ 결제 완료</b><br><sub>주문번호 발급(영업일마다 001부터)</sub></td></tr>
</table>

### 🛠️ 운영자 리뷰 화면

| 평가 대기와 응대 검토 | RAG 성장 곡선 |
| --- | --- |
| ![평가 대기 화면](docs/images/review_inbox.png) | ![RAG 곡선 탭](docs/images/review_rag_curve.png) |

## 6. 시스템 아키텍처

<p align="center">
  <img src="docs/images/architecture.png" alt="CAIFE 시스템 아키텍처" width="100%"/>
</p>

### 📌 서비스 구성 및 동작 흐름

1. 손님은 브라우저에서 키오스크에 접속하고, **gateway(Caddy)**가 HTTPS와 로그인을 처리한 뒤 정적 화면과 허용된 API만 전달합니다.
2. **backend(FastAPI)**는 메뉴·주문을 처리하고, 음성으로 받은 주문을 현재 화면·장바구니와 함께 판단해 화면 동작으로 돌려줍니다.
3. 주문, 주문번호, 평가 기록, 승인 사례 원본은 **PostgreSQL**에 저장합니다.
4. **vector-index**가 승인 사례를 임베딩해 **Qdrant**에 색인하고, backend는 새 주문과 비슷한 승인 사례를 최대 3건 찾아 참고 자료로 씁니다.
5. 주문 판단과 리뷰의 질문 생성·평가·교정은 **OpenAI API(GPT 6.2-sol)**를 호출합니다.
6. **review**는 운영자 전용으로, 공개 주소 없이 Session Manager 포트 포워딩으로만 접속합니다.

### 📌 배포 흐름

- Terraform으로 서울 리전의 VPC, EC2 t3.medium, 고정 IPv4, 암호화 EBS, 비공개 S3, IAM 역할, 예산 알림을 만듭니다.
- 도메인을 서버 IP에 연결하면 Caddy가 HTTPS 인증서를 자동으로 발급합니다.
- 코드와 메뉴 자료를 S3에 올리고, Session Manager로 서버에 접속해 배포 스크립트를 실행하면 6개 서비스가 Docker Compose로 올라갑니다.
- 공개 포트는 HTTPS 443 하나이며 공개 SSH는 열지 않습니다.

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
| 전처리 | 메뉴 정규화, 줄임말·일상 표현 별칭 사전, 온도·옵션·기본 샷 수 정리 |
| 학습 데이터 | 단일 의도 분류용 합성 주문 문장 576건(학습 288·검증 144·시험 144) |
| 승인 사례 | 리뷰에서 검증된 응대 사례가 PostgreSQL에 쌓이고 Qdrant에 색인되어 RAG 참고 자료로 사용 |

자세한 내용은 [수집 데이터 보고서](docs/CAIFE_수집_데이터_보고서.pdf)와 [데이터 전처리 결과서](docs/CAIFE_데이터_전처리_결과서.pdf)에 정리했습니다.

## 9. AI 응대와 RAG 피드백 루프

리뷰 화면에서 "자동 실행"을 누르면 아래 과정이 GPT API 호출로 이어지며, 사람 손을 거치지 않고도 질문 생성부터 교정·반영까지 한 바퀴가 돌아갑니다.

<p align="center">
  <img src="docs/images/workflow.png" alt="AI 응대와 RAG 피드백 루프" width="100%"/>
</p>

| 단계 | 하는 일 |
| --- | --- |
| ① 질문 생성 | 질문 에이전트가 고령층의 줄임말·사투리·말바꿈, 주문 중 변경, 매장 문의, 범위 밖 요청을 8건씩 만들고, 두 번째 호출로 초기 장바구니와 기대 행동을 붙입니다. |
| ② 응대 실행 | 행동 에이전트가 승인 사례를 참고해 실제 키오스크 코드로 응대하고, 주문 전후 상태와 답변, 시간을 기록합니다. |
| ③ 평가 | 평가 에이전트가 응대 내용과 실제 상태 변화를 함께 보고 판정합니다. |
| ④ 교정 | 실패하면 최종평가 에이전트가 교정안을 만들고, 같은 초기 상태에서 다시 실행해 검증합니다. |
| ⑤ 승인·반영 | 통과한 사례는 승인 사례로 저장·색인되어 다음 주문부터 바로 참고됩니다. 모델 재학습은 필요 없습니다. |
| ⑥ 감독자 | 자동으로 풀리지 않은 사례만 사람이 확인합니다. 정답을 저장하면 비슷한 대기 사례까지 자동으로 다시 평가합니다. |

자동 실행은 목표 건수와 달러 예산을 정해 두고, 목표 도달·예산 한도·오류·수동 중지 중 하나가 오면 멈춥니다. 단계별 토큰과 예상 비용은 화면에 기록됩니다.

## 10. WBS

| 기간 | 단계 | 주요 내용 |
| --- | --- | --- |
| 10월 말 ~ 11월 초 | 기획·데이터 | 요구사항 정의, 화면 설계, 메뉴·가격·이미지 수집과 전처리 |
| 11월 초 ~ 중순 | 키오스크 기본 흐름 | 메뉴·옵션 선택, 매장/포장, 주문 확인과 서버 저장 |
| 11월 중순 | 음성·ML | 브라우저 음성 주문 연결, 주문 의도 분류 모델 학습. 짧은 실제 표현에서 정확도가 낮아 복합 주문은 GPT가 판단하도록 방향을 정함 |
| 11월 하순 | LLM·멀티에이전트 | GPT 주문 판단, 질문·응대·평가 에이전트, 최종평가 교정과 재검증 루프 완성 |
| 11월 말 | 저장소·RAG | PostgreSQL 전환, Qdrant 승인 사례 검색 구축. 소형 모델(Qwen) 실험은 정확도 문제로 정리 |
| 12월 초 | 평가·개선 | RAG 성장 곡선 도입, 검색 지표 기준 바로잡기, 허브 사례 차단, 유형 균형 시험으로 드러난 응대 약점 보완 |
| 12월 초 | 배포·마무리 | AWS 배포 구성, 주문번호 영업일 초기화, DB 이관 절차, 산출물 문서와 발표 준비 |

### 10-1. RAG 평가지표 설계의 변화

RAG가 "정말 좋아지고 있는지"를 보여 주는 방법 자체를 세 번 바꿨습니다.

1. **고정 7문항 전후 비교**: 같은 문항으로 RAG 적용 전후를 비교했지만, 문항이 적고 같은 문장이 승인 사례에 들어가면 외운 것처럼 보여 성장을 재기에는 맞지 않았습니다.
2. **새 질문 100건 랜덤 묶음**: 묶음마다 처음 보는 질문을 새로 만들어 첫 판정 통과율을 쟀습니다. 한 묶음 값은 ±4%p 안팎으로 흔들리므로, 직전 대비 2%p 이내 변화는 정체로 보고 여러 묶음 평균과 표준오차를 함께 보며 판단했습니다.
3. **9유형 균형 시험**: 랜덤 질문이 쉬운 주문에 치우치지 않도록 외국어 손님, 범위 밖 요청 등 9개 유형을 고르게 섞었습니다. 800~1,000건 구간의 통과율 하락은 이 시험을 투입했기 때문이며, 드러난 약점을 보완한 뒤 회복했습니다.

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

- **짧은 기간, 1인 개발**: 약 1달의 준비 기간 동안 기획부터 데이터, AI, 프론트엔드, 백엔드, 배포까지 혼자 진행해, 기능마다 충분한 사용자 테스트와 반복 개선 시간을 확보하지 못했습니다.
- **한정된 리소스**: GPT API 50달러의 한정된 예산 안에서 질문 생성·응대·평가·교정을 모두 진행했습니다. 그래서 자동 평가 건수와 실험 반복 횟수를 넉넉히 늘리지 못했습니다.
- **발화 주문 데이터 수집의 어려움**: 실제 고령층의 음성 주문 데이터를 구하기 어려워 AI가 만든 질문과 승인 사례에 기대야 했고, RAG 데이터도 약 1,250건으로 충분히 쌓였다고 보기는 어렵습니다. 그럼에도 첫 판정 통과율이 약 70%에서 약 86%로 오르는 성능 개선을 확인했습니다.
- **응답 속도**: 응답 시간 중앙값을 2초대(약 2.4초)에서 1초대로 줄이지 못했습니다. 외부 GPT API를 호출하는 구조상 네트워크와 추론 시간이 함께 듭니다.
- **데모 버전의 한계**: 실제 PG 결제, 카드 승인, POS·영수증 프린터는 연동하지 않은 데모 완료 흐름입니다.
- 음성 인식이 브라우저 Web Speech API에 의존해, 매장 소음이나 발음에 따라 품질이 달라질 수 있습니다.
- 첫 판정 통과율은 GPT 평가 에이전트가 채점한 값이라, 사람의 판단과 얼마나 일치하는지는 표본 검수로 보완해야 합니다.
- 검색은 경량 다국어 임베딩과 허브 사례 차단 규칙에 기대고 있습니다.
- EC2 한 대 구성이라 장애 시 서비스가 잠시 멈출 수 있습니다.

## 13. 이후 고도화 방안

| 한계 | 고도화 방안 |
| --- | --- |
| 응답 속도 2초대 | GPU 서버에서 승인 사례로 sLLM을 파인튜닝해 일반 주문을 직접 처리하고, 1초대 응답과 API 비용 절감을 함께 노림 |
| 데이터 부족 | 실제 매장 시범 운영으로 발화 데이터를 모으고, 승인 사례를 계속 쌓아 RAG 성장 곡선을 이어서 확인 |
| 짧은 기간·1인 개발 | 역할을 나눈 팀 단위로 사용자 테스트와 개선 주기를 늘려 기능별 완성도 보강 |
| 한정된 리소스 | 단순 주문은 sLLM, 복잡한 요청만 GPT로 보내는 단계별 처리로 비용 배분 |
| 데모 버전 | PG 샌드박스 결제 테스트와 POS·영수증 프린터 연동 |
| 브라우저 STT 의존 | 실제 매장 소음 환경에서 STT 평가, 서버 STT와 비교 |
| GPT 채점 신뢰도 | 유형별 표본 감사로 평가 에이전트와 사람 판정의 일치율 측정 |
| 검색 품질 | 더 큰 다국어 임베딩 모델 교체와 하이브리드 검색 개선 |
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
