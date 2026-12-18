"""Small subset of the Zabbix sender protocol: uncompressed JSON, no TLS."""
import json
import re
import socket
import struct
import time

HEADER = b"ZBXD\x01"
MAX_PAYLOAD = 1_000_000


def recv_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise ConnectionError("Incomplete Zabbix packet")
        data.extend(part)
    return bytes(data)


def receive(sock):
    header = recv_exact(sock, 13)
    if header[:5] != HEADER:
        raise ValueError("Unsupported Zabbix protocol header")
    size = struct.unpack("<Q", header[5:])[0]
    if size > MAX_PAYLOAD:
        raise ValueError("Packet too large")
    return json.loads(recv_exact(sock, size))


def transmit(sock, payload):
    data = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
    if len(data) > MAX_PAYLOAD:
        raise ValueError("Packet too large")
    sock.sendall(HEADER + struct.pack("<Q", len(data)) + data)


def send_metrics(address, port, host, metrics, clock=None):
    if not metrics:
        raise ValueError("No metrics to send")
    clock = int(time.time()) if clock is None else clock
    rows = [{"host": host, "key": key, "value": str(value), "clock": clock}
            for key, value in metrics.items()]
    with socket.create_connection((address, port), timeout=5) as conn:
        transmit(conn, {"request": "sender data", "data": rows})
        reply = receive(conn)
    match = re.search(r"processed:\s*(\d+);\s*failed:\s*(\d+);\s*total:\s*(\d+)", reply.get("info", ""))
    if reply.get("response") != "success" or not match or tuple(map(int, match.groups())) != (len(rows), 0, len(rows)):
        raise RuntimeError(f"Zabbix did not accept all metrics: {reply}")
    return reply
