"""Core: backend lifecycle + resumable, detached prediction jobs.

A job is one full MiroFish pipeline run:
  ontology -> graph build -> create simulation -> prepare -> simulate -> report
State lives in <DATA>/jobs/<job_id>/job.json so a run survives the calling
session ending. A detached driver process advances it; every stage is
resumable from job.json.
"""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

ROOT = Path(os.environ.get("MIROFISH_ROOT", Path(__file__).resolve().parents[4]))
BACKEND = ROOT / "backend"
DATA = Path(os.environ.get("MIROFISH_DATA", Path.home() / ".mirofish")).expanduser()
JOBS = DATA / "jobs"
BASE = os.environ.get("MIROFISH_URL", "http://127.0.0.1:5001").rstrip("/")
ENV_FILE = ROOT / ".env"
POLL = float(os.environ.get("MIROFISH_POLL_SECONDS", "5"))
STALL = float(os.environ.get("MIROFISH_STALL_MINUTES", "20")) * 60
TIKTOKEN_CACHE = DATA / "tiktoken-cache"
LANG = os.environ.get("MIROFISH_LANG", "en")  # MiroFish reads Accept-Language; its default is zh
PLACEHOLDERS = {"", "your_api_key", "your_api_key_here", "your_zep_api_key", "your_zep_api_key_here"}


class MiroFishError(RuntimeError):
    pass


# ---------------------------------------------------------------- backend --

def _read_env() -> dict[str, str]:
    out: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip("'\"")
    return out


def missing_keys() -> list[str]:
    env = _read_env()
    return [k for k in ("LLM_API_KEY", "ZEP_API_KEY") if env.get(k, "") in PLACEHOLDERS]


def backend_up() -> bool:
    try:
        return httpx.get(f"{BASE}/api/graph/project/list", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


def ensure_backend(wait: float = 90) -> None:
    """Start the MiroFish backend (detached, localhost only) if it is not running."""
    if backend_up():
        return
    url = urlparse(BASE)
    if url.hostname not in ("127.0.0.1", "localhost"):
        raise MiroFishError(f"MiroFish backend at {BASE} is not reachable")
    if not (BACKEND / "run.py").exists():
        raise MiroFishError(f"MiroFish not found at {ROOT}; set MIROFISH_ROOT to your checkout")
    miss = missing_keys()
    if miss:
        raise MiroFishError(
            f"MiroFish needs {', '.join(miss)} in {ENV_FILE} (LLM_API_KEY = any OpenAI-format "
            "endpoint key, ZEP_API_KEY = Zep Cloud key). Add them and retry."
        )
    py = BACKEND / ".venv" / "bin" / "python"
    if not py.exists():
        raise MiroFishError(f"backend venv missing at {py}; run `npm run setup:backend`")
    DATA.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "FLASK_HOST": "127.0.0.1", "FLASK_PORT": str(url.port or 80),
           "FLASK_DEBUG": "False", "TIKTOKEN_CACHE_DIR": str(TIKTOKEN_CACHE)}
    _prewarm_tiktoken(py, env)
    with open(DATA / "backend.log", "ab") as log:
        subprocess.Popen(
            [str(py), "run.py"], cwd=BACKEND, env=env,
            stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True,
        )
    deadline = time.time() + wait
    while time.time() < deadline:
        if backend_up():
            return
        time.sleep(1.5)
    raise MiroFishError(f"Backend did not come up in {wait:.0f}s; see {DATA / 'backend.log'}")


def _prewarm_tiktoken(py: Path, env: dict[str, str]) -> None:
    """Download tokenizer files once. Otherwise every simulated agent downloads them at the
    same moment on first run, and the parallel downloads break the simulation."""
    TIKTOKEN_CACHE.mkdir(parents=True, exist_ok=True)
    code = "import tiktoken\nfor n in ('o200k_base','cl100k_base'): tiktoken.get_encoding(n)"
    for _ in range(3):
        if subprocess.run([str(py), "-c", code], env=env, capture_output=True).returncode == 0:
            return
        time.sleep(2)
    raise MiroFishError("could not download tiktoken tokenizer files (network?)")


