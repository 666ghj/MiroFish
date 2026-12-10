"""Tests for cut-off LLM output in the persona and config generators.

A response with finish_reason "length" must not be repaired and accepted.
The generators must retry it, and fall back when every attempt is cut off.
"""

import json
from types import SimpleNamespace

import pytest

from app.services import oasis_profile_generator as profile_module
from app.services import simulation_config_generator as config_module
from app.services.oasis_profile_generator import OasisProfileGenerator
from app.services.simulation_config_generator import SimulationConfigGenerator


def _response(content, finish_reason):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason=finish_reason,
                message=SimpleNamespace(content=content),
            )
        ]
    )


class ScriptedCompletions:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = 0

    def __call__(self, *args, **kwargs):
        self.calls += 1
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def _profile_generator():
    generator = object.__new__(OasisProfileGenerator)
    generator.client = SimpleNamespace()
    generator.model_name = "test-model"
    return generator


def _config_generator():
    generator = object.__new__(SimulationConfigGenerator)
    generator.client = SimpleNamespace()
    generator.model_name = "test-model"
    return generator


def _entity(name, entity_type="Student"):
    entity = SimpleNamespace(
        name=name,
        uuid=name.lower(),
        summary=f"{name} summary",
    )
    entity.get_entity_type = lambda: entity_type
    return entity


def _agent_config(agent_id, stance):
    return {
        "agent_id": agent_id,
        "activity_level": 0.3,
        "posts_per_hour": 0.1,
        "comments_per_hour": 0.1,
        "active_hours": [9, 10],
        "response_delay_min": 1,
        "response_delay_max": 2,
        "sentiment_bias": 0.0,
        "stance": stance,
        "influence_weight": 1.5,
    }


def _batch_response(*configs):
    return _response(json.dumps({"agent_configs": list(configs)}), "stop")


def test_persona_retries_after_a_length_stop(monkeypatch):
    completions = ScriptedCompletions(
        _response('{"bio": "Alice is a stu', "length"),
        _response('{"bio": "Alice", "persona": "Complete persona"}', "stop"),
    )
    monkeypatch.setattr(profile_module, "create_chat_completion", completions)

    result = _profile_generator()._generate_profile_with_llm(
        entity_name="Alice",
        entity_type="Student",
        entity_summary="A student",
        entity_attributes={},
        context="",
    )

    assert result["persona"] == "Complete persona"
    assert completions.calls == 2


def test_persona_falls_back_to_rules_when_every_attempt_is_cut_off(monkeypatch):
    cut_off = _response('{"bio": "Alice is a stu', "length")
    completions = ScriptedCompletions(cut_off, cut_off, cut_off)
    monkeypatch.setattr(profile_module, "create_chat_completion", completions)

    result = _profile_generator()._generate_profile_with_llm(
        entity_name="Alice",
        entity_type="Student",
        entity_summary="A student",
        entity_attributes={},
        context="",
    )

    # The rule-based persona for a Student, not the repaired cut-off text.
    assert result["persona"].startswith("Alice is a student who is actively engaged")
    assert completions.calls == 3


def test_config_call_retries_a_cut_off_completion(monkeypatch):
    # A cut-off string value can be closed and parsed, which is the case that
    # used to return a shortened value as a complete config.
    completions = ScriptedCompletions(
        _response('{"narrative_direction": "students are ang', "length"),
        _response('{"narrative_direction": "students are angry"}', "stop"),
    )
    monkeypatch.setattr(config_module, "create_chat_completion", completions)

    result = _config_generator()._call_llm_with_retry("prompt", "system prompt")

    assert result == {"narrative_direction": "students are angry"}
    assert completions.calls == 2


def test_config_call_raises_when_every_attempt_is_cut_off(monkeypatch):
    cut_off = _response('{"narrative_direction": "students are ang', "length")
    completions = ScriptedCompletions(cut_off, cut_off, cut_off)
    monkeypatch.setattr(config_module, "create_chat_completion", completions)

    with pytest.raises(ValueError):
        _config_generator()._call_llm_with_retry("prompt", "system prompt")

    assert completions.calls == 3


def test_agent_batch_retries_when_an_agent_id_is_missing(monkeypatch):
    completions = ScriptedCompletions(
        _batch_response(_agent_config(0, "supportive")),
        _batch_response(
            _agent_config(0, "supportive"),
            _agent_config(1, "opposing"),
        ),
    )
    monkeypatch.setattr(config_module, "create_chat_completion", completions)

    configs = _config_generator()._generate_agent_configs_batch(
        context="",
        entities=[_entity("Alice"), _entity("Bob")],
        start_idx=0,
        simulation_requirement="requirement",
    )

    assert completions.calls == 2
    assert [config.stance for config in configs] == ["supportive", "opposing"]


def test_agent_batch_uses_rules_for_agents_missing_from_every_response(monkeypatch):
    short_batch = _batch_response(_agent_config(0, "supportive"))
    completions = ScriptedCompletions(short_batch, short_batch)
    monkeypatch.setattr(config_module, "create_chat_completion", completions)

    configs = _config_generator()._generate_agent_configs_batch(
        context="",
        entities=[_entity("Alice"), _entity("Bob")],
        start_idx=0,
        simulation_requirement="requirement",
    )

    assert completions.calls == 2
    assert configs[0].stance == "supportive"
    # Student rule config: stance "neutral", activity_level 0.8.
    assert configs[1].stance == "neutral"
    assert configs[1].activity_level == 0.8
