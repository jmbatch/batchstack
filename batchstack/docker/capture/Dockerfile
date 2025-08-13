# syntax=docker/dockerfile:1.7
FROM debian:12-slim

ARG DEBIAN_FRONTEND=noninteractive
ARG USER_ID=1000
ARG GROUP_ID=1000

# Patch base + install tools and setcap utility
RUN set -eux; \
    apt-get update; \
    apt-get -y upgrade; \
    apt-get install -y --no-install-recommends \
      tshark \
      ca-certificates \
      tcpdump \
      iproute2 \
      iputils-ping \
      libcap2-bin; \
    rm -rf /var/lib/apt/lists/*

# Create wireshark group/user and allow non-root capture via dumpcap
RUN set -eux; \
    groupadd -r wireshark -g "${GROUP_ID}"; \
    useradd -u "${USER_ID}" -g wireshark -m captureuser; \
    chgrp wireshark /usr/bin/dumpcap; \
    chmod 750 /usr/bin/dumpcap; \
    setcap cap_net_raw,cap_net_admin+eip /usr/bin/dumpcap

# Default directory for output
WORKDIR /captures

# Wrapper entrypoint (name consistent)
COPY capture-wrapper.sh /usr/local/bin/capture-wrapper.sh
RUN chmod +x /usr/local/bin/capture-wrapper.sh

USER captureuser
ENTRYPOINT ["/usr/local/bin/capture-wrapper.sh"]
