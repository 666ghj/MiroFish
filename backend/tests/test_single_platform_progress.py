"""Single-platform runs must report progress like parallel runs do (#861)."""

import json

import pytest

from app.services import simulation_runner as runner_module
from app.services.simulation_runner import RunnerStatus, SimulationRunner


# Stands in for run_parallel_simulation.py: same platform flags, same log layout,
# but no OASIS or LLM dependency.
FAKE_PARALLEL_SCRIPT = '''
import argparse, json, os

parser = argparse.ArgumentParser()
parser.add_argument("--config", required=True)
parser.add_argument("--twitter-only", action="store_true")
parser.add_argument("--reddit-only", action="store_true")
parser.add_argument("--max-rounds", type=int)
args = parser.parse_args()

if args.twitter_only:
    platforms = ["twitter"]
elif args.reddit_only:
    platforms = ["reddit"]
else:
    platforms = ["twitter", "reddit"]

for platform in platforms:
    log_dir = os.path.join(os.path.dirname(args.config), platform)
    os.makedirs(log_dir, exist_ok=True)
    with open(os.path.join(log_dir, "actions.jsonl"), "w", encoding="utf-8") as f:
        for number in range(1, args.max_rounds + 1):
            f.write(json.dumps({
                "round": number, "agent_id": 0, "agent_name": "A",
                "action_type": "CREATE_POST", "action_args": {},
            }) + "\\n")
            f.write(json.dumps({"event_type": "round_end", "round": number}) + "\\n")
        f.write(json.dumps({"event_type": "simulation_end"}) + "\\n")
'''


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        ("twitter", {"twitter"}),
        ("reddit", {"reddit"}),
        ("parallel", {"twitter", "reddit"}),
    ],
)
def test_run_reports_rounds_and_actions(monkeypatch, tmp_path, platform, expected):
    simulation_id = f"sim-progress-{platform}"
    sim_dir = tmp_path / "runs" / simulation_id
    scripts_dir = tmp_path / "scripts"
    sim_dir.mkdir(parents=True)
    scripts_dir.mkdir()
    (sim_dir / "simulation_config.json").write_text(
        json.dumps({
            "time_config": {
                "total_simulation_hours": 10,
                "minutes_per_round": 60,
            }
        }),
        encoding="utf-8",
    )
    (scripts_dir / "run_parallel_simulation.py").write_text(
        FAKE_PARALLEL_SCRIPT, encoding="utf-8"
    )
    # The standalone scripts exist but write no action log, as in backend/scripts.
    for name in ("run_twitter_simulation.py", "run_reddit_simulation.py"):
        (scripts_dir / name).write_text("pass\n", encoding="utf-8")

    monkeypatch.setattr(SimulationRunner, "RUN_STATE_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(SimulationRunner, "SCRIPTS_DIR", str(scripts_dir))
    real_sleep = runner_module.time.sleep
    monkeypatch.setattr(runner_module.time, "sleep", lambda _seconds: real_sleep(0.02))
    monkeypatch.setattr(
        SimulationRunner,
        "_sync_simulation_status",
        classmethod(lambda _cls, *_args, **_kwargs: None),
    )

    try:
        SimulationRunner.start_simulation(
            simulation_id, platform=platform, max_rounds=3
        )
        monitor = SimulationRunner._monitor_threads.get(simulation_id)
        if monitor is not None:
            monitor.join(timeout=30)
            assert not monitor.is_alive()

        state = SimulationRunner.get_run_state(simulation_id)
        assert state.runner_status == RunnerStatus.COMPLETED, state.error
        assert state.current_round == 3
        assert state.twitter_current_round == (3 if "twitter" in expected else 0)
        assert state.reddit_current_round == (3 if "reddit" in expected else 0)
        assert state.twitter_completed is ("twitter" in expected)
        assert state.reddit_completed is ("reddit" in expected)
        assert state.twitter_actions_count == (3 if "twitter" in expected else 0)
        assert state.reddit_actions_count == (3 if "reddit" in expected else 0)
    finally:
        for registry in (
            SimulationRunner._run_states,
            SimulationRunner._processes,
            SimulationRunner._monitor_threads,
            SimulationRunner._action_queues,
            SimulationRunner._stdout_files,
            SimulationRunner._stderr_files,
            SimulationRunner._graph_memory_enabled,
        ):
            registry.pop(simulation_id, None)