def api(method: str, path: str, *, timeout: float = 120, **kw) -> dict[str, Any]:
    headers = {"Accept-Language": LANG, **kw.pop("headers", {})}
    r = httpx.request(method, f"{BASE}{path}", timeout=timeout, headers=headers, **kw)
    try:
        body = r.json()
    except ValueError:
        raise MiroFishError(f"{method} {path} -> HTTP {r.status_code}: {r.text[:300]}")
    if r.status_code >= 400 or not body.get("success", True):
        raise MiroFishError(f"{method} {path} failed: {body.get('error') or body}")
    return body


# ------------------------------------------------------------------- jobs --

def _jdir(job_id: str) -> Path:
    if not job_id.replace("_", "").isalnum():
        raise MiroFishError("invalid job id")
    return JOBS / job_id


def load(job_id: str) -> dict[str, Any]:
    p = _jdir(job_id) / "job.json"
    if not p.exists():
        raise MiroFishError(f"unknown job {job_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def save(job: dict[str, Any]) -> None:
    job["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    p = _jdir(job["id"]) / "job.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _spawn_driver(job_id: str) -> None:
    with open(_jdir(job_id) / "driver.log", "ab") as log:
        subprocess.Popen(
            [sys.executable, "-m", "mirofish_mcp.cli", "_drive", job_id],
            stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True,
        )


def _try_lock(job_id: str):
    """The driver holds this lock for its whole life, so there is never more than one per job.
    The OS releases it if the driver dies, which is how status() knows to resume."""
    f = open(_jdir(job_id) / "driver.lock", "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except BlockingIOError:
        f.close()
        return None


def _driver_running(job_id: str) -> bool:
    f = _try_lock(job_id)
    if f is None:
        return True
    f.close()
    return False


def start_job(requirement: str, seed_text: str | None = None, seed_files: list[str] | None = None,
              max_rounds: int = 10, name: str | None = None) -> dict[str, Any]:
    if not requirement.strip():
        raise MiroFishError("requirement (what to predict) is required")
    if not seed_text and not seed_files:
        raise MiroFishError("provide seed_text or seed_files (PDF/MD/TXT)")
    if max_rounds < 1:
        raise MiroFishError("max_rounds must be >= 1")
    files: list[str] = []
    for src in seed_files or []:
        path = Path(src).expanduser().resolve()
        if not path.is_file():
            raise MiroFishError(f"seed file not found: {src}")
        if path.suffix.lower() not in {".pdf", ".md", ".txt", ".markdown"}:
            raise MiroFishError(f"unsupported seed type {path.suffix} (use PDF/MD/TXT)")
        files.append(str(path))
    ensure_backend()
    job_id = "mf_" + uuid.uuid4().hex[:10]
    d = _jdir(job_id)
    d.mkdir(parents=True)
    if seed_text:
        f = d / "seed.md"
        f.write_text(seed_text, encoding="utf-8")
        files.append(str(f))
    job = {"id": job_id, "status": "running", "stage": "queued", "message": "queued",
           "requirement": requirement, "max_rounds": max_rounds, "name": name or requirement[:60],
           "files": files, "project_id": None, "graph_id": None, "simulation_id": None,
           "report_id": None, "error": None,
           "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
    save(job)
    _spawn_driver(job_id)
    return summary(job)


def summary(job: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "status", "stage", "message", "name", "max_rounds", "project_id",
            "simulation_id", "report_id", "error", "created", "updated")
    return {k: job.get(k) for k in keys}


def status(job_id: str) -> dict[str, Any]:
    job = load(job_id)
    if job["status"] == "running" and not _driver_running(job_id):
        job = load(job_id)  # it may have finished between the two checks
        if job["status"] == "running":  # driver died (reboot, kill): resume from stored stage
            _spawn_driver(job_id)
    return summary(job)


def list_jobs() -> list[dict[str, Any]]:
    out = []
    for p in sorted(JOBS.glob("mf_*/job.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        out.append(summary(json.loads(p.read_text(encoding="utf-8"))))
    return out


def report(job_id: str) -> str:
    job = load(job_id)
    f = _jdir(job_id) / "report.md"
    if f.exists():
        return f.read_text(encoding="utf-8")
    if job["status"] != "completed":
        raise MiroFishError(f"job {job_id} is {job['status']} at stage '{job['stage']}': {job['message']}")
    raise MiroFishError("report file missing")


def chat(job_id: str, message: str, history: list[dict[str, str]] | None = None) -> dict[str, Any]:
    job = load(job_id)
    if not job.get("simulation_id") or job["status"] != "completed":
        raise MiroFishError("chat needs a completed job")
    ensure_backend()
    body = {"simulation_id": job["simulation_id"], "message": message, "chat_history": history or []}
    return api("POST", "/api/report/chat", json=body, timeout=300)["data"]


# ----------------------------------------------------------------- driver --

def _set(job: dict[str, Any], stage: str, message: str, **kw: Any) -> None:
    job.update(stage=stage, message=message, **kw)
    save(job)


def _log_tail(n: int = 15) -> str:
    f = DATA / "backend.log"
    return "\n".join(f.read_text(errors="replace").splitlines()[-n:]) if f.exists() else ""


class _Stall:
    """Fail a poll loop when its progress message stops changing for STALL seconds."""
    def __init__(self, what: str):
        self.what, self.last, self.since = what, None, time.time()

    def check(self, marker: str) -> None:
        if marker != self.last:
            self.last, self.since = marker, time.time()
        elif time.time() - self.since > STALL:
            raise MiroFishError(f"{self.what} made no progress for {STALL/60:.0f} min "
                                f"(last: {marker}). Backend log tail:\n{_log_tail()}")


def _wait_task(job: dict[str, Any], stage: str, get, done=("completed", "ready")) -> dict[str, Any]:
    """Poll get() -> task dict until done/failed."""
    stall = _Stall(stage)
    while True:
        t = get()
        st = t.get("status")
        msg = f"{t.get('progress', 0)}% {t.get('message', '')}".strip()
        _set(job, stage, msg)
        stall.check(msg)
        if st in done:
            return t
        if st == "failed":
            raise MiroFishError(f"{stage} failed: {t.get('error') or t.get('message')}")
        time.sleep(POLL)


def drive(job_id: str) -> None:
    for _ in range(20):  # a concurrent status() check may hold the lock for an instant
        lock = _try_lock(job_id)
        if lock:
            break
        time.sleep(0.1)
    else:
        return  # another driver already owns this job
    job = load(job_id)
    if job["status"] != "running":
        return
    try:
        ensure_backend()
        stages = ["ontology", "graph", "simulation", "prepare", "simulate", "report", "fetch"]
        start = stages.index(job["stage"]) if job["stage"] in stages else 0
        for name in stages[start:]:
            globals()[f"_stage_{name}"](job)
        job.update(status="completed", stage="done", message="report ready")
    except Exception as e:  # noqa: BLE001
        job.update(status="failed", error=str(e), message=f"failed at {job['stage']}")
    save(job)
    lock.close()


def _stage_ontology(job):
    if job.get("project_id"):
        return
    _set(job, "ontology", "uploading seed + generating ontology")
    fh = [open(p, "rb") for p in job["files"]]
    try:
        files = [("files", (Path(f.name).name, f)) for f in fh]
        r = api("POST", "/api/graph/ontology/generate", files=files, timeout=600,
                data={"simulation_requirement": job["requirement"], "project_name": job["name"]})
    finally:
        for f in fh:
            f.close()
    _set(job, "graph", "ontology ready", project_id=r["data"]["project_id"])


def _stage_graph(job):
    pid = job["project_id"]
    proj = api("GET", f"/api/graph/project/{pid}")["data"]
    if not proj.get("graph_id"):
        r = api("POST", "/api/graph/build", json={"project_id": pid}, timeout=300)
        tid = r["data"]["task_id"]
        _wait_task(job, "graph", lambda: api("GET", f"/api/graph/task/{tid}")["data"])
        proj = api("GET", f"/api/graph/project/{pid}")["data"]
    if not proj.get("graph_id"):
        raise MiroFishError("graph build finished without a graph_id")
    _set(job, "simulation", "graph built", graph_id=proj["graph_id"])


def _stage_simulation(job):
    if not job.get("simulation_id"):
        r = api("POST", "/api/simulation/create",
                json={"project_id": job["project_id"], "graph_id": job["graph_id"]})
        job["simulation_id"] = r["data"]["simulation_id"]
    _set(job, "prepare", "simulation created")


def _stage_prepare(job):
    sid = job["simulation_id"]
    r = api("POST", "/api/simulation/prepare", json={"simulation_id": sid}, timeout=300)["data"]
    if not r.get("already_prepared"):
        tid = r["task_id"]
        _wait_task(job, "prepare", lambda: api(
            "POST", "/api/simulation/prepare/status", json={"task_id": tid, "simulation_id": sid})["data"])
    _set(job, "simulate", "agents and config prepared")


def _stage_simulate(job):
    sid = job["simulation_id"]
    api("POST", "/api/simulation/start",
        json={"simulation_id": sid, "platform": "parallel", "max_rounds": job["max_rounds"],
              "force": True}, timeout=300)  # force: clean restart when resuming
    stall = _Stall("simulation")
    while True:
        d = api("GET", f"/api/simulation/{sid}/run-status")["data"]
        rs = d.get("runner_status")
        msg = (f"{rs}: round {d.get('current_round')}/{d.get('total_rounds')} "
               f"({d.get('total_actions_count', 0)} agent actions)")
        _set(job, "simulate", msg)
        stall.check(msg)
        # After its rounds MiroFish keeps the env alive for interviews, so runner_status stays
        # "running"; the per-platform *_completed flags are what its own UI uses to detect the end.
        tw_on, rd_on = d.get("twitter_running"), d.get("reddit_running")
        platforms_done = (d.get("twitter_completed") or d.get("reddit_completed")) and not tw_on and not rd_on
        if rs == "completed" or platforms_done:
            break
        if rs in ("failed", "stopped"):
            raise MiroFishError(f"simulation {rs}")
        time.sleep(POLL)
    _set(job, "report", "simulation finished")


def _finish_simulation(sid: str) -> None:
    """Close the post-run interview env so the run reaches a terminal state (required before
    MiroFish will generate a report). Graceful close-env first, hard stop as fallback."""
    terminal = ("completed", "stopped", "failed", "idle")
    rs = lambda: api("GET", f"/api/simulation/{sid}/run-status")["data"].get("runner_status")
    if rs() in terminal:
        return
    try:
        api("POST", "/api/simulation/close-env", json={"simulation_id": sid, "timeout": 60}, timeout=120)
    except MiroFishError:
        pass
    for _ in range(24):
        if rs() in terminal:
            return
        time.sleep(5)
    api("POST", "/api/simulation/stop", json={"simulation_id": sid}, timeout=120)


def _stage_report(job):
    sid = job["simulation_id"]
    _set(job, "report", "closing simulation environment")
    _finish_simulation(sid)
    r = api("POST", "/api/report/generate", json={"simulation_id": sid}, timeout=300)["data"]
    tid = r.get("task_id")
    if tid:
        t = _wait_task(job, "report", lambda: api(
            "POST", "/api/report/generate/status", json={"task_id": tid, "simulation_id": sid})["data"])
        rid = t.get("report_id") or (t.get("result") or {}).get("report_id")
    else:
        rid = r.get("report_id")
    if not rid:
        rid = api("GET", f"/api/report/by-simulation/{sid}")["data"]["report_id"]
    _set(job, "fetch", "report generated", report_id=rid)


def _stage_fetch(job):
    d = api("GET", f"/api/report/{job['report_id']}")["data"]
    md = d.get("markdown_content") or ""
    if not md.strip():
        raise MiroFishError("report was empty")
    (_jdir(job["id"]) / "report.md").write_text(md, encoding="utf-8")
    _set(job, "fetch", "report saved")
