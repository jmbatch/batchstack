# SIPp
```bash
# Best for local LAN on Linux hosts
batchstack sipcheck docker 10.0.0.45 \
  --host-network \
  --scenario ./batchstack/sipp_scenarios/options.xml \
  --count 3 --transport u1 --local-port 5060

# Bridge mode (if you *must*, e.g., Docker Desktop on Mac/Windows)
batchstack sipcheck docker --target 192.168.1.50 --no-host-network
```

# Capture
```bash
# foreground single file
batchstack capture start -f 'udp port 5060' --iface any --out-dir ./captures

# Rotate every 60 seconds
batchstack capture start --detach --name cap-sip \
  --filter 'udp port 5060 or portrange 16384-32767' \
  --iface any --rotate-seconds 60 --rotate-count 10
batchstack capture stop cap-sip


batchstack capture start --detach --name cap-sip --filter 'udp port 5060'
batchstack capture stop cap-sip

# No host network (if needed on macOS/Windows Docker Desktop):
batchstack capture start --no-host-network -f 'udp port 5060'
```