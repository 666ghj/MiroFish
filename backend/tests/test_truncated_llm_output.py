from types import SimpleNamespace

import pytest

from app.services.oasis_profile_generator import OasisProfileGenerator
from app.services.simulation_config_generator import SimulationConfigGenerator


TRUNCATED_PERSONA = "Alice is a senior analyst who has spent twenty years cover"
TRUNCATED_PROFILE = '{"bio": "Tech analyst", "persona": "' + TRUNCATED_PERSONA
COMPLETE_PROFILE = (
    '{"bio": "Tech analyst", "persona": "Alice is a senior analyst who has '
    'spent twenty years covering chips."}'
)

TRUNCATED_CONFIG = '{"agent_configs": [{"agent_id": 0, "stance": "supportive"}'
COMPLETE_CONFIG = (
    '{"agent_configs": [{"agent_id": 0, "stance": "supportive"}, '
    '{"agent_id": 1, "stance": "neutral"}]}'
)


class CompletionSequence:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def _response(content, *, finish_reason="stop"):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason=finish_reason,
                message=SimpleNamespace(content=content),
            )
        ]
    )


def _profile_generator_for(sequence):
    generator = object.__new__(OasisProfileGenerator)
    generator.model_name = "test-model"
    generator.client = SimpleNamespace(chat=SimpleNamespace(completions=sequence))
    return generator


def _config_generator_for(sequence):
    generator = object.__new__(SimulationConfigGenerator)
    generator.model_name = "test-model"
    generator.client = SimpleNamespace(chat=SimpleNamespace(completions=sequence))
    return generator


def test_profile_retries_truncated_persona_instead_of_accepting_it(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_: None)
    sequence = CompletionSequence(
        _response(TRUNCATED_PROFILE, finish_reason="length"),
        _response(COMPLETE_PROFILE, finish_reason="stop"),
    )
    generator = _profile_generator_for(sequence)

    result = generator._generate_profile_with_llm("Alice", "Person", "analyst", {}, "")

    assert len(sequence.calls) == 2
    assert result["persona"].endswith("covering chips.")


def test_profile_falls_back_to_rules_when_every_attempt_is_truncated(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_: None)
    sequence = CompletionSequence(
        _response(TRUNCATED_PROFILE, finish_reason="length"),
        _response(TRUNCATED_PROFILE, finish_reason="length"),
        _response(TRUNCATED_PROFILE, finish_reason="length"),
    )
    generator = _profile_generator_for(sequence)

    result = generator._generate_profile_with_llm("Alice", "Person", "analyst", {}, "")

    assert len(sequence.calls) == 3
    assert result["persona"] != TRUNCATED_PERSONA


def test_config_batch_retries_truncated_output_instead_of_dropping_agents(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_: None)
    sequence = CompletionSequence(
        _response(TRUNCATED_CONFIG, finish_reason="length"),
        _response(COMPLETE_CONFIG, finish_reason="stop"),
    )
    generator = _config_generator_for(sequence)

    result = generator._call_llm_with_retry("prompt", "system")

    assert len(sequence.calls) == 2
    assert [c["agent_id"] for c in result["agent_configs"]] == [0, 1]


def test_config_raises_when_every_attempt_is_truncated(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_: None)
    sequence = CompletionSequence(
        _response(TRUNCATED_CONFIG, finish_reason="length"),
        _response(TRUNCATED_CONFIG, finish_reason="length"),
        _response(TRUNCATED_CONFIG, finish_reason="length"),
    )
    generator = _config_generator_for(sequence)

    with pytest.raises(ValueError, match="truncated"):
        generator._call_llm_with_retry("prompt", "system")

    assert len(sequence.calls) == 3
