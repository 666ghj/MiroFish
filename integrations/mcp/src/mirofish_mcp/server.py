"""MCP server (stdio). Register once; any MCP client can then run MiroFish predictions."""
from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from . import core

mcp = FastMCP(
    "mirofish",
    instructions=(
        "MiroFish simulates a population of AI agents reacting to seed material (news, reports, "
        "drafts) and writes a prediction report. Runs take minutes and cost LLM tokens, so they "
        "are async: call start_prediction, then poll prediction_status, then get_prediction_report."
    ),
)


def _j(x) -> str:
    return json.dumps(x, indent=2, ensure_ascii=False)


@mcp.tool()
def start_prediction(requirement: str, seed_text: str = "", seed_files: list[str] | None = None,
                     max_rounds: int = 10) -> str:
    """Start a MiroFish simulation-based prediction and return a job id immediately.

    requirement: what to predict, in plain language ("How will public opinion react to X over 2 weeks?").
    seed_text: real-world source material (news, report, policy draft) as text; and/or
    seed_files: absolute paths to PDF/MD/TXT files.
    max_rounds: simulation length. Keep small (5-15) first: every round spends LLM tokens.
    Seed material is sent to the configured LLM provider and Zep Cloud. The run continues in the
    background even if this session ends; check with prediction_status.
    """
    return _j(core.start_job(requirement, seed_text or None, seed_files, max_rounds))


@mcp.tool()
def prediction_status(job_id: str) -> str:
    """Progress of a prediction job: status (running/completed/failed), stage, and message."""
    return _j(core.status(job_id))


@mcp.tool()
def get_prediction_report(job_id: str) -> str:
    """The finished prediction report (markdown). Errors if the job is not completed yet."""
    return core.report(job_id)


@mcp.tool()
def ask_report_agent(job_id: str, message: str) -> str:
    """Ask MiroFish's ReportAgent a follow-up about a completed simulation (it can search the
    simulated world to answer)."""
    return _j(core.chat(job_id, message))


@mcp.tool()
def list_predictions() -> str:
    """All prediction jobs, newest first."""
    return _j(core.list_jobs())


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
