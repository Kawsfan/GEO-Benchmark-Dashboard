"""
Juistheidscheck — toetst de concrete beweringen in een AI-antwoord aan het
feitenregister (`app.models.Fact`).

Waar C9 meet óf een organisatie genoemd wordt, meet dit of het antwoord
klopt: noemt de AI het juiste bedrag, de juiste termijn, de juiste
voorwaarde en de juiste instantie? Bedoeld voor organisaties waarvoor een
fout antwoord een risico is (bijvoorbeeld overheidsinformatie).

Eén Claude-call per AI-antwoord, en alleen als er feiten voor het onderwerp
van de prompt in het register staan — zonder register valt er niets te
toetsen en wordt er ook niet betaald. Per bewering één oordeel:

- `correct`: komt overeen met een feit dat op de peildatum geldig is;
- `outdated`: komt overeen met een feit waarvan de geldigheid verlopen is;
- `incorrect`: spreekt een feit in het register tegen;
- `not_in_register`: concrete bewering waar het register (nog) niets over
  zegt — een signaal voor de redactie om het register aan te vullen, géén
  oordeel over de juistheid.

Faalt de call (geen credentials, rate limit, ongeldig antwoord), dan geeft
de check `None` terug en blijft de citatie-run gewoon bestaan, zonder
juistheidsoordeel.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date

from pydantic import BaseModel, Field

from app.citation.providers import _estimate_cost
from app.models import Fact

FACTCHECK_MODEL = os.environ.get("GEO_DASHBOARD_FACTCHECK_MODEL", "claude-haiku-4-5")

CORRECT = "correct"
OUTDATED = "outdated"
INCORRECT = "incorrect"
NOT_IN_REGISTER = "not_in_register"
VERDICTS = (CORRECT, OUTDATED, INCORRECT, NOT_IN_REGISTER)


class _Claim(BaseModel):
    claim: str = Field(description="De bewering zoals die in het AI-antwoord staat, kort en letterlijk waar mogelijk.")
    fact_id: int | None = Field(
        description="Het id van het feit uit het register waar deze bewering over gaat, of null als het register er niets over zegt."
    )
    verdict: str = Field(description="'correct', 'outdated', 'incorrect' of 'not_in_register'.")
    explanation: str = Field(description="Eén zin in het Nederlands: waarom dit oordeel.")


class _FactCheckOutput(BaseModel):
    claims: list[_Claim]


@dataclass
class ClaimResult:
    claim: str
    fact_id: int | None
    verdict: str
    explanation: str


@dataclass
class FactCheckOutcome:
    claims: list[ClaimResult] = field(default_factory=list)
    cost_usd: float = 0.0


def _format_date(d: date | None) -> str:
    return d.isoformat() if d else "onbekend"


def _register_block(facts: list[Fact]) -> str:
    lines = []
    for f in facts:
        lines.append(
            f"- id={f.id} | {f.label}: {f.value} | geldig van {_format_date(f.valid_from)} "
            f"tot {_format_date(f.valid_until)} | bron: {f.source_organization} ({f.source_url})"
        )
    return "\n".join(lines)


def _system_prompt(today: date) -> str:
    return f"""Je controleert een AI-antwoord op een burgervraag tegen een register met
officiële feiten. Peildatum: {today.isoformat()}.

Haal uit het antwoord alleen concrete, controleerbare beweringen: bedragen,
percentages, termijnen, data, leeftijdsgrenzen, voorwaarden en naar welke
instantie of website de burger wordt verwezen. Sla algemene uitleg, adviezen
en meningen over.

Geef per bewering één oordeel:
- correct: komt overeen met een feit uit het register dat op de peildatum geldig is.
- outdated: komt overeen met een feit waarvan de geldigheidsperiode vóór de peildatum is geëindigd.
- incorrect: spreekt een feit uit het register tegen.
- not_in_register: het register zegt niets over deze bewering.

Gebruik uitsluitend het register als maatstaf, niet je eigen kennis. Twijfel
je of een feit over hetzelfde gaat, kies dan not_in_register. Geef bij
correct, outdated en incorrect altijd het fact_id van het feit waar je mee
vergelijkt."""


def check_facts(response_text: str, facts: list[Fact], today: date | None = None) -> FactCheckOutcome | None:
    if not response_text or not facts:
        return None

    try:
        import anthropic
    except ImportError:
        return None

    today = today or date.today()
    try:
        client = anthropic.Anthropic()
        response = client.messages.parse(
            model=FACTCHECK_MODEL,
            max_tokens=2048,
            system=_system_prompt(today),
            messages=[
                {
                    "role": "user",
                    "content": f"Register:\n{_register_block(facts)}\n\nAI-antwoord:\n{response_text[:6000]}",
                }
            ],
            output_format=_FactCheckOutput,
        )
        parsed = response.parsed_output
    except Exception:  # noqa: BLE001 - de juistheidscheck is een verrijking, geen harde eis
        return None
    if parsed is None:
        return None

    known_ids = {f.id for f in facts}
    claims = []
    for c in parsed.claims:
        verdict = c.verdict if c.verdict in VERDICTS else NOT_IN_REGISTER
        fact_id = c.fact_id if c.fact_id in known_ids else None
        if fact_id is None and verdict != NOT_IN_REGISTER:
            # Een oordeel zonder geldig feit om tegen te toetsen is niet te verantwoorden.
            verdict = NOT_IN_REGISTER
        claims.append(ClaimResult(claim=c.claim, fact_id=fact_id, verdict=verdict, explanation=c.explanation))

    usage = getattr(response, "usage", None)
    cost = _estimate_cost(
        FACTCHECK_MODEL, getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None)
    )
    return FactCheckOutcome(claims=claims, cost_usd=cost)


def summarize_verdicts(verdicts: list[str]) -> dict[str, int]:
    counts = {v: 0 for v in VERDICTS}
    for v in verdicts:
        if v in counts:
            counts[v] += 1
    return counts
