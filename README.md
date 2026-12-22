# BatchStack

[![CI](https://github.com/jmbatch/batchstack/actions/workflows/ci.yml/badge.svg)](https://github.com/jmbatch/batchstack/actions/workflows/ci.yml)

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

## Orchestrated runs

One command starts a capture, runs the scenario, stops the capture, and saves everything:

```bash
batchstack run options 10.0.0.45 --count 10 --rate 2
batchstack run ./my_call.xml 10.0.0.45:5080 --filter 'host 10.0.0.45 or udp portrange 16384-32767'
batchstack run options 10.0.0.45 --json | jq .sipp.messages.response_time
```

```
runs/20261211-204624-17a9_options/
  manifest.json          config, exact docker commands, image IDs, scenario hash, parsed results, status
  scenario.xml           copy of the scenario that ran
  capture.pcapng         traffic to/from the target (default filter: host <target IP>, so RTP is included)
  capture_sip_stats.txt  tshark sip,stat summary
  sipp/                  SIPp message/error/short-message/stats traces + console.log
```

Each run also gets a **`report.html`**: a single offline file with summary tiles, response codes and
times, RTP quality (loss, jitter) for any audio in the capture, and a SIP ladder diagram for each call
(failed calls first). Add `--junit results.xml` for CI, or `--no-report` to skip capture analysis.

```bash
batchstack runs list                     # history, newest first
batchstack runs show latest              # summary of a run (ID prefix, path, or "latest")
batchstack runs report <id>              # re-analyze a capture and regenerate its report
batchstack runs junit -o results.xml     # combine runs into one JUnit file for CI
```

The summary shows calls passed and failed, failure reasons (for example MaxUDPRetrans), the response codes received,
and response-time min/avg/p95/max. Exit codes: 0 pass, 1 fail, 2 error (for example a bad capture filter), 130 interrupted.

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
