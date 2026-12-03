#!/bin/bash
# Restore a CAIFE pg_dump (custom format) into the AWS PostgreSQL container.
# Usage (as root, after the first caife-deploy): restore_pg.sh /root/caife.dump
set -euo pipefail
dump=${1:?Usage: restore_pg.sh <dump file>}
[[ -s "$dump" ]] || { echo "Dump file not found: $dump" >&2; exit 1; }

set -a
source /etc/caife/deploy.env
set +a
manifest=/opt/caife/current/infra/aws/compose.aws.yaml
compose() { docker compose -f "$manifest" --profile review "$@"; }

# Block writes while the data is replaced.
compose stop backend review vector-index
compose cp "$dump" postgres:/tmp/caife.dump
compose exec -T postgres pg_restore -U caife -d caife --clean --if-exists \
  --no-owner --no-acl --single-transaction /tmp/caife.dump
compose exec -T postgres rm -f /tmp/caife.dump

for table in kiosk_runs run_approvals; do
  printf '%s: ' "$table"
  compose exec -T postgres psql -U caife -d caife -tAc "SELECT count(*) FROM $table" || true
done

# The backend migrates to head on start; vector-index rebuilds Qdrant from approved examples.
docker compose -f "$manifest" up --detach --wait --wait-timeout 120 backend vector-index
echo "Restore finished. Start review with --profile review when needed."
