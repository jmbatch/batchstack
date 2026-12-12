# BatchStack

Run SIPp scenarios and packet captures in Docker from one CLI, without installing SIPp or Wireshark on the host.

## Setup

```bash
# 1. Build the images (SIPp is pinned; pass another tag to override, e.g. v3.8.0)
./batchstack/docker/build.sh

# 2. Install the CLI
uv venv && uv pip install -e '.[dev]'     # or: python -m venv .venv && pip install -e '.[dev]'
batchstack --help
```

Host networking (`--network host`, the default) is what you want for SIP and captures on Linux.
On Docker Desktop (Mac, Windows, or WSL2), host networking must be enabled in Docker Desktop settings.
In bridge mode, SIPp advertises the container's private IP in Via and Contact, so replies from an
external target won't reach it.

## SIP

```bash
batchstack sipcheck scenarios                       # list bundled scenarios
batchstack sipcheck docker 10.0.0.45                # OPTIONS ping, 3 times, UDP
batchstack sipcheck docker 10.0.0.45:5080 --scenario options --count 10 --rate 5 --transport t1
batchstack sipcheck docker 10.0.0.45 --scenario ./my_flow.xml --service 2000
batchstack sipcheck uas --local-port 5060           # answer OPTIONS with 200 OK until Ctrl+C
```

Traces go to `./captures/sipp_logs/<scenario>_<run-id>_{messages.log,errors.log,shortmessages.csv,stats.csv}`.
Commands exit non-zero on failure, so they work in scripts and CI.

## Capture

```bash
# Foreground; Ctrl+C to stop
batchstack capture start -f 'udp port 5060' --iface any --out-dir ./captures

# Background with a ring buffer: new file every 60s, keep 10
batchstack capture start --detach --name cap-sip \
  --filter 'udp port 5060 or portrange 16384-32767' \
  --rotate-seconds 60 --rotate-count 10
batchstack capture stop cap-sip
```

Captures run `dumpcap` as a non-root user and write pcapng.

## Tests

```bash
pytest                  # unit tests; integration tests are skipped without Docker and the images
pytest -m integration   # real containers: SIPp UAC ↔ UAS on a private network, plus a dumpcap capture
```

See [docs/PLAN.md](docs/PLAN.md) for the roadmap.
