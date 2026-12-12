#!/usr/bin/env bash
# Build the batchstack Docker images. Works from any directory.
#   ./batchstack/docker/build.sh            # SIPp pinned to the default release below
#   ./batchstack/docker/build.sh v3.8.0     # build a different SIPp tag
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIPP_REF="${1:-v3.7.9}"

# Pull fresh base to pick up security patches
docker pull debian:12-slim

# Images run as your UID/GID so files written to bind mounts are owned by you
echo "[+] Building capture image..."
docker build \
  --build-arg USER_ID="$(id -u)" \
  --build-arg GROUP_ID="$(id -g)" \
  -t batchstack/capture:latest \
  "${HERE}/capture"

echo "[+] Building SIPp image (SIPP_REF=${SIPP_REF})..."
docker build \
  --build-arg SIPP_REF="${SIPP_REF}" \
  --build-arg USER_ID="$(id -u)" \
  --build-arg GROUP_ID="$(id -g)" \
  -t batchstack/sipp:latest \
  -t "batchstack/sipp:${SIPP_REF}" \
  "${HERE}/sipp"

echo "[✓] Done."
