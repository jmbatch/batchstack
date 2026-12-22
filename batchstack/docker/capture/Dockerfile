# syntax=docker/dockerfile:1.7
FROM debian:12-slim

ARG DEBIAN_FRONTEND=noninteractive
ARG USER_ID=1000
ARG GROUP_ID=1000

# Install tools and setcap utility
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
      tshark \
      ca-certificates \
      tcpdump \
      iproute2 \
      iputils-ping \
      libcap2-bin; \
    rm -rf /var/lib/apt/lists/*

# Create a user matching the host UID/GID (reusing the group if that GID exists)
# and allow it to capture via dumpcap's file capabilities
RUN set -eux; \
    if [ "${USER_ID}" = "0" ]; then echo "USER_ID=0 (root) is not allowed; build with build.sh" >&2; exit 1; fi; \
    getent group "${GROUP_ID}" >/dev/null || groupadd -g "${GROUP_ID}" captureuser; \
    useradd -u "${USER_ID}" -g "${GROUP_ID}" -m captureuser; \
    chgrp "${GROUP_ID}" /usr/bin/dumpcap; \
    chmod 750 /usr/bin/dumpcap; \
    setcap cap_net_raw,cap_net_admin+eip /usr/bin/dumpcap

# Default directory for output
WORKDIR /captures

# Wrapper entrypoint (name consistent)
COPY capture-wrapper.sh /usr/local/bin/capture-wrapper.sh
RUN chmod +x /usr/local/bin/capture-wrapper.sh

USER captureuser
ENTRYPOINT ["/usr/local/bin/capture-wrapper.sh"]
