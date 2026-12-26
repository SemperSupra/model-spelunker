"""Native nginx experiment; loopback synthetic work, no inference or task score."""
from __future__ import annotations
import argparse
import hashlib
import http.client
import json
import pathlib
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ARMS = ("client_abort_off", "client_abort_on", "upstream_timeout_on")
TIMED_OFFSETS_NS = (250_000_000, 1_000_000_000, 2_000_000_000)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def wait_until(predicate, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise RuntimeError("bounded observation did not arrive")

def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

def get(port, path, timeout=5):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()

def run_case(nginx, rep, arm):
    events = []
    mutex = threading.Lock()
    first_started = threading.Event()
    release_first = threading.Event()
    first_ended = threading.Event()

    def event(kind, request_id):
        with mutex:
            stamp = time.monotonic_ns()
            events.append({"kind": kind, "request_id": request_id, "ns": stamp})
            return stamp

    class Worker(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def do_GET(self):
            query = parse_qs(urlsplit(self.path).query)
            request_id = query.get("id", [""])[0]
            if urlsplit(self.path).path != "/work" or not request_id:
                self.send_error(404)
                return
            event("begin", request_id)
            if request_id == "first":
                first_started.set()
                if not release_first.wait(8):
                    event("fixture_deadline", request_id)
            # Work terminal event is deliberately distinct from HTTP transport.
            event("end", request_id)
            if request_id == "first":
                first_ended.set()
            try:
                payload = b"SYNTHETIC_COMPLETED"
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

    worker = ThreadingHTTPServer(("127.0.0.1", 0), Worker)
    thread = threading.Thread(target=worker.serve_forever, daemon=True)
    thread.start()
    process = None
    first = None
    with tempfile.TemporaryDirectory(prefix="rep-capacity-nginx-") as directory:
        root = pathlib.Path(directory)
        gate_port = free_port()
        ignore = "off" if arm == "client_abort_off" else "on"
        read_timeout = "1s" if arm == "upstream_timeout_on" else "6s"
        config = f"""
daemon off;
worker_processes 1;
pid {root}/nginx.pid;
error_log {root}/error.log notice;
events {{ worker_connections 64; }}
http {{
    access_log {root}/access.log;
    limit_conn_zone $server_name zone=one:32k;
    server {{
        listen 127.0.0.1:{gate_port};
        server_name fixture;
        location = /ready {{ return 200 'ready'; }}
        location = /work {{
            limit_conn one 1;
            limit_conn_status 429;
            proxy_ignore_client_abort {ignore};
            proxy_connect_timeout 1s;
            proxy_send_timeout 2s;
            proxy_read_timeout {read_timeout};
            proxy_buffering off;
            proxy_pass http://127.0.0.1:{worker.server_port};
        }}
    }}
}}
"""
        config_path = root / "nginx.conf"
        config_path.write_text(config)
        test = subprocess.run([nginx, "-t", "-p", str(root), "-c", str(config_path)],
                              capture_output=True, text=True, timeout=10)
        if test.returncode:
            raise RuntimeError("nginx configuration rejected: " + test.stderr)
        output = root / "process.log"
        with output.open("w") as log:
            process = subprocess.Popen([nginx, "-p", str(root), "-c", str(config_path)],
                                       stdout=log, stderr=subprocess.STDOUT)
            row = {"rep": rep, "arm": arm, "ignore_client_abort": ignore,
                   "proxy_read_timeout": read_timeout, "config_sha256": digest(config.encode()), "config": config,
                   "events": events, "probe_statuses": [], "error": None,
                   "planned_probe_offsets_ns": list(TIMED_OFFSETS_NS) if arm == "client_abort_on" else [0]}
            try:
                def ready():
                    if process.poll() is not None:
                        raise RuntimeError("nginx terminated before readiness")
                    try:
                        return get(gate_port, "/ready", 0.2) == 200
                    except OSError:
                        return False
                wait_until(ready)
                # Two independent preflight observations see the same ready gate.
                row["preflight_statuses"] = [get(gate_port, "/ready"), get(gate_port, "/ready")]
                first = socket.create_connection(("127.0.0.1", gate_port), timeout=5)
                first.sendall(b"GET /work?id=first HTTP/1.1\r\nHost: fixture\r\nConnection: close\r\n\r\n")
                if not first_started.wait(3):
                    raise RuntimeError("first request never reached native backend")
                event("first_observed_running", "driver")
                if arm == "upstream_timeout_on":
                    response = b""
                    while b"\r\n" not in response:
                        chunk = first.recv(4096)
                        if not chunk:
                            break
                        response += chunk
                    row["first_transport_status"] = int(response.split(b" ", 2)[1])
                    event("proxy_timeout_observed", "driver")
                else:
                    first.shutdown(socket.SHUT_RDWR)
                    first.close()
                    first = None
                    closed_ns = event("client_closed", "driver")
                    if arm == "client_abort_off":
                        def terminated():
                            p = root / "access.log"
                            return p.exists() and "/work?id=first" in p.read_text()
                        wait_until(terminated)
                        event("proxy_request_terminal_observed", "driver")
                probes = 3 if arm == "client_abort_on" else 1
                for index in range(probes):
                    request_id = f"peer{index}"
                    planned = row["planned_probe_offsets_ns"][index]
                    if arm == "client_abort_on":
                        target = closed_ns + planned
                        while True:
                            remaining = target - time.monotonic_ns()
                            if remaining <= 0:
                                break
                            time.sleep(min(remaining / 1_000_000_000, 0.05))
                    send_ns = event("peer_send", request_id)
                    status = get(gate_port, "/work?id=" + request_id)
                    response_ns = event("peer_response_observed", request_id)
                    row["probe_statuses"].append({"id": request_id, "status": status,
                        "planned_offset_ns": planned, "send_ns": send_ns, "response_ns": response_ns})
                row["backend_running_before_release"] = not first_ended.is_set()
                event("release_first", "driver")
                release_first.set()
                if not first_ended.wait(3):
                    raise RuntimeError("backend failed to finish after explicit release")
                def first_logged():
                    p = root / "access.log"
                    return p.exists() and "/work?id=first" in p.read_text()
                wait_until(first_logged)
                row["after_terminal_status"] = get(gate_port, "/work?id=after")
                event("after_response_observed", "driver")
            except Exception as exc:
                row["error"] = type(exc).__name__ + ": " + str(exc)
            finally:
                release_first.set()
                first_ended.wait(2)
                if first is not None:
                    first.close()
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2)
                row["access_log"] = (root / "access.log").read_text() if (root / "access.log").exists() else ""
                row["error_log"] = (root / "error.log").read_text() if (root / "error.log").exists() else ""
        worker.shutdown()
        worker.server_close()
        thread.join(timeout=2)
    return row

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=pathlib.Path)
    args = parser.parse_args()
    nginx = shutil.which("nginx")
    if not nginx:
        raise SystemExit("nginx absent; native validation NOT_RUN")
    version = subprocess.run([nginx, "-V"], capture_output=True, text=True, timeout=10)
    if version.returncode:
        raise SystemExit("nginx version acquisition failed")
    receipt = {"schema": "rep-capacity-native-ingress-r1", "kind": "native-nginx-synthetic-backend",
               "model_inference": False, "nginx_version": version.stderr.strip(),
               "nginx_sha256": digest(pathlib.Path(nginx).read_bytes()),
               "cases": []}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # A bounded Latin rotation reduces fixed-order environmental confounding.
    for rep in range(3):
        order = ARMS[rep:] + ARMS[:rep]
        for arm in order:
            row = run_case(nginx, rep + 1, arm)
            receipt["cases"].append(row)
            args.out.write_text(json.dumps(receipt, indent=2) + "\n")
            print(json.dumps({"rep": row["rep"], "arm": arm, "error": row["error"],
                              "probe_statuses": row["probe_statuses"]}), flush=True)
    if any(row["error"] for row in receipt["cases"]):
        raise SystemExit("native experiment infrastructure/driver failure; inspect retained receipt")

if __name__ == "__main__":
    main()

