"""Runs the real CLI/driver processes against an in-process stand-in for the backend API."""
import importlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


class FakeBackend(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, code=200):
        ok = code == 200
        body = json.dumps({"success": ok, "data": data} if ok else {"success": False, "error": data}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_call(self, method):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        state = self.server.state
        call = f"{method} {self.path}"
        if self.path != "/api/graph/project/list":
            state["calls"].append(call)
            state["langs"].add(self.headers.get("Accept-Language"))
        if call == state.get("fail_on"):
            return self.reply("boom", 500)
        if call == "POST /api/simulation/start":
            state["start"] = json.loads(body)
        if call == "POST /api/simulation/close-env":
            state["closed"] = True
        if call == "POST /api/report/generate" and not state.get("closed"):
            return self.reply("Simulation is still active", 409)
        if call == "GET /api/graph/project/p1":
            return self.reply({"graph_id": "g1" if "POST /api/graph/build" in state["calls"] else None})
        if call == "GET /api/simulation/s1/run-status":
            # Like the real backend: still "running" after the last round, until close-env.
            return self.reply({"runner_status": "completed" if state.get("closed") else "running",
                               "current_round": 3, "total_rounds": 3, "total_actions_count": 9,
                               "twitter_running": False, "reddit_running": False,
                               "twitter_completed": True, "reddit_completed": True})
        answers = {
            "GET /api/graph/project/list": [],
            "POST /api/graph/ontology/generate": {"project_id": "p1"},
            "POST /api/graph/build": {"task_id": "t1"},
            "GET /api/graph/task/t1": {"status": "completed", "progress": 100},
            "POST /api/simulation/create": {"simulation_id": "s1"},
            "POST /api/simulation/prepare": {"task_id": "t2", "already_prepared": False},
            "POST /api/simulation/prepare/status": {"status": "ready", "progress": 100},
            "POST /api/simulation/start": {"runner_status": "running"},
            "POST /api/simulation/close-env": {},
            "POST /api/report/generate": {"task_id": "t3"},
            "POST /api/report/generate/status": {"status": "completed", "report_id": "r1"},
            "GET /api/report/r1": {"markdown_content": "# Report\nok"},
            "POST /api/report/chat": {"response": "because"},
        }
        return self.reply(answers[call]) if call in answers else self.reply(f"unexpected {call}", 404)

    def do_GET(self):
        self.handle_call("GET")

    def do_POST(self):
        self.handle_call("POST")


@pytest.fixture
def env(tmp_path, monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeBackend)
    server.state = {"calls": [], "langs": set()}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("MIROFISH_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("MIROFISH_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("MIROFISH_POLL_SECONDS", "0.05")
    from mirofish_mcp import core
    yield importlib.reload(core), server.state
    server.shutdown()
    server.server_close()


def wait(core, job_id, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = core.status(job_id)
        if s["status"] != "running":
            return s
        time.sleep(0.1)
    pytest.fail(f"job did not finish: {s}")


def test_full_run_produces_report(env):
    core, state = env
    job = core.start_job("what happens?", seed_text="some news", max_rounds=3)
    assert wait(core, job["id"])["status"] == "completed"
    assert core.report(job["id"]) == "# Report\nok"
    assert core.chat(job["id"], "why?")["response"] == "because"
    assert state["start"]["max_rounds"] == 3
    assert state["langs"] == {"en"}
    # status() was polled throughout, and must never have started a second driver
    assert state["calls"].count("POST /api/graph/ontology/generate") == 1
    assert state["calls"].count("POST /api/simulation/start") == 1


def test_backend_error_fails_the_job(env):
    core, state = env
    state["fail_on"] = "POST /api/graph/build"
    job = core.start_job("q", seed_text="x")
    s = wait(core, job["id"])
    assert s["status"] == "failed" and "boom" in s["error"]
    with pytest.raises(core.MiroFishError):
        core.report(job["id"])


def test_interrupted_job_resumes_from_its_stage(env, monkeypatch):
    core, state = env
    monkeypatch.setattr(core, "_spawn_driver", lambda job_id: None)  # driver "died" before doing anything
    job = core.load(core.start_job("q", seed_text="x")["id"])
    job.update(stage="simulate", project_id="p1", graph_id="g1", simulation_id="s1")
    core.save(job)
    monkeypatch.undo()
    monkeypatch.setenv("MIROFISH_URL", core.BASE)
    monkeypatch.setenv("MIROFISH_DATA", str(core.DATA))
    monkeypatch.setenv("MIROFISH_POLL_SECONDS", "0.05")
    assert wait(core, job["id"])["status"] == "completed"
    assert not [c for c in state["calls"] if "/graph/" in c]


def test_stalled_stage_fails(env, monkeypatch):
    core, _ = env
    monkeypatch.setattr(core, "STALL", 0)
    stall = core._Stall("simulation")
    stall.check("round 1")
    time.sleep(0.01)
    with pytest.raises(core.MiroFishError, match="no progress"):
        stall.check("round 1")


@pytest.mark.parametrize("kwargs", [
    {"requirement": " ", "seed_text": "x"},
    {"requirement": "q"},
    {"requirement": "q", "seed_text": "x", "max_rounds": 0},
    {"requirement": "q", "seed_files": ["/does/not/exist.md"]},
])
def test_bad_input_is_rejected_before_any_call(env, kwargs):
    core, state = env
    with pytest.raises(core.MiroFishError):
        core.start_job(**kwargs)
    assert state["calls"] == []


@pytest.mark.parametrize("job_id", ["../x", "a/b", "", "."])
def test_job_id_cannot_escape_data_dir(env, job_id):
    with pytest.raises(env[0].MiroFishError):
        env[0].load(job_id)
