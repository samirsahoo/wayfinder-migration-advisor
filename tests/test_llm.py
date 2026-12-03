"""Narrator tests.

`AnthropicNarrator` is exercised with a monkeypatched client only: no network,
no API key, no real model call, ever. The point of the seam is that it can be
tested without either.
"""

from __future__ import annotations

import sys

import pytest

from wayfinder import llm
from wayfinder.llm import AnthropicNarrator, MockNarrator, Narrator, get_narrator


# --- MockNarrator ---------------------------------------------------------


def test_empty_brief_reports_nothing_notable():
    assert MockNarrator().narrate(role="analyst", brief="") == (
        "The analyst found nothing notable to report."
    )


def test_whitespace_only_brief_is_treated_as_empty():
    assert "nothing notable" in MockNarrator().narrate(role="analyst", brief="   \n  \n ")


def test_single_line_brief_is_rendered_without_a_conjunction():
    out = MockNarrator().narrate(role="analyst", brief="- one finding")
    assert out == "As analyst, the assessment is: one finding."
    assert "; and" not in out


def test_multi_line_brief_joins_with_a_final_conjunction():
    out = MockNarrator().narrate(role="analyst", brief="- a\n- b\n- c")
    assert out == "As analyst, the assessment is: a; b; and c."


def test_bullet_markers_and_surrounding_space_are_stripped():
    out = MockNarrator().narrate(role="analyst", brief="  -   padded finding   ")
    assert out == "As analyst, the assessment is: padded finding."


def test_blank_lines_inside_a_brief_are_dropped():
    out = MockNarrator().narrate(role="analyst", brief="- a\n\n\n- b")
    assert out == "As analyst, the assessment is: a; and b."


def test_the_role_is_always_named_so_the_reader_knows_which_agent_spoke():
    out = MockNarrator().narrate(role="cost & ROI advisor", brief="- x")
    assert "cost & ROI advisor" in out


def test_mock_narrator_is_deterministic():
    a = MockNarrator().narrate(role="r", brief="- x\n- y")
    b = MockNarrator().narrate(role="r", brief="- x\n- y")
    assert a == b


def test_mock_narrator_satisfies_the_narrator_contract():
    assert isinstance(MockNarrator(), Narrator)


# --- provider selection ---------------------------------------------------


def test_default_provider_is_the_offline_mock(monkeypatch):
    monkeypatch.delenv("WAYFINDER_LLM_PROVIDER", raising=False)
    assert isinstance(get_narrator(), MockNarrator)


@pytest.mark.parametrize("value", ["mock", "MOCK", "Mock"])
def test_provider_selection_is_case_insensitive(monkeypatch, value):
    monkeypatch.setenv("WAYFINDER_LLM_PROVIDER", value)
    assert isinstance(get_narrator(), MockNarrator)


def test_an_unknown_provider_raises_rather_than_falling_back(monkeypatch):
    """Silently falling back to the mock would make a run that the operator
    believed was LLM-narrated indistinguishable from one that was not."""
    monkeypatch.setenv("WAYFINDER_LLM_PROVIDER", "openai")
    with pytest.raises(ValueError, match="openai"):
        get_narrator()


# --- AnthropicNarrator, with a fake client --------------------------------


class _FakeBlock:
    def __init__(self, type_: str, text: str = "") -> None:
        self.type = type_
        self.text = text


class _FakeMessage:
    def __init__(self, content) -> None:
        self.content = content


class _FakeMessages:
    def __init__(self, reply) -> None:
        self._reply = reply
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._reply


class _FakeClient:
    def __init__(self, reply) -> None:
        self.messages = _FakeMessages(reply)


def _narrator_with(reply) -> AnthropicNarrator:
    """Build an AnthropicNarrator without importing `anthropic` or constructing
    a real client."""
    n = AnthropicNarrator.__new__(AnthropicNarrator)
    n._client = _FakeClient(reply)
    n._model = "test-model-id"
    return n


def test_anthropic_narrator_returns_the_models_text():
    n = _narrator_with(_FakeMessage([_FakeBlock("text", "Prose from the model.")]))
    assert n.narrate(role="analyst", brief="- x") == "Prose from the model."


def test_anthropic_narrator_concatenates_multiple_text_blocks():
    n = _narrator_with(_FakeMessage([_FakeBlock("text", "One. "), _FakeBlock("text", "Two.")]))
    assert n.narrate(role="analyst", brief="- x") == "One. Two."


def test_anthropic_narrator_filters_out_non_text_blocks():
    """A thinking or tool_use block must not leak into the report prose."""
    n = _narrator_with(
        _FakeMessage(
            [_FakeBlock("thinking", "internal"), _FakeBlock("text", "Visible."), _FakeBlock("tool_use")]
        )
    )
    assert n.narrate(role="analyst", brief="- x") == "Visible."


def test_anthropic_narrator_passes_the_configured_model_and_token_cap():
    n = _narrator_with(_FakeMessage([_FakeBlock("text", "ok")]))
    n.narrate(role="analyst", brief="- x")
    call = n._client.messages.calls[0]
    assert call["model"] == "test-model-id"
    assert call["max_tokens"] == 220


def test_anthropic_narrator_instructs_the_model_not_to_invent_facts():
    """The whole trust argument is that narration cannot add facts the
    heuristics did not produce. That has to be in the system prompt."""
    n = _narrator_with(_FakeMessage([_FakeBlock("text", "ok")]))
    n.narrate(role="risk advisor", brief="- x")
    call = n._client.messages.calls[0]
    assert "Do not invent facts" in call["system"]
    assert "risk advisor" in call["system"]


def test_anthropic_narrator_sends_the_brief_as_the_user_message():
    n = _narrator_with(_FakeMessage([_FakeBlock("text", "ok")]))
    n.narrate(role="analyst", brief="- the exact brief")
    call = n._client.messages.calls[0]
    assert call["messages"] == [{"role": "user", "content": "- the exact brief"}]


def test_anthropic_narrator_strips_surrounding_whitespace():
    n = _narrator_with(_FakeMessage([_FakeBlock("text", "  padded  ")]))
    assert n.narrate(role="analyst", brief="- x") == "padded"


def test_selecting_anthropic_without_the_package_raises_a_clear_error(monkeypatch):
    """A missing optional dependency must say which package to install, not
    surface a bare ImportError.

    Setting the module to None in sys.modules makes `import anthropic` raise
    ImportError, which is what a clean checkout without the extra does.
    """
    monkeypatch.setitem(sys.modules, "anthropic", None)
    monkeypatch.setenv("WAYFINDER_LLM_PROVIDER", "anthropic")
    with pytest.raises(RuntimeError, match="pip install anthropic"):
        get_narrator()


def test_the_anthropic_model_id_is_configurable_by_environment(monkeypatch):
    """Pinning a model id in code would go stale; the env var is the seam."""
    captured = {}

    class _Probe(AnthropicNarrator):
        def __init__(self, model: str) -> None:  # no real client
            captured["model"] = model

    monkeypatch.setattr(llm, "AnthropicNarrator", _Probe)
    monkeypatch.setenv("WAYFINDER_LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("WAYFINDER_LLM_MODEL", "some-pinned-model")
    get_narrator()
    assert captured["model"] == "some-pinned-model"
