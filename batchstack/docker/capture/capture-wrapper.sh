#!/usr/bin/env bash
# Pass all args through to tshark. Example:
# docker run --rm --net=host --cap-add=NET_ADMIN batchstack/capture -i any -f "udp port 5060" -w /captures/sip.pcapng
exec tshark "$@"