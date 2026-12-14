from datetime import datetime

from app import create_app
from app.api import graph as graph_api
from app.api import report as report_api
from app.api import simulation as simulation_api
from app.models.project import Project, ProjectStatus
from app.models.task import TaskStatus
from app.utils import api_errors


class RecordingLogger:
    """Collect log lines instead of writing them to disk."""

    def __init__(self):
        self.lines = []

    def error(self, message, *args):
        self.lines.append(message % args if args else message)

    def debug(self, message, *args):
        self.lines.append(message % args if args else message)

    def text(self) -> str:
        return "\n".join(self.lines)


def _client(monkeypatch):
    recorder = RecordingLogger()
    monkeypatch.setattr(api_errors, "logger", recorder)
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client(), recorder


def _raiser(message):
    def fail(*_args, **_kwargs):
        raise RuntimeError(message)

    return staticmethod(fail)


def _assert_safe_response(response, recorder, error_text):
    payload = response.get_json()

    assert response.status_code == 500
    assert payload["success"] is False
    assert payload["error"] == error_text
    assert "traceback" not in payload
    # The traceback, with its file paths and function names, stays in the log.
    assert "Traceback" not in response.get_data(as_text=True)
    assert payload["request_id"]
    log_text = recorder.text()
    assert f"[request_id={payload['request_id']}]" in log_text
    assert "Traceback (most recent call last)" in log_text
    assert error_text in log_text
    return payload


def test_report_error_hides_traceback_and_logs_it(monkeypatch):
    client, recorder = _client(monkeypatch)
    monkeypatch.setattr(
        report_api.ReportManager, "get_report", _raiser("report store is broken")
    )

    response = client.get("/api/report/report-1")

    _assert_safe_response(response, recorder, "report store is broken")


def test_simulation_error_hides_traceback_and_logs_it(monkeypatch):
    client, recorder = _client(monkeypatch)

    class BrokenManager:
        def list_simulations(self, **_kwargs):
            raise RuntimeError("simulation store is broken")

    monkeypatch.setattr(simulation_api, "SimulationManager", BrokenManager)

    response = client.get("/api/simulation/list")

    _assert_safe_response(response, recorder, "simulation store is broken")


def test_graph_error_hides_traceback_and_logs_it(monkeypatch):
    client, recorder = _client(monkeypatch)

    class BrokenBuilder:
        def __init__(self, **_kwargs):
            pass

        def get_graph_data(self, _graph_id):
            raise RuntimeError("graph store is broken")

    monkeypatch.setattr(graph_api, "GraphBuilderService", BrokenBuilder)
    monkeypatch.setattr(graph_api.Config, "ZEP_API_KEY", "test-key")

    response = client.get("/api/graph/data/graph-1")

    _assert_safe_response(response, recorder, "graph store is broken")


def test_each_error_gets_its_own_request_id(monkeypatch):
    client, recorder = _client(monkeypatch)
    monkeypatch.setattr(
        report_api.ReportManager, "get_report", _raiser("report store is broken")
    )

    first = client.get("/api/report/report-1").get_json()
    second = client.get("/api/report/report-2").get_json()

    assert first["request_id"] != second["request_id"]
    log_text = recorder.text()
    assert f"[request_id={first['request_id']}]" in log_text
    assert f"[request_id={second['request_id']}]" in log_text


def test_background_build_failure_does_not_store_a_traceback(monkeypatch):
    now = datetime.now().isoformat()
    project = Project(
        project_id="proj-1",
        name="Project",
        status=ProjectStatus.ONTOLOGY_GENERATED,
        created_at=now,
        updated_at=now,
        ontology={"entity_types": [], "edge_types": []},
    )
    updates = []
    threads = []

    class Tasks:
        def create_task(self, _description):
            return "task-1"

        def update_task(self, _task_id, **kwargs):
            updates.append(kwargs)

    class BrokenBuilder:
        def __init__(self, **_kwargs):
            pass

        def validate_batch_chunks(self, _chunks, **_kwargs):
            pass

        def create_graph(self, **_kwargs):
            raise RuntimeError("graph cloud is down")

    class Thread:
        def __init__(self, *, target, daemon):
            assert daemon is True
            threads.append(target)

        def start(self):
            pass

    monkeypatch.setattr(graph_api.Config, "ZEP_API_KEY", "test-key")
    monkeypatch.setattr(graph_api, "TaskManager", Tasks)
    monkeypatch.setattr(graph_api, "GraphBuilderService", BrokenBuilder)
    monkeypatch.setattr(graph_api.threading, "Thread", Thread)
    monkeypatch.setattr(
        graph_api.ProjectManager,
        "get_project",
        classmethod(lambda _cls, _project_id: project),
    )
    monkeypatch.setattr(
        graph_api.ProjectManager,
        "get_extracted_text",
        classmethod(lambda _cls, _project_id: "source text"),
    )
    monkeypatch.setattr(
        graph_api.ProjectManager,
        "save_project",
        classmethod(lambda _cls, _project: None),
    )

    app = create_app()
    with app.test_request_context(
        "/api/graph/build",
        method="POST",
        json={"project_id": "proj-1"},
    ):
        body = graph_api.build_graph().get_json()
        assert body["success"] is True
        threads[0]()

    failed = [update for update in updates if update.get("status") == TaskStatus.FAILED]
    assert failed
    assert failed[-1]["error"] == "graph cloud is down"
    assert "Traceback" not in failed[-1]["error"]
