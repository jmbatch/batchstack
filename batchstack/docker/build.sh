#!/usr/bin/env bash
# Build the batchstack Docker images. Works from any directory.
#   ./batchstack/docker/build.sh            # SIPp pinned to the default release below
#   ./batchstack/docker/build.sh v3.8.0     # build a different SIPp tag
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIPP_REF="${1:-v3.7.9}"

# Containers run as your UID/GID so bind-mounted output is owned by you. Under sudo, `id -u`
# is 0, so use the invoking user's IDs; never bake root in as the container user.
# Look up the account's primary group by name: after `newgrp docker`, plain `id -g` is docker's GID.
HOST_USER="${SUDO_USER:-$(id -un)}"
HOST_UID="$(id -u "${HOST_USER}")"
HOST_GID="$(id -g "${HOST_USER}")"
if [[ "${HOST_UID}" == "0" ]]; then
  echo "[!] Running as root without sudo; using UID/GID 1000 for the container user." >&2
  HOST_UID=1000
  HOST_GID=1000
fi

# Pull fresh base to pick up security patches
docker pull debian:12-slim

echo "[+] Building capture image..."
docker build \
  --build-arg USER_ID="${HOST_UID}" \
  --build-arg GROUP_ID="${HOST_GID}" \
  -t batchstack/capture:latest \
  "${HERE}/capture"

echo "[+] Building SIPp image (SIPP_REF=${SIPP_REF})..."
docker build \
  --build-arg SIPP_REF="${SIPP_REF}" \
  --build-arg USER_ID="${HOST_UID}" \
  --build-arg GROUP_ID="${HOST_GID}" \
  -t batchstack/sipp:latest \
  -t "batchstack/sipp:${SIPP_REF}" \
  "${HERE}/sipp"

echo "[✓] Done."
