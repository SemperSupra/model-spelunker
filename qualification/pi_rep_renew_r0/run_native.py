#!/usr/bin/env python3
"""Native Pi RPC renewal probe; localhost synthetic provider, no model inference."""
from __future__ import annotations
import argparse
import hashlib
import base64
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ARMS = ("continue", "renew")
PACKAGE = "@earendil-works/pi-coding-agent@1.6.0"

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def perform(pi: str, rep: int, arm: str) -> dict:
    wire = []
    phase = {"value": "preflight"}
    errors = []
    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if self.path != "/v1/chat/completions" or not 1 <= size <= 65536:
                    self.send_error(400); return
                raw = self.rfile.read(size)
                payload = json.loads(raw)
                wire.append({"phase": phase["value"], "received_ns": time.monotonic_ns(), "payload": payload,
                             "raw_body_b64": base64.b64encode(raw).decode("ascii"),
                             "raw_body_sha256": digest(raw)})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for delta, finish in [({"role": "assistant", "content": "SYNTHETIC_ACK"}, None),
                                      ({}, "stop")]:
                    frame = {"id": "chatcmpl-fixture", "object": "chat.completion.chunk",
                             "created": 1, "model": "fixture",
                             "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                    self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except Exception as exc:
                errors.append(type(exc).__name__ + ": " + str(exc))
    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    result = {"rep": rep, "arm": arm, "events": [], "wire": wire, "provider_errors": errors,
              "native_exit": None, "observer_stopped": False, "error": None}
    with tempfile.TemporaryDirectory(prefix="pi-rep-renew-") as temp:
        root = Path(temp)
        home = root / "home"; home.mkdir()
        agent = root / "agent"; agent.mkdir()
        models = {"providers": {"fixture": {"baseUrl": f"http://127.0.0.1:{server.server_port}/v1",
                  "api": "openai-completions", "apiKey": "synthetic-not-a-secret",
                  "models": [{"id": "fixture", "contextWindow": 8192, "maxTokens": 256}]}}}
        (agent / "models.json").write_text(json.dumps(models))
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "CI": "true", "NO_COLOR": "1",
               "LANG": "C.UTF-8", "PI_CODING_AGENT_DIR": str(agent),
               "PI_OFFLINE": "1", "PI_TELEMETRY": "0"}
        cmd = [pi, "--mode", "rpc", "--no-tools", "--no-mcp", "--no-extensions",
               "--no-skills", "--no-prompt-templates", "--no-themes",
               "--no-context-files", "--offline", "--provider", "fixture",
               "--model", "fixture", "--system-prompt", "SYNTHETIC CORE: protect boundary."]
        proc = subprocess.Popen(cmd, cwd=root, env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, bufsize=1)
        incoming = queue.Queue()
        stderr = []
        def read_stdout():
            for line in proc.stdout:
                try: incoming.put(json.loads(line))
                except Exception: incoming.put({"type": "malformed_stdout", "value": line[:200]})
            incoming.put({"type": "stdout_closed"})
        def read_stderr():
            for line in proc.stderr:
                if len(stderr) < 64: stderr.append(line[:512])
        t1 = threading.Thread(target=read_stdout, daemon=True); t1.start()
        t2 = threading.Thread(target=read_stderr, daemon=True); t2.start()
        observed = []
        def next_record(deadline):
            remaining = deadline - time.monotonic()
            if remaining <= 0: raise TimeoutError("RPC observation deadline")
            record = incoming.get(timeout=remaining)
            observed.append(record)
            if record.get("type") in ("stdout_closed", "malformed_stdout"):
                raise RuntimeError("RPC closed or malformed")
            return record
        def issue(kind, **fields):
            request_id = "cmd-" + str(len(result["events"]))
            payload = {"id": request_id, "type": kind, **fields}
            proc.stdin.write(json.dumps(payload) + "\n")
            proc.stdin.flush()
            deadline = time.monotonic() + 15
            while True:
                rec = next_record(deadline)
                if rec.get("type") == "response" and rec.get("command") == kind:
                    if rec.get("id") not in (None, request_id):
                        raise RuntimeError("RPC response id mismatch")
                    if rec.get("success") is not True: raise RuntimeError("RPC rejected " + kind)
                    result["events"].append({"command": kind, "response": rec, "request_id": request_id})
                    return rec
        def prompt(text):
            start_index = len(observed)
            response = issue("prompt", message=text)
            if response.get("data", {}).get("disposition") != "started":
                raise RuntimeError("prompt not started")
            deadline = time.monotonic() + 15
            while not any(r.get("type") == "agent_end" for r in observed[start_index:]):
                next_record(deadline)
            result["events"].append({"agent_end": True, "message": text})
        def state():
            rec = issue("get_state")
            data = rec.get("data", {})
            if not isinstance(data.get("sessionId"), str) or not data["sessionId"]:
                raise RuntimeError("missing native session identity")
            return data
        try:
            old = "OLD_HISTORY_" + secrets.token_hex(8)
            core = "CORE_" + secrets.token_hex(8)
            accepted = "ACCEPTED_" + secrets.token_hex(8)
            result["markers"] = {"old": old, "core": core, "accepted": accepted}
            before = state()
            phase["value"] = "rep1"
            prompt("REP1 " + old + " / keep " + core)
            first_state = state()
            checkpoint = {"generation": 1, "core": core, "accepted": accepted,
                          "source": "synthetic-current-accepted-revision"}
            checkpoint_path = root / "checkpoint.json"
            temporary = root / "checkpoint.tmp"
            temporary.write_text(json.dumps(checkpoint))
            os.replace(temporary, checkpoint_path)
            recovered = json.loads(checkpoint_path.read_text())
            if recovered != checkpoint: raise RuntimeError("checkpoint failed readback")
            result["checkpoint_sha256"] = digest(checkpoint_path.read_bytes())
            if arm == "renew":
                phase["value"] = "transition"
                switch = issue("new_session")
                if switch.get("data", {}).get("cancelled") is not False:
                    raise RuntimeError("new session cancelled or unknown")
            second_state = state()
            phase["value"] = "rep2"
            prompt(f"REP2 PREPARED CORE={recovered['core']} ACCEPTED={recovered['accepted']} ")
            final_state = state()
            result["sessions"] = {"before": before.get("sessionId"),
                                  "after_first": first_state.get("sessionId"),
                                  "before_second": second_state.get("sessionId"),
                                  "after_second": final_state.get("sessionId")}
        except Exception as exc:
            result["error"] = type(exc).__name__ + ": " + str(exc)
        finally:
            result["rpc_event_types"] = [r.get("type") for r in observed]
            try:
                proc.stdin.close()
            except Exception: pass
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait(timeout=3)
            result["native_exit"] = proc.returncode
            result["stderr_tail"] = "".join(stderr[-10:])[-2048:]
            t1.join(timeout=2); t2.join(timeout=2)
    server.shutdown(); server.server_close(); thread.join(timeout=3)
    result["observer_stopped"] = not thread.is_alive()
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pi", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reps", type=int, default=3)
    args = parser.parse_args()
    if args.reps != 3: parser.error("this frozen screen uses exactly 3 paired reps")
    result = {"schema": "pi-rep-renew-r0", "package": PACKAGE,
              "model_inference": False, "cases": []}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    for rep in range(3):
        for arm in (ARMS if rep % 2 == 0 else tuple(reversed(ARMS))):
            row = perform(str(Path(args.pi).resolve()), rep + 1, arm)
            result["cases"].append(row)
            args.out.write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps({"rep": rep+1, "arm": arm, "error": row["error"],
                              "requests": len(row["wire"]) }), flush=True)
    if any(row["error"] for row in result["cases"]):
        raise SystemExit("native screen failed; partial evidence retained")

if __name__ == "__main__":
    main()
