#!/usr/bin/env bash
set -euo pipefail

# Pull fresh base to ensure latest patches
docker pull debian:12-slim

# Build capture image
echo "[+] Building capture image..."
docker build \
  --build-arg USER_ID="$(id -u)" \
  --build-arg GROUP_ID="$(id -g)" \
  -t batchstack/capture:latest \
  ./docker/capture

# Optional positional arg to pin SIPp (e.g. v3.7.3)
SIPP_REF="${1:-master}"
echo "[+] Building SIPp image (SIPp_REF=${SIPP_REF})..."
docker build \
  --build-arg SIPp_REF="${SIPP_REF}" \
  -t batchstack/sipp:latest \
  ./docker/sipp

echo "[✓] Done."

