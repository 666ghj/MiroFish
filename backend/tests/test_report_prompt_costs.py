"""Tests for two LLM prompt-cost defects in the report path.

1. The section system prompt must be the same for every section so that the
   provider can reuse the cached prompt prefix.
2. The interview summary must not cap its output below the length that its own
   prompt allows.
"""

from types import SimpleNamespace

import pytest

from app.services.report_agent import (
    SECTION_SYSTEM_PROMPT_TEMPLATE,
    SECTION_USER_PROMPT_TEMPLATE,
    ReportAgent,
    ReportOutline,
    ReportSection,
)
from app.services.zep_tools import AgentInterview, ZepToolsService


def _render_section_system_prompt(section_title: str) -> str:
    return SECTION_SYSTEM_PROMPT_TEMPLATE.format(
        report_title="Report title",
        report_summary="Report summary",
        simulation_requirement="Simulation requirement",
        section_title=section_title,
        tools_description="tools",
    )


def test_section_system_prompt_is_identical_for_every_section():
    assert "{section_title}" not in SECTION_SYSTEM_PROMPT_TEMPLATE
    assert _render_section_system_prompt("Section A") == _render_section_system_prompt(
        "Section B"
    )


def test_section_title_still_reaches_the_user_prompt():
    prompt = SECTION_USER_PROMPT_TEMPLATE.format(
        previous_content="（这是第一个章节）",
        section_title="Chapter One",
    )

    assert "Chapter One" in prompt


class RecordingLLM:
    """Fake LLM client that records the messages of every call."""

    def __init__(self):
        self.calls = []

    def chat(self, messages, temperature=None, max_tokens=None):
        self.calls.append([dict(message) for message in messages])
        return "Final Answer: Section body."


def _agent_with(llm):
    agent = object.__new__(ReportAgent)
    agent.simulation_requirement = "Simulation requirement"
    agent.llm = llm
    agent.zep_tools = None
    agent.report_logger = None
    agent.console_logger = None
    agent.tools = agent._define_tools()
    return agent


def _first_system_prompt(llm):
    return llm.calls[0][0]["content"]


def test_agent_sends_the_same_system_prompt_for_two_sections():
    outline = ReportOutline(
        title="Report title",
        summary="Report summary",
        sections=[ReportSection(title="Section A"), ReportSection(title="Section B")],
    )

    agent_a = _agent_with(RecordingLLM())
    agent_a._generate_section_react(outline.sections[0], outline, [], section_index=0)

    agent_b = _agent_with(RecordingLLM())
    agent_b._generate_section_react(outline.sections[1], outline, [], section_index=1)

    assert _first_system_prompt(agent_a.llm) == _first_system_prompt(agent_b.llm)
    assert "Section A" in agent_a.llm.calls[0][1]["content"]
    assert "Section B" in agent_b.llm.calls[0][1]["content"]


class SummaryLLM:
    def __init__(self):
        self.kwargs = None

    def chat(self, messages, temperature=None, max_tokens=None):
        self.kwargs = {
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        return "Summary text."


def test_interview_summary_allows_the_length_its_prompt_asks_for():
    llm = SummaryLLM()
    service = object.__new__(ZepToolsService)
    service._llm_client = llm

    interviews = [
        AgentInterview(
            agent_name=f"agent-{index}",
            agent_role="role",
            agent_bio="bio",
            question="question",
            response="x" * 500,
        )
        for index in range(10)
    ]

    summary = service._generate_interview_summary(interviews, "topic")

    assert summary == "Summary text."
    # The prompt allows 1000 characters, so 800 tokens is too small.
    assert llm.kwargs["max_tokens"] >= 2000
    assert "x" * 100 in llm.kwargs["messages"][1]["content"]
