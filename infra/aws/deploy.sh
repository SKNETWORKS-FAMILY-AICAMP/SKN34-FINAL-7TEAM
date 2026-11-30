#!/bin/bash
set -euo pipefail
umask 077
source /etc/caife/deploy.env
export CAIFE_DOMAIN AWS_REGION

mountpoint -q /var/lib/caife || { echo "Mount the CAIFE data volume first." >&2; exit 1; }
for required in /etc/caife/backend.env /etc/caife/postgres.env /etc/caife/demo-auth.caddy; do
  [[ -s "$required" && "$(stat -c '%u:%a' "$required")" == '0:600' ]] || {
    echo "Configure $required as root with permissions 600 before deployment." >&2
    exit 1
  }
done

grep -Eq '^CAIFE_DATABASE_URL=postgres(ql)?(\+psycopg)?://' /etc/caife/backend.env || {
  echo "Configure CAIFE_DATABASE_URL in /etc/caife/backend.env." >&2
  exit 1
}

exec 9>/run/lock/caife-deploy.lock
flock -n 9 || { echo "A CAIFE deployment is already running." >&2; exit 1; }

release=$(mktemp -d /opt/caife/releases/release.XXXXXXXX)
archive="$release/source.tar.gz"
aws s3 cp "s3://$CAIFE_BUCKET/release/caife.tar.gz" "$archive" --only-show-errors
(umask 022; tar --no-same-owner --no-same-permissions -xzf "$archive" -C "$release")
rm -f "$archive"
manifest="$release/infra/aws/compose.aws.yaml"
[[ -f "$manifest" ]] || { echo "Deploy a Git archive containing infra/aws/compose.aws.yaml." >&2; exit 1; }

aws s3 sync "s3://$CAIFE_BUCKET/demo-data/" /var/lib/caife/input/ --only-show-errors
[[ -s /var/lib/caife/input/menus/mega_menu.json ]] || { echo "Upload demo-data/menus/mega_menu.json before deploying." >&2; exit 1; }
# Uploaded files are served by the unprivileged application user.
find /var/lib/caife/input -type d -exec chmod 0755 {} +
find /var/lib/caife/input -type f -exec chmod 0644 {} +

docker compose -f "$manifest" config --quiet
docker compose -f "$manifest" up --detach --build --wait --wait-timeout 120 backend gateway
ln -sfn "$release" /opt/caife/current
printf 'Kiosk: https://%s\n' "$CAIFE_DOMAIN"
