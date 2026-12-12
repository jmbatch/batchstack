# syntax=docker/dockerfile:1.7

############################
# Stage 1: Builder
############################
FROM debian:12-slim AS builder

ARG DEBIAN_FRONTEND=noninteractive
# SIPp release tag to build (build.sh passes its pinned default)
ARG SIPP_REF=v3.7.9

# Install build deps
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
      ca-certificates \
      build-essential \
      cmake \
      git \
      libssl-dev \
      libpcap-dev \
      libncurses-dev \
      libxml2-dev \
      pkg-config; \
    rm -rf /var/lib/apt/lists/*

# Build SIPp with PCAP + SSL.
# SIPp 3.7.x vendors pugixml as a git submodule; it is compiled in, so the runtime stage
# needs no extra package.
WORKDIR /opt
RUN set -eux; \
    git -c advice.detachedHead=false clone --depth 1 --branch "${SIPP_REF}" \
      --recurse-submodules https://github.com/SIPp/sipp.git; \
    cd sipp; \
    cmake -DUSE_PCAP=1 -DUSE_SSL=1 .; \
    make -j"$(nproc)"

############################
# Stage 2: Runtime
############################
FROM debian:12-slim

ARG DEBIAN_FRONTEND=noninteractive
ARG USER_ID=1000
ARG GROUP_ID=1000

# Minimal runtime deps
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
      ca-certificates \
      libssl3 \
      libpcap0.8 \
      libncursesw6 \
      libxml2; \
    rm -rf /var/lib/apt/lists/*

# Copy only the compiled binary
COPY --from=builder /opt/sipp/sipp /usr/local/bin/sipp

# Non-root user matching the host UID/GID so trace files on bind mounts are owned by you
RUN set -eux; \
    if [ "${USER_ID}" = "0" ]; then echo "USER_ID=0 (root) is not allowed; build with build.sh" >&2; exit 1; fi; \
    getent group "${GROUP_ID}" >/dev/null || groupadd -g "${GROUP_ID}" sippuser; \
    useradd -u "${USER_ID}" -g "${GROUP_ID}" -m sippuser; \
    install -d -o sippuser -g "${GROUP_ID}" /scenarios /traces

USER sippuser
WORKDIR /scenarios

# Helpful metadata
LABEL org.opencontainers.image.title="SIPp" \
      org.opencontainers.image.description="SIPp built with PCAP and SSL support on Debian 12-slim" \
      org.opencontainers.image.source="https://github.com/SIPp/sipp" \
      org.opencontainers.image.vendor="batchstack" \
      org.opencontainers.image.licenses="GPL-2.0"

# Default entry (overridden by your CLI wrapper)
ENTRYPOINT ["sipp"]