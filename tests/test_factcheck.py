from datetime import date

import anthropic
import pytest

from app.citation.factcheck import (
    CORRECT,
    INCORRECT,
    NOT_IN_REGISTER,
    OUTDATED,
    _Claim,
    _FactCheckOutput,
    check_facts,
    summarize_verdicts,
)
from app.models import Fact


class _Usage:
    input_tokens = 1000
    output_tokens = 200


class _FakeParsedResponse:
    def __init__(self, parsed_output):
        self.parsed_output = parsed_output
        self.usage = _Usage()


class _FakeMessages:
    def __init__(self, result=None, exc=None):
        self._result = result
        self._exc = exc
        self.kwargs = None

    def parse(self, **kwargs):
        self.kwargs = kwargs
        if self._exc:
            raise self._exc
        return _FakeParsedResponse(self._result)


class _FakeClient:
    def __init__(self, result=None, exc=None):
        self.messages = _FakeMessages(result=result, exc=exc)


def _facts() -> list[Fact]:
    return [
        Fact(
            id=1, organization_id=1, topic="Zorgverzekering", label="Verplicht eigen risico", value="€ 385 per jaar",
            valid_from=date(2026, 1, 1), valid_until=date(2026, 12, 31),
            source_organization="Rijksoverheid", source_url="https://www.rijksoverheid.nl/x",
        ),
        Fact(
            id=2, organization_id=1, topic="Zorgverzekering", label="Verplicht eigen risico", value="€ 400 per jaar",
            valid_from=date(2027, 1, 1), valid_until=date(2027, 12, 31),
            source_organization="Rijksoverheid", source_url="https://www.rijksoverheid.nl/x",
        ),
    ]


def test_no_facts_skips_llm_call(monkeypatch):
    def fail(*a, **kw):
        raise AssertionError("zonder register mag er geen call gedaan worden")

    monkeypatch.setattr(anthropic, "Anthropic", fail)

    assert check_facts("Het eigen risico is € 385.", []) is None


def test_claims_are_returned_with_cost_and_register_in_prompt(monkeypatch):
    fake = _FakeClient(
        result=_FactCheckOutput(
            claims=[
                _Claim(claim="eigen risico is € 385", fact_id=1, verdict=CORRECT, explanation="Klopt voor 2026."),
                _Claim(claim="eigen risico is € 350", fact_id=1, verdict=INCORRECT, explanation="Register: € 385."),
            ]
        )
    )
    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **kw: fake)

    outcome = check_facts("Het eigen risico is € 385.", _facts(), today=date(2026, 11, 28))

    assert [c.verdict for c in outcome.claims] == [CORRECT, INCORRECT]
    assert outcome.cost_usd > 0
    content = fake.messages.kwargs["messages"][0]["content"]
    assert "id=1" in content and "€ 385 per jaar" in content
    assert "2026-11-28" in fake.messages.kwargs["system"]


def test_unknown_fact_id_or_verdict_falls_back_to_not_in_register(monkeypatch):
    fake = _FakeClient(
        result=_FactCheckOutput(
            claims=[
                _Claim(claim="premie is € 100", fact_id=99, verdict=INCORRECT, explanation="..."),
                _Claim(claim="eigen risico € 385", fact_id=1, verdict="misschien", explanation="..."),
                _Claim(claim="eigen risico € 375", fact_id=None, verdict=OUTDATED, explanation="..."),
            ]
        )
    )
    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **kw: fake)

    outcome = check_facts("tekst", _facts())

    assert [(c.fact_id, c.verdict) for c in outcome.claims] == [
        (None, NOT_IN_REGISTER),
        (1, NOT_IN_REGISTER),
        (None, NOT_IN_REGISTER),
    ]


def test_api_failure_degrades_to_none(monkeypatch):
    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **kw: _FakeClient(exc=RuntimeError("rate limit")))

    assert check_facts("tekst", _facts()) is None


def test_summarize_verdicts_counts_each_type():
    counts = summarize_verdicts([CORRECT, CORRECT, OUTDATED, "onzin"])
    assert counts == {CORRECT: 2, OUTDATED: 1, INCORRECT: 0, NOT_IN_REGISTER: 0}
