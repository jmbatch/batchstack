# BatchStack — project context

Personal VoIP/network test toolkit. A Python CLI (Typer + Rich) that launches **SIPp** scenarios and
**packet captures** inside Docker containers, plus a small ping sweeper. Started Aug 2025; picked back
up Dec 2026. Roadmap and known issues live in [docs/PLAN.md](docs/PLAN.md).

## Layout

```
batchstack/
  main.py                     Typer root app; `run` command + sub-apps below
  runner.py                   TestRun/RunConfig: capture + SIPp + results -> runs/<id>_<scenario>/manifest.json
  results.py                  Parsers for SIPp -trace_stat CSV and -trace_shortmsg (response times, codes)
  analysis.py                 tshark (in the capture image) over a pcap -> SIP messages + RTP stream stats
  report.py                   report.html: no-script single file, inline-SVG SIP ladders per call
  junit.py                    JUnit XML from manifests (`run --junit`, `runs junit`)
  cli/                        Thin Typer commands (arg parsing + Rich tables only)
    run.py                    `batchstack run <scenario> <target>` -> TestRun; exit 0/1/2/130
    runs.py                   `batchstack runs list|show|report|junit` over runs/*/manifest.json
    sipcheck.py               `batchstack sipcheck docker <target> | uas | scenarios` -> SIPpDockerExecutor
    capture.py                `batchstack capture start|stop`         -> CaptureDockerExecutor (dumpcap)
    pingcheck.py              `batchstack pingcheck ping <target>`    -> PingExecutor
    logtest.py                `batchstack logtest log` (logger demo; logger unused elsewhere)
  networktools/               Executors: build a `docker run ...` argv, run via subprocess
    sipp_docker.py            SIPp UAC/UAS executor; resolve_scenario() maps bundled names or paths
    capture_docker.py         dumpcap capture executor + stop_capture_container()
    docker_utils.py           run_id(), preflight() (docker/image checks), run_foreground() (Ctrl+C-safe)
    pingcheck.py              Shells out to `ping -c`, parses summary (Linux output format)
  docker/
    build.sh                  Builds both images from any cwd; SIPp pinned (default v3.7.9), host UID/GID baked in
    sipp/Dockerfile           Multi-stage SIPp build from source (PCAP + SSL), Debian 12 slim
    capture/Dockerfile        tshark/dumpcap/tcpdump image; wrapper runs a named tool or defaults to tshark
  sipp_scenarios/             Bundled scenarios (package data): options (UAC), uas_options (UAS)
  sipp.dtd                    SIPp scenario DTD (reference only; nothing validates against it)
tests/                        Unit tests mock subprocess; tests/integration/ uses real containers
  fixtures/sipp/              Real SIPp 3.7.9 trace output (pass/fail/UAS) used by results tests
  fixtures/tshark/            Real tshark output for the pcap that tests/pcapgen.py builds
  pcapgen.py                  Dependency-free pcap writer: known SIP flows + RTP with 3 lost packets
```

## Conventions

- Executors expose `build_command() -> list[str]` (pure, testable) and `run() -> bool`.
  Keep CLI modules thin; put logic in `networktools/`.
- Container paths: scenarios mount read-only at `/scenarios`, SIPp traces at `/traces`,
  captures at `/captures`. Host output defaults to `./captures/` (gitignored).
- Docker images are tagged `batchstack/sipp:latest` and `batchstack/capture:latest`; build them with
  `./batchstack/docker/build.sh [SIPP_REF]` before using the CLI.
- Docker-backed executors take `network` ("host" default, "bridge", or a named network). Container
  and trace names include a per-run `run_id()`. CLI commands exit 0 on success, 1 when the run fails,
  and 2 for usage or environment errors.

## Dev workflow

```bash
uv venv && uv pip install -e '.[dev]'    # (system python lacks ensurepip; use uv)
.venv/bin/pytest -q                      # unit tests; integration tests auto-skip without Docker
.venv/bin/pytest -m integration          # real containers (needs images built)
batchstack --help
```

## CI

`.github/workflows/ci.yml` runs on GitHub's Ubuntu runners, which use native Docker Engine (the target platform):
- unit tests on Python 3.10, 3.12 and 3.13
- `build.sh`, checks that the images run as the host UID
- `pytest -m integration` with `BATCHSTACK_REQUIRE_DOCKER=1`, so a skip counts as a failure
- a `batchstack run` smoke test against a SIPp UAS

On failure, the test output (pcaps, manifests) is uploaded as the `integration-output` artifact.
GitHub runs steps with `bash -eo pipefail`, so watch for tools with non-zero "success" exits (`sipp -v` exits 99).

## Environment notes

- **Target platform is native Linux** (Docker Engine, host networking). The WSL/Docker Desktop box
  below is just the current dev machine. Design for native Linux first; Docker Desktop should keep
  working, but don't add workarounds that make native Linux worse.
- Primary dev box is WSL2 using **Docker Desktop** through its WSL integration (`docker info` reports
  "Docker Desktop"); it isn't a native engine. `--network host` is the Docker Desktop VM's network: SIPp
  sees itself as 192.168.65.3, and internet traffic is NATed by Docker Desktop. External OPTIONS work
  because servers reply via rport/received. A far end that sends requests to our Contact (e.g. a
  UAS-initiated BYE) won't reach us; see the NAT item in docs/PLAN.md.
- In bridge mode, SIP to external targets breaks because SIPp advertises the container IP in Via/Contact.
- System Python is 3.14 (no ensurepip), so use uv; the package requires Python >= 3.10.

## Gotchas

- Captures run `dumpcap` via `--entrypoint dumpcap`. It's the only binary in the image with capture
  capabilities, so tcpdump and tshark can't capture as the non-root container user.
- Unit tests only check the generated argv. Real behavior is covered by `pytest -m integration`
  (tests/integration/), which skips silently without Docker. Run it after touching executors or Dockerfiles.
- Images bake in the host UID/GID at build time (build.sh). Rebuild if bind-mount files come out owned by root.
- The user is in the `docker` group; a shell started before that change can use `sg docker -c "..."`.
- `run` keeps capturing for `capture_drain` (2s) after SIPp exits. libpcap hands packets to dumpcap
  in batches, so stopping immediately dropped the final 200 OK in a real run. The runner warns
  if the capture has fewer packets than the SIP messages SIPp logged.
- `run` captures in the host network namespace even when SIPp is on a bridge/named network (bridge
  interfaces are visible there). The default filter resolves the target on the host side, because the
  capture container can't use Docker DNS; it falls back to `port N` and adds a manifest warning.
- tshark's `rtp,streams` table starts with Start/End time columns; parse_rtp_streams() locates
  columns relative to the SSRC, not by position. If tshark changes format, regenerate the fixtures:
  `python tests/pcapgen.py /tmp/k.pcap`, then run analysis.tshark_* on it (see tests/test_analysis.py).
- RTP is found heuristically (`--enable-heuristic rtp_udp`), so streams show up even without SDP in
  the capture.
- To eyeball report.html, render it with Playwright's headless Chromium. On the WSL box it needs
  libnspr4/libnss3/libasound2t64 extracted from `apt-get download` debs via LD_LIBRARY_PATH (no sudo).
- The run's capture container is started without `--rm` so `docker logs` can explain dumpcap failures; the
  runner removes it itself. Bump `MANIFEST_SCHEMA` in runner.py if the manifest shape changes.
