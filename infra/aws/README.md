# CAIFE AWS 발표 배포

발표용 기본 구성은 서울 리전의 EC2 한 대(t3.medium, 메모리 4GiB)입니다. 인터넷 게이트웨이를 거쳐 공개 HTTPS로 접속하고, 관리 접속은 AWS Systems Manager Session Manager를 사용합니다. 프런트는 Caddy가 정적 파일로 제공하고, 허용된 키오스크 API만 FastAPI로 전달합니다. 리뷰는 필요할 때 서버의 루프백 포트에서만 실행합니다. NAT Gateway와 공개 SSH 포트는 구성에 포함하지 않습니다.

## 준비

- AWS CLI에 로그인하고 EC2, VPC, EBS, S3, IAM 역할을 생성할 권한을 확인합니다. 예산 알림을 쓰면 AWS Budgets 권한도 필요합니다. Session Manager로 접속할 운영자 권한도 필요합니다.
- 도메인이 없으면 고정 IPv4로 접속합니다. Caddy가 Let’s Encrypt 단기 인증서를 발급하고 갱신합니다.
- 권한이 있는 메뉴 자료와 로컬 시연에 사용할 OpenAI API 키를 준비합니다.

## 1. 인프라 계획 검토

프로젝트 루트에서 실행합니다. 도메인을 사용한다면 예시 파일을 복사하고 `demo_domain`을 실제 호스트 이름으로 변경합니다. 고정 IP로 접속한다면 `demo_domain`을 비워 두거나 예시 파일 복사를 생략합니다.

```powershell
Copy-Item infra/aws/terraform.tfvars.example infra/aws/terraform.tfvars
terraform -chdir=infra/aws init
terraform -chdir=infra/aws fmt -check -recursive
terraform -chdir=infra/aws validate
terraform -chdir=infra/aws test
terraform -chdir=infra/aws plan -out=caife.tfplan
```

계획과 사용 계정을 확인한 뒤 아래 명령으로 리소스를 생성합니다. EC2, EBS, 공개 IPv4, S3 사용에는 AWS 요금이 발생할 수 있습니다.

서울 리전 온디맨드 단가 기준 추정으로, 기본 구성(t3.medium, EBS 28GiB, 고정 IPv4 1개)을 7일 유지하면 약 10달러, 한 달 유지하면 약 44달러입니다. t3.small은 7일 약 6달러이지만 PostgreSQL, Qdrant, 임베딩 서비스와 서버에서의 이미지 빌드를 함께 돌리기에는 메모리 2GiB가 빠듯합니다. 인스턴스를 중지해도 EBS와 고정 IPv4 요금은 계속 발생하므로 발표 후에는 스택을 정리합니다. `terraform.tfvars`에 `budget_alert_email`을 넣으면 월 `monthly_budget_usd`(기본 20달러, 약 3만원) 예산에 대해 실제 비용 50%·80%와 예상 비용 100%를 넘을 때 이메일 알림을 보냅니다. 알림은 계정 전체 비용 기준이며 리소스를 자동으로 멈추지 않습니다.

```powershell
terraform -chdir=infra/aws apply caife.tfplan
terraform -chdir=infra/aws output
```

일회성 자동 중지가 필요하면 로컬 `terraform.tfvars`에 `demo_stop_at_kst`를 `YYYY-MM-DDTHH:MM:SS` 형식의 한국 시간 문자열로 입력합니다. 이 예약은 시연용 EC2를 중지합니다. EBS와 고정 IPv4 요금은 중지 후에도 발생합니다.

도메인을 사용하면 해당 이름의 A 레코드를 `public_ipv4` 출력값에 연결합니다. 기존 AAAA 레코드가 있다면 이 서버의 IPv4 구성과 맞는지 확인합니다. 고정 IP 방식은 DNS 설정 없이 `demo_url`의 IP 주소로 접속합니다. 두 방식 모두 인증 기관이 443 포트에서 TLS-ALPN 검사를 수행합니다.

## 2. 소스와 데이터 전달

Git에 기록된 소스만 묶어 비공개 S3 버킷에 올립니다. 운영자만 이 버킷에 쓰기 권한을 갖게 하고, EC2 역할에는 필요한 경로의 읽기 권한만 부여합니다.

```powershell
$region = 'ap-northeast-2'
$bucket = terraform -chdir=infra/aws output -raw release_bucket
git archive --format=tar.gz --output=infra/aws/caife.tar.gz HEAD
aws s3 cp infra/aws/caife.tar.gz "s3://$bucket/release/caife.tar.gz" --region $region
aws s3 sync data/menus/mega "s3://$bucket/demo-data/menus/" --exclude '.gitignore' --region $region
```

`$region`은 Terraform에 입력한 리전에 맞춥니다. `demo-data/menus/`에는 앱이 읽는 `mega_menu.json`과 필요한 이미지, 전처리된 메뉴 자료를 함께 둡니다. 가상 매장 안내용 `store.facts.json`은 필요할 때 `demo-data/store/`에 올립니다. 리뷰에서 학습·검증 데이터가 필요한 경우에는 승인된 전처리 결과만 `demo-data/intents/` 및 `demo-data/dialogue/`에 올립니다. 카드·연락처 같은 실제 고객 정보와 API 키는 업로드 대상에서 제외합니다.

## 3. 서버에서 배포

