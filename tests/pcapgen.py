"""
Build small raw-IP pcaps with known content (no dependencies), so analysis can be checked
against real tshark: an OPTIONS exchange, a rejected INVITE with a retransmission, and two
RTP streams, one with 3 lost packets and added jitter, one clean.
"""
import random
import socket
import struct
import sys

A, B = "10.1.0.10", "10.1.0.20"
T0 = 1797000000.0
LOST = {50, 51, 52}


def ip_udp(src, sport, dst, dport, payload):
    udp = struct.pack("!HHHH", sport, dport, 8 + len(payload), 0) + payload
    hdr = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0,
                      socket.inet_aton(src), socket.inet_aton(dst))
    return hdr + udp


def sip(first_line, call_id, cseq, extra="", body=""):
    via = f"Via: SIP/2.0/UDP {A}:5061;branch=z9hG4bK-{call_id}"
    hdrs = [first_line, via, f"From: <sip:a@{A}>;tag=1", f"To: <sip:b@{B}>", f"Call-ID: {call_id}",
            f"CSeq: {cseq}", "Max-Forwards: 70"] + ([extra] if extra else [])
    if body:
        hdrs.append("Content-Type: application/sdp")
    hdrs.append(f"Content-Length: {len(body)}")
    return ("\r\n".join(hdrs) + "\r\n\r\n" + body).encode()


SDP = (f"v=0\r\no=- 1 1 IN IP4 {A}\r\ns=-\r\nc=IN IP4 {A}\r\nt=0 0\r\n"
       "m=audio 40000 RTP/AVP 0\r\na=rtpmap:0 PCMU/8000\r\n")


def rtp(seq, ssrc):
    return struct.pack("!BBHII", 0x80, 0, seq, 160 * seq, ssrc) + b"\xff" * 160


def packets():
    rng = random.Random(7)
    out = [
        (T0, ip_udp(A, 5061, B, 5060, sip(f"OPTIONS sip:{B}:5060 SIP/2.0", "call-1@test", "1 OPTIONS"))),
        (T0 + 0.0125, ip_udp(B, 5060, A, 5061, sip("SIP/2.0 200 OK", "call-1@test", "1 OPTIONS"))),
        (T0 + 0.1, ip_udp(A, 5061, B, 5060, sip(f"INVITE sip:b@{B} SIP/2.0", "call-2@test", "1 INVITE", body=SDP))),
        (T0 + 0.6, ip_udp(A, 5061, B, 5060, sip(f"INVITE sip:b@{B} SIP/2.0", "call-2@test", "1 INVITE", body=SDP))),
        (T0 + 0.65, ip_udp(B, 5060, A, 5061, sip("SIP/2.0 100 Trying", "call-2@test", "1 INVITE"))),
        (T0 + 0.8, ip_udp(B, 5060, A, 5061, sip("SIP/2.0 486 Busy Here", "call-2@test", "1 INVITE"))),
        (T0 + 0.81, ip_udp(A, 5061, B, 5060, sip(f"ACK sip:b@{B} SIP/2.0", "call-2@test", "1 ACK"))),
    ]
    for i in range(250):                   # 5 s of 20 ms PCMU each way
        if i not in LOST:
            jitter = rng.uniform(0, 0.008) if 100 <= i < 150 else 0.0
            out.append((T0 + 1 + i * 0.02 + jitter, ip_udp(A, 40000, B, 50000, rtp(1000 + i, 0x1234ABCD))))
        out.append((T0 + 1.005 + i * 0.02, ip_udp(B, 50000, A, 40000, rtp(5000 + i, 0x99887766))))
    return sorted(out, key=lambda p: p[0])


def write_pcap(path):
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 101))  # LINKTYPE_RAW
        for t, data in packets():
            sec = int(t)
            usec = int(round((t - sec) * 1e6))
            f.write(struct.pack("<IIII", sec, usec, len(data), len(data)) + data)


if __name__ == "__main__":
    write_pcap(sys.argv[1])
