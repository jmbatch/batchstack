# BatchStack — Review & Roadmap

_Written 2026-12-11 after a full read-through of the repo at `c567751`._

## Where it stands

The core idea holds up: a single CLI that runs SIPp and packet captures in pinned, reproducible
containers, so you don't have to install SIPp or Wireshark on each host. The structure is sound too.
Typer handles the CLI, executor classes build each `docker run` command, and those commands are easy
to unit-test. However, **neither headline feature works end-to-end today**. All 6 tests still pass,
because they only check that certain substrings appear in the generated argv.

---

## Part 1 — Issues found

### P0: Broken (blocks the core use cases)

| # | Issue | Where |
|---|-------|-------|
| 1 | **Capture runs the wrong binary.** The image's ENTRYPOINT is `capture-wrapper.sh`, which runs `exec tshark "$@"`. The executor passes `tcpdump -i any -U -n ...` as arguments, so the container actually runs `tshark tcpdump -i ...`. tshark reads `tcpdump` as part of the capture filter, and its `-U` flag expects a tap name, so the command fails. Even calling tcpdump directly wouldn't work: tcpdump runs as non-root `captureuser`, and only `dumpcap` has file capabilities. | [capture_docker.py:67](../batchstack/networktools/capture_docker.py#L67), [capture-wrapper.sh](../batchstack/docker/capture/capture-wrapper.sh), [capture/Dockerfile:27](../batchstack/docker/capture/Dockerfile#L27) |
| 2 | **Capture rotation builds a broken argv.** When `snaplen=0`, the argv includes `"-s", ""`. Empty strings are filtered out afterwards, which leaves a dangling `-s` that swallows `-G` (verified: `... -n -s -G 60 ...`). | [capture_docker.py:92](../batchstack/networktools/capture_docker.py#L92) |
| 3 | **Captures are saved as `.pcapng` even though tcpdump writes classic pcap.** Wireshark can still open them, but the file extension is wrong. | [capture_docker.py:33](../batchstack/networktools/capture_docker.py#L33) |
| 4 | **The default `--scenario` crashes.** The default is `/sipp_scenarios/options.xml`, an absolute path that doesn't exist, so the command dies with a `FileNotFoundError` traceback (verified). The scenarios also aren't packaged with the Python package, so there's no reliable way to locate them. | [cli/sipcheck.py:12](../batchstack/cli/sipcheck.py#L12) |
| 5 | **The OPTIONS scenario sets `retrans="3"`.** For UDP, `retrans` is in milliseconds, so SIPp retransmits after 3 ms instead of the RFC 3261 T1 value of 500 ms. The request is also missing `Max-Forwards`, which RFC 3261 requires, and some proxies reject it. | [options.xml:23](../batchstack/sipp_scenarios/options.xml#L23) |
| 6 | **SIP in bridge mode (the `sipcheck` default) is broken.** SIPp advertises the container's private IP in Via and Contact, and no ports are published, so responses never come back. The CLI defaults to bridge mode while the README recommends host mode. | [cli/sipcheck.py:17](../batchstack/cli/sipcheck.py#L17) |

### P1: Correctness and usability

- **Commands always exit 0**, even when they fail, so you can't script them or use them in CI.
- **The SIPp screen UI is inherited** by the subprocess. `-nostdin` and `-trace_stat` are never passed, and no stats are collected, so "OK" only means SIPp's exit code was 0.
- **`--caller` maps to `-s`**, which sets `[service]` (the user part of the Request-URI), not the From user. The help text is wrong. `-d 6000` also has no effect on OPTIONS.
- **Trace files are always named `options_*`**, whatever scenario you run, and each run overwrites the previous run's files.
- **Container names are fixed** (`sipp_uac`/`sipp_uas`). Two runs at the same time collide, and a leftover container blocks the next run.
- **There's no UAS command**, even though `uas_options.xml` exists and the executor supports `is_uac=False`.
- **SIPp traces are written by `sippuser`**, whose UID may not match yours. The capture image sets UID/GID through build args, but the SIPp image doesn't.
- **Missing Docker or images aren't detected**: no check for `docker` being installed, the image existing, or the daemon running.
- **NAT / advertised address** (found 2026-12-12): on Docker Desktop, SIPp's Via and Contact carry
  the VM address 192.168.65.3. OPTIONS still work via rport/received, but anything that relies on the
  far end reaching our Contact will fail (UAS-sent BYE, re-INVITE, NOTIFY). This needs to be in place
  before call scenarios in Phase 4. On native Linux (the target platform) SIPp sees the real
  interface IP, so this only matters behind a NAT router or on Docker Desktop: add `--public-ip`/`--public-port` and fill them into scenario
  Via/Contact (SIPp `-i` only binds), or use a native engine. Also consider rport in scenario Via.
- **TLS (`l1`) is advertised but can't work**, because there's no way to pass `-tls_cert`/`-tls_key`.
- **`pingcheck` has several problems.** It pings sequentially, so a `/24` takes minutes and a `/16` runs for hours. `--verbose` is ignored. The output parsing only works on Linux.
- **The command names are awkward**: `sipcheck docker`, `pingcheck ping`, `logtest log`.

### P2: Hygiene

- `networktools/sipcheck.py` is dead code: a commented-out class and an unused, buggy `sip_ping_docker()`.
- `logger.py` exists, but everything prints with `print()`. `test_logger.py` at the repo root is empty, and `notes.txt` is a scratch log.
- `pyproject.toml` has no `[build-system]`, `requires-python`, or package-data entry. It depends on `typer[all]` (that extra is gone in newer Typer) and still has the placeholder email. `requirements.txt` duplicates and contradicts it.
- `build.sh` and `build-all.sh` use paths relative to the directory you run them from. SIPp is built from an unpinned `master` with a full `git clone`. Both images run `apt-get upgrade`, so builds aren't reproducible.
- No linting, type checking, CI, or integration tests. The README has no install or build steps, and its example `sipcheck docker --target ...` doesn't match the CLI, where target is a positional argument.

---

## Part 2 — Roadmap

### Phase 0: Make it work (≈1–2 sessions) — ✅ done on `fix/phase-0`; images build and integration tests pass on real Docker (2026-12-11)

Done: all six P0 items. From P1: exit codes, Docker preflight, `-nostdin`, `--caller` renamed
to `--service`, per-run trace and container names, a `uas` command, and SIPp UID/GID. From P2:
dead code and scratch files removed, packaging fixed, `build.sh` works from any directory, SIPp pinned to v3.7.9
(built with its vendored pugixml submodule).
Still open from P1: TLS cert flags (use `--sipp-arg` for now), concurrent `pingcheck`, and command renames (Phase 1).

Goal: `capture start` and `sipcheck` both work against a real target.

1. **Capture**: make `dumpcap` the only capture engine. It's already set up with capabilities, writes
   real pcapng, and supports `-b duration:N -b files:N` ring buffers. Rework the entrypoint so it runs
   whatever binary is passed to it, or call it explicitly with `--entrypoint`. Remove the hand-built
   rotation branch.
2. **SIPp**: ship the scenarios as package data and resolve them by name
   (`--scenario options` or a path). Default to host networking. Add `-nostdin`. Generate trace
   names per run and container names per run. Fix `--caller`.
3. Fix `options.xml` (set `retrans`, add `Max-Forwards`).
4. Make commands exit non-zero on failure. Check for Docker and the images first, and print a helpful error if they're missing.
5. Delete the dead code and scratch files. Fix `pyproject.toml` and drop `requirements.txt`. Make `build.sh` work from any directory. Pin SIPp to a release tag.

### Phase 1: Solid foundation

- **Switch to the Docker SDK (`docker` Python package)** instead of shelling out. This gives structured
  errors, log streaming, `wait()` exit codes, and labels such as `batchstack.run-id`, which make
  `capture list` and `capture stop --all` simple. Keep `build_command()`-style pure functions so the
  code stays testable.
- **Add a typed config** using Pydantic models and a `batchstack.toml` with named targets and profiles
  (for example `targets.pbx = { host = "10.0.0.45", transport = "udp", port = 5060 }`). CLI flags override the config.
- **Rename commands**: `batchstack sip run`, `batchstack sip serve` (UAS), `batchstack capture start|stop|list`,
  `batchstack net ping`.
- **Tooling**: ruff, mypy, pre-commit, and GitHub Actions for lint, unit tests, and an image build.
  ✅ GitHub Actions done (2026-12-12): unit matrix plus native-Linux image build, integration tests and a CLI smoke test.
  ruff, mypy and pre-commit are still open.
- **Integration tests**: a pytest marker that starts a SIPp UAS container and a UAC container on a
  private Docker network and checks that OPTIONS gets a 200. This is the test that would have caught the P0 bugs.

### Phase 2: The killer feature — orchestrated test runs — ✅ done on `feat/run-command` (2026-12-11)

Implemented as described below. Response-time percentiles come from SIPp's short-message trace,
which has microsecond timestamps; the stats CSV's own response times only have millisecond
resolution. Not done yet: JUnit output (moved to Phase 3), and `runs list` / `runs show` commands.

The value of having SIPp and capture in one tool is running them together. Add a command like this:

```bash
batchstack run basic-call --target pbx --capture "sip or rtp" --calls 10 --rate 2
```

It would:
1. Create a run directory: `runs/2026-12-11T20-15-03_basic-call/`.
2. Start a capture filtered to the target, and wait until dumpcap is actually capturing.
3. Run the SIPp scenario with `-trace_stat`, `-trace_rtt`, `-trace_err`, and `-trace_shortmsg`.
4. Stop the capture and collect every artifact.
5. Write a `manifest.json` with the exact commands, image digests, versions, parameters, and pass/fail result.
6. Print a summary table showing calls attempted, succeeded, and failed, response-time percentiles, and unexpected responses.

This makes every test reproducible and easy to share.

### Phase 3: Analysis and reporting — ✅ mostly done on `feat/phase-3-analysis` (2026-12-21)

Done: tshark SIP extraction and RTP stream analysis (heuristic, verified against a generated pcap
with known loss), `report.html` with inline-SVG ladder diagrams, JUnit (`run --junit`, `runs junit`),
and `runs list|show|report`. Not done: `-z voip,calls`. Per-call outcomes come from Call-ID grouping
instead, which works for any scenario. `--json` exists on `run` and `runs show` but not on every command.
RTP analysis has only been tested on generated traffic, because no bundled scenario sends RTP yet (Phase 4).

- **Post-process pcaps with tshark** (running in the capture image):
  `-z sip,stat`, `-z voip,calls`, and `-z rtp,streams` give per-call outcomes plus RTP jitter, loss, and sequence errors.
- **SIP ladder diagrams**: build a Mermaid sequence diagram from the capture and embed it in a single-file
  **HTML report**, `runs/<id>/report.html`, alongside the stats.
- **Machine-readable output**: add `--json` to every command, and JUnit XML for `run`, so CI systems
  can show pass/fail per scenario.

### Phase 4: Scenario library and generation

- **Curated, tested scenarios**: OPTIONS ping, REGISTER with digest auth, basic call (UAC/UAS),
  early media (183 + SDP), CANCEL, re-INVITE/hold, REFER, and a call with RTP using SIPp `rtp_stream`
  or `-rtp_echo`.
- **Templating**: use Jinja2 to fill in headers, codecs, and SDP, plus `-inf` CSV injection for per-call
  users and credentials. `batchstack scenario new --flow "INVITE>100>180>200>ACK>BYE"` would generate
  scenario XML from a stick-diagram flow.
- **Validate scenarios against `sipp.dtd`** (lxml) before launching a container.
- **TLS support**: `batchstack certs gen` creates a self-signed CA and leaf certificate, which are mounted for `l1`/`ln` transports.

### Phase 5: Advanced and stretch ideas

- **Self-contained lab**: a `docker compose` profile with Kamailio and/or Asterisk/FreeSWITCH, so you
  can run full call scenarios with no external PBX. It doubles as the integration-test target.
- **Load testing**: `-rate_increase` ramps with live stats streamed to a Rich live dashboard. Optionally
  export Prometheus metrics, which let Grafana graph long soak tests.
- **Remote capture**: run `ssh host tcpdump -w -` and stream the output into a local pcap, or use Docker
  contexts to run the capture container on the SBC or PBX host. Optionally send HEP to Homer through heplify.
- **Image supply chain**: multi-arch buildx images published to GHCR with pinned SIPp versions, an SBOM,
  and a Trivy scan in CI. The CLI would pull images by digest instead of requiring local builds.
- **Native fallback backend**: if `sipp` and `dumpcap` are installed locally, run them directly. This
  avoids Docker networking limits, especially on WSL2 and Docker Desktop.

---

## Recommended next step

Do **Phase 0** in one PR, adding an integration test (UAS container ↔ UAC container) as you go so the
fixes are proven. Then go straight to the **Phase 2 `run` command**. That command turns this from a
pair of wrappers into a tool that's actually worth having, and Phase 1 work can be done along the way as it's needed.
