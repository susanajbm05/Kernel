#!/usr/bin/env bash
set -euo pipefail

sudo bash /tmp/configurar-lfs.sh --dry-run \
  --root /mnt/onyx \
  --device /dev/sda1 \
  --uuid 35aff4c3-b09a-4f70-ba0c-ee1608655e6d
