# BatchStack — project context

Personal VoIP/network test toolkit. A Python CLI (Typer + Rich) that launches **SIPp** scenarios and
**packet captures** inside Docker containers, plus a small ping sweeper. Started Aug 2025; picked back
up Dec 2026. Roadmap and known issues live in [docs/PLAN.md](docs/PLAN.md).

## Layout

```
batchstack/
  main.py                     Typer root app; mounts sub-apps below
  cli/                        Thin Typer commands (arg parsing + Rich tables only)
    sipcheck.py               `batchstack sipcheck docker <target>`  -> SIPpDockerExecutor
    capture.py                `batchstack capture start|stop`         -> CaptureDockerExecutor
    pingcheck.py              `batchstack pingcheck ping <target>`    -> PingExecutor
    logtest.py                `batchstack logtest log` (logger demo; logger unused elsewhere)
  networktools/               Executors: build a `docker run ...` argv, run via subprocess
    sipp_docker.py            SIPp UAC/UAS executor (current)
    capture_docker.py         tcpdump capture executor + stop_capture_container()
    pingcheck.py              Shells out to `ping -c`, parses summary (Linux output format)
    sipcheck.py               DEAD CODE: commented-out old executor + unused sip_ping_docker()
  docker/
    build.sh                  Builds batchstack/capture and batchstack/sipp images (run from batchstack/)
    sipp/Dockerfile           Multi-stage SIPp build from source (PCAP + SSL), Debian 12 slim
    capture/Dockerfile        tshark/tcpdump image; ENTRYPOINT wrapper execs `tshark "$@"`
  sipp_scenarios/             options.xml (UAC OPTIONS ping), uas_options.xml (UAS 200 OK)
  sipp.dtd                    SIPp scenario DTD (reference only; nothing validates against it)
tests/                        pytest; all tests mock subprocess.run (no Docker needed)
```

## Conventions

- Executors expose `build_command() -> list[str]` (pure, testable) and `run() -> bool`.
  Keep CLI modules thin; put logic in `networktools/`.
- Container paths: scenarios mount read-only at `/scenarios`, SIPp traces at `/traces`,
  captures at `/captures`. Host output defaults to `./captures/` (gitignored).
- Docker images are tagged `batchstack/sipp:latest` and `batchstack/capture:latest`; build them with
  `cd batchstack && ./docker/build.sh [SIPP_REF]` before using the CLI.

## Dev workflow

```bash
uv venv && uv pip install -e . pytest     # (system python lacks ensurepip; use uv)
.venv/bin/pytest -q                       # unit tests, no Docker required
batchstack --help
```

## Environment notes

- Primary dev box is WSL2 with Docker Desktop (Windows). `--network host` behaves differently there
  than on native Linux, and SIP in bridge mode breaks because SIPp advertises the container IP in Via.
- Python 3.14 on the dev box; there is no `requires-python` yet.

## Gotchas (until fixed; see docs/PLAN.md)

- `capture start` is currently broken: the image entrypoint runs tshark, but the executor passes
  tcpdump-style args.
- `sipcheck docker` crashes unless you pass `--scenario`, because the default path is absolute and doesn't exist.
- The tests only check that certain substrings appear in the argv. They don't prove the command works.