AWS 콘솔의 Systems Manager에서 출력된 `instance_id`로 세션을 시작합니다. AWS CLI로 접속하는 경우 Session Manager 플러그인이 필요합니다.

```bash
sudo -i
cloud-init status --wait
mountpoint /var/lib/caife

umask 077
read -r -s -p 'OpenAI API key: ' caife_key
printf '\\n'
test -n "$caife_key" && printf 'OPENAI_API_KEY=%s\\n' "$caife_key" > /etc/caife/backend.env
unset caife_key

# 길고 고유한 발표용 비밀번호를 프롬프트에서 입력한다.
docker run --rm -it caddy:2.11.7-alpine caddy hash-password
```

발표용 로그인 해시는 아래처럼 입력하고 두 설정 파일의 권한을 제한합니다. `demo`가 브라우저 로그인 사용자 이름입니다. 시연 PC에서 사용할 비밀번호를 준비하고 해시는 발표자만 관리합니다.

```bash
read -r -s -p 'Caddy password hash: ' caife_hash
printf '\\n'
test -n "$caife_hash" && printf 'demo %s\\n' "$caife_hash" > /etc/caife/demo-auth.caddy
unset caife_hash
chmod 600 /etc/caife/backend.env /etc/caife/demo-auth.caddy
caife-deploy
```

비밀번호, API 키는 Terraform 변수, 사용자 데이터, 저장소와 S3에 기록하지 않습니다.


### PostgreSQL 설정

DB 데이터는 암호화 EBS의 `/var/lib/caife/postgres`에 저장합니다. `/etc/caife/postgres.env`는 root 소유와 권한 `600`으로 설정하고 `POSTGRES_PASSWORD`(관리자), `CAIFE_POSTGRES_PASSWORD`(앱)에 서로 다른 무작위 16진수 비밀번호를 지정합니다. 기존 `/etc/caife/backend.env`에는 앱 비밀번호를 사용한 `CAIFE_DATABASE_URL=postgresql://caife:<앱 비밀번호>@postgres:5432/caife`를 설정합니다. 기존 SQLite가 있는 서버는 최초 전환 직전에 기존 릴리스의 백엔드와 리뷰를 중지해 이관 중 쓰기를 차단합니다. 배포 결과에서 PostgreSQL 이관 건수를 확인하고 리뷰 서비스를 다시 시작합니다.

배포가 끝나면 브라우저에서 `demo_url`을 열고 로그인합니다. 메뉴가 열리고 음성 주문부터 로컬 주문 완료까지 동작하는지 확인합니다. 다음 버전은 새 Git 아카이브를 같은 S3 경로에 올리고 `caife-deploy`를 다시 실행합니다.

### 로컬 DB 이관

승인 사례와 평가 기록은 로컬 PostgreSQL에만 있으므로 최초 배포 직후 한 번 옮깁니다. Qdrant는 옮기지 않고 `vector-index`가 승인 사례로 다시 만듭니다. 덤프 파일은 Git에서 제외됩니다.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\db\backup_pg.ps1
aws s3 cp backups\caife_<시각>.dump "s3://$bucket/backup/caife.dump" --region $region
```

서버에서는 `caife-deploy`가 끝난 뒤 실행합니다.

```bash
sudo -i
source /etc/caife/deploy.env
aws s3 cp "s3://$CAIFE_BUCKET/backup/caife.dump" /root/caife.dump --only-show-errors
bash /opt/caife/current/infra/aws/restore_pg.sh /root/caife.dump
rm -f /root/caife.dump
```

복원 결과에 `kiosk_runs`, `run_approvals` 건수가 출력됩니다. 리뷰 화면에서 "검색 품질 다시 계산"을 누르면 Hit@3가 서버 기준으로 다시 계산됩니다.

## 리뷰 접속과 종료

리뷰가 필요할 때만 EC2 세션에서 실행합니다. 키오스크의 공개 도메인은 리뷰에 연결되지 않습니다.

```bash
sudo -i
set -a
source /etc/caife/deploy.env
set +a
docker compose -f /opt/caife/current/infra/aws/compose.aws.yaml --profile review up -d --build review
```

발표자 PC에서 Systems Manager의 `AWS-StartPortForwardingSession`으로 서버 포트 8501을 발표자 PC의 로컬 포트에 전달합니다. 브라우저는 전달된 로컬 포트를 사용합니다. [AWS 포트 포워딩 안내](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html#sessions-start-port-forwarding)

주문 번호와 리뷰 DB는 암호화된 별도 EBS에 저장되어 일반 앱 재배포를 거쳐 유지됩니다. 스택을 없애면 이 볼륨도 삭제 대상이 되므로 필요한 경우 먼저 백업합니다. S3 버킷에 파일이 남아 있으면 Terraform이 버킷 삭제를 거부합니다. 발표가 끝난 뒤 자료 보관 여부를 결정하고 스택을 정리합니다. 한 대의 EC2로 구성하므로 장애 시에는 서비스가 일시 중단될 수 있습니다.

### 승인 사례 벡터 검색

Qdrant와 다국어 임베딩 서비스는 백엔드와 함께 실행되며 외부 포트를 공개하지 않습니다. 색인과 모델 캐시는 암호화 EBS의 `/var/lib/caife/qdrant`와 `/var/lib/caife/embedding-models`에 저장합니다. 임베딩 모델의 첫 다운로드에 시간이 걸릴 수 있으며 Qdrant가 준비되는 동안 키오스크는 기존 문자 검색을 사용합니다.