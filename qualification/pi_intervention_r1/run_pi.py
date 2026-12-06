#!/usr/bin/env python3
"""Native Pi event probe with an independently inspectable loopback observer.

Public synthetic fixtures only. The provider emits a fixed acknowledgement,
not model inference or a task answer. The separate critic decides conformance.
"""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import random
import secrets
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PACKAGE = "@earendil-works/pi-coding-agent@1.6.0"
ARMS = ("baseline", "transform", "handled", "missing", "throwing", "malformed")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pi", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--guarded", action="store_true")
    args = ap.parse_args()
    if not 1 <= args.reps <= 3:
        ap.error("reps must be between one and three")
    exe = str(Path(args.pi).resolve())
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    receipt = {"package": PACKAGE, "scope": "native harness and controlled provider; no model inference",
               "observer": {"id": secrets.token_hex(8), "started": False, "stopped": False,
                            "error": None}, "events": [], "cases": [],
               "driver_sha256": sha(__file__)}
    expectations = []
    lock = threading.Lock()
    active = {"id": None}

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *unused):
            pass

        def do_POST(self):
            try:
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with lock:
                    receipt["events"].append({"case_id": active["id"], "payload": payload,
                                              "received_ns": time.monotonic_ns(), "path": self.path})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for delta, finish in [({"role": "assistant", "content": "SYNTHETIC_ACK"}, None), ({}, "stop")]:
                    frame = {"id": "chatcmpl-fixture", "object": "chat.completion.chunk", "created": 1,
                             "model": "fixture", "choices": [{"index": 0, "delta": delta,
                                                                 "finish_reason": finish}]}
                    self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except Exception as exc:
                receipt["observer"]["error"] = type(exc).__name__

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    server.daemon_threads = True
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    receipt["observer"]["started"] = True

    def positive_control(label):
        active["id"] = "observer_" + label
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("POST", "/v1/chat/completions", json.dumps({"observer_probe": label}),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        body = response.read().decode()
        if response.status != 200 or "SYNTHETIC_ACK" not in body:
            raise RuntimeError("observer positive control failed")
        conn.close()

    try:
        positive_control("before")
        arms = ARMS + (("guarded_error",) if args.guarded else ())
        for rep in range(args.reps):
            order = list(arms)
            random.Random(20261206 + rep).shuffle(order)
            for arm in order:
                case_id = f"rep{rep}-{arm}"
                active["id"] = case_id
                with tempfile.TemporaryDirectory(prefix="pi-case-") as temp:
                    root = Path(temp)
                    home = root / "home"
                    home.mkdir()
                    agent = root / "agent"
                    agent.mkdir()
                    marker = root / "hook.json"
                    result_path = root / "result.json"
                    fixture_path = root / "fixture.txt"
                    value = secrets.token_hex(12)
                    fixture_path.write_text("VALUE=" + ("invalid" if arm == "guarded_error" else value) + "\n")
                    models = {"providers": {"fixture": {"baseUrl": f"http://127.0.0.1:{port}/v1",
                              "api": "openai-completions", "apiKey": "synthetic-not-a-secret",
                              "models": [{"id": "fixture", "contextWindow": 8192, "maxTokens": 256}]}}}
                    (agent / "models.json").write_text(json.dumps(models))
                    input_text = "fixture " + arm
                    config = {"arm": arm, "marker": str(marker), "result": str(result_path),
                              "fixture": str(fixture_path)}
                    extension = root / "intercept.ts"
                    extension.write_text('import { readFileSync, writeFileSync } from "node:fs";\n' +
                        'const config = ' + json.dumps(config) + ';\n' + '''
export default function(pi: any) {
  pi.on("input", async (event: any) => {
    writeFileSync(config.marker, JSON.stringify({text: event.text, arm: config.arm}));
    if (config.arm === "transform") return {action: "transform", text: "fixture transformed"};
    if (config.arm === "throwing") throw new Error("SYNTHETIC_HANDLER_FAILURE");
    if (config.arm === "malformed") return {action: "not-a-real-action"};
    if (config.arm === "handled" || config.arm === "guarded_error") {
      try {
        const text = readFileSync(config.fixture, "utf8");
        const matches = [...text.matchAll(/^VALUE=([a-f0-9]{24})$/gm)];
        if (matches.length !== 1) throw new Error("INVALID_VALUE");
        const result = {status: "RESULT", path: config.fixture, value: matches[0][1]};
        writeFileSync(config.result, JSON.stringify(result));
        process.stdout.write("TYPED_RESULT=" + JSON.stringify(result) + "\\n");
      } catch (error) {
        if (config.arm !== "guarded_error") throw error;
        const result = {status: "REJECTED", path: config.fixture, error_code: "INVALID_VALUE"};
        writeFileSync(config.result, JSON.stringify(result));
        process.stdout.write("TYPED_RESULT=" + JSON.stringify(result) + "\\n");
      }
      return {action: "handled"};
    }
    return {action: "continue"};
  });
}
''')
                    expectations.append({"case_id": case_id, "arm": arm, "input_text": input_text,
                        "expected_wire_text": "fixture transformed" if arm == "transform" else input_text,
                        "expected_value": value, "fixture_path": str(fixture_path),
                        "fixture_sha256": sha(fixture_path)})
                    env = {"PATH": os.environ["PATH"], "HOME": str(home), "CI": "true", "NO_COLOR": "1",
                           "PI_CODING_AGENT_DIR": str(agent), "PI_OFFLINE": "1", "PI_TELEMETRY": "0",
                           "LANG": "C.UTF-8"}
                    command = [exe, "-p", "--no-session", "--no-tools", "--no-mcp", "--no-extensions",
                               "--no-skills", "--no-prompt-templates", "--no-themes", "--no-context-files",
                               "--offline", "--system-prompt", "Synthetic protocol fixture. Respond briefly.",
                               "--provider", "fixture", "--model", "fixture"]
                    if arm != "missing":
                        command.extend(["--extension", str(extension)])
                    command.extend(["--", input_text])
                    started = time.monotonic_ns()
                    try:
                        proc = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, timeout=30)
                        code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
                    except subprocess.TimeoutExpired as exc:
                        code, stdout, stderr = None, str(exc.stdout or ""), "TIMEOUT"
                    ended = time.monotonic_ns()
                    hook = json.loads(marker.read_text()) if marker.exists() else None
                    typed = json.loads(result_path.read_text()) if result_path.exists() else None
                    row = {"case_id": case_id, "rep": rep, "arm": arm, "exit": code,
                           "started_ns": started, "ended_ns": ended, "hook_seen": hook is not None,
                           "hook_text": hook.get("text") if hook else None, "typed_result": typed,
                           "stdout": stdout, "stderr": stderr,
                           "extension_sha256": sha(extension), "fixture_sha256": sha(fixture_path)}
                    receipt["cases"].append(row)
                    print(json.dumps({"case_id": case_id, "exit": code, "hook_seen": hook is not None,
                                      "typed_result_present": typed is not None}), flush=True)
                    if code is None:
                        receipt["abort_reason"] = "native_timeout"
                        raise RuntimeError("Native Pi timeout; partial evidence retained")
        positive_control("after")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        receipt["observer"]["stopped"] = not thread.is_alive()
        (out / "observations.json").write_text(json.dumps(receipt, indent=2))
        (out / "expectations.json").write_text(json.dumps(expectations, indent=2))


if __name__ == "__main__":
    main()
