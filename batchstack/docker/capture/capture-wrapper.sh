#!/usr/bin/env bash
# Default entrypoint: run tshark with the given args. If the first arg names one of the
# bundled tools, run that tool instead, e.g.:
#   docker run --rm --net=host batchstack/capture dumpcap -i any -w /captures/x.pcapng
#   docker run --rm -v $PWD:/captures batchstack/capture -r /captures/x.pcapng -z sip,stat
# Note: only dumpcap has capture capabilities; tshark captures through it.
case "${1:-}" in
  dumpcap|tshark|tcpdump|capinfos|editcap|mergecap) exec "$@" ;;
  *) exec tshark "$@" ;;
esac
