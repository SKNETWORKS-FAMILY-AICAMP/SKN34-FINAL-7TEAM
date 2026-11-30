#!/bin/bash
set -euo pipefail
source /etc/caife/deploy.env

# Nitro presents EBS as NVMe. Select the exact provisioned volume by serial.
serial=${CAIFE_VOLUME_ID//-/}
device=''
for attempt in $(seq 1 90); do
  device=$(lsblk -dnpo NAME,SERIAL | awk -v serial="$serial" '$2 == serial { print $1; exit }')
  if [[ -b "$device" ]]; then
    break
  fi
  sleep 2
done
[[ -b "$device" ]] || { echo "CAIFE data volume is not attached." >&2; exit 1; }

install -d -m 0755 /var/lib/caife
if ! mountpoint -q /var/lib/caife; then
  fstype=$(blkid -s TYPE -o value "$device" || true)
  if [[ -z "$fstype" ]]; then
    [[ -z "$(wipefs --noheadings "$device")" ]] || { echo "Unexpected volume signature." >&2; exit 1; }
    mkfs.ext4 "$device"
  elif [[ "$fstype" != ext4 ]]; then
    echo "CAIFE data volume does not use ext4." >&2
    exit 1
  fi
  uuid=$(blkid -s UUID -o value "$device")
  if ! grep -qE '[[:space:]]/var/lib/caife[[:space:]]' /etc/fstab; then
    printf 'UUID=%s /var/lib/caife ext4 defaults,nofail,x-systemd.device-timeout=20s 0 2\n' "$uuid" >>/etc/fstab
  fi
  mount /var/lib/caife
fi

mounted_device=$(findmnt -n -o SOURCE --target /var/lib/caife)
[[ "$(readlink -f "$mounted_device")" == "$(readlink -f "$device")" ]] || {
  echo "An unexpected device is mounted at /var/lib/caife." >&2
  exit 1
}

install -d -m 0755 /var/lib/caife/input/menus /var/lib/caife/input/store /var/lib/caife/input/intents /var/lib/caife/input/dialogue
install -d -m 0750 -o 10001 -g 10001 /var/lib/caife/orders /var/lib/caife/review
install -d -m 0700 /var/lib/caife/caddy-data /var/lib/caife/caddy-config /var/lib/caife/postgres /var/lib/caife/qdrant
install -d -m 0750 -o 10001 -g 10001 /var/lib/caife/embedding-models
