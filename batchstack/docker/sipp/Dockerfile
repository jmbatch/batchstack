# syntax=docker/dockerfile:1.7

############################
# Stage 1: Builder
############################
FROM debian:12-slim AS builder

ARG DEBIAN_FRONTEND=noninteractive
# Optional: pin a SIPp ref for reproducibility (e.g., v3.7.1 or a commit SHA)
ARG SIPp_REF=master

# Refresh + patch base; install build deps
RUN set -eux; \
    apt-get update; \
    apt-get -y upgrade; \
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

# Build SIPp with PCAP + SSL
WORKDIR /opt
RUN set -eux; \
    git clone https://github.com/SIPp/sipp.git; \
    cd sipp; \
    git checkout "${SIPp_REF}"; \
    cmake -DUSE_PCAP=1 -DUSE_SSL=1 .; \
    make -j"$(nproc)"

############################
# Stage 2: Runtime
############################
FROM debian:12-slim

ARG DEBIAN_FRONTEND=noninteractive

# Minimal runtime deps + security patches
RUN set -eux; \
    apt-get update; \
    apt-get -y upgrade; \
    apt-get install -y --no-install-recommends \
      ca-certificates \
      libssl3 \
      libpcap0.8 \
      libncursesw6 \
      libxml2; \
    rm -rf /var/lib/apt/lists/*

# Copy only the compiled binary
COPY --from=builder /opt/sipp/sipp /usr/local/bin/sipp

# Create non-root user
RUN set -eux; \
    adduser --disabled-password --gecos "" --home /home/sippuser sippuser; \
    install -d -o sippuser -g sippuser /scenarios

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