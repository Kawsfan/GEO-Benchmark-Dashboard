"""Feitenregister-routes en de weergave van juistheidschecks op de citatiepagina."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, select


@pytest.fixture()
def client():
    from app.database import engine, init_db
    from app.main import app

    SQLModel.metadata.drop_all(engine)
    init_db()
    with TestClient(app) as c:
        yield c


def _org_id(client) -> int:
    from app.database import engine
    from app.models import Organization

    client.post("/organizations/new", data={"name": "Rijksoverheid", "domain": "rijksoverheid.nl", "sector": "Zorgverzekering"})
    with Session(engine) as session:
        return session.exec(select(Organization)).one().id


FACT_FORM = {
    "topic": "Zorgverzekering",
    "label": "Verplicht eigen risico",
    "value": "€ 385 per jaar",
    "source_organization": "Rijksoverheid",
    "source_url": "https://www.rijksoverheid.nl/onderwerpen/zorgverzekering",
    "valid_from": "2026-01-01",
    "valid_until": "2026-12-31",
}


def _fact():
    from app.database import engine
    from app.models import Fact

    with Session(engine) as session:
        return session.exec(select(Fact)).one()


def test_fact_crud_and_verification_flow(client):
    org_id = _org_id(client)

    resp = client.get(f"/organizations/{org_id}/facts")
    assert resp.status_code == 200
    assert "Nog geen feiten" in resp.text

    resp = client.post(f"/organizations/{org_id}/facts/new", data=FACT_FORM, follow_redirects=False)
    assert resp.status_code == 303
    resp = client.get(f"/organizations/{org_id}/facts")
    assert "€ 385 per jaar" in resp.text
    assert "Nog niet gecontroleerd" in resp.text
    fact = _fact()
    assert fact.valid_from == date(2026, 1, 1)

    client.post(f"/organizations/{org_id}/facts/{fact.id}/verify", data={"verified_by": "Eindredactie VWS"})
    fact = _fact()
    assert fact.verified_by == "Eindredactie VWS"
    assert fact.verified_on == date.today()

    # Alleen een toelichting wijzigen houdt de controle intact...
    client.post(f"/organizations/{org_id}/facts/{fact.id}/edit", data={**FACT_FORM, "notes": "Basispakket"})
    assert _fact().verified_by == "Eindredactie VWS"

    # ...maar een andere waarde moet opnieuw gecontroleerd worden.
    client.post(f"/organizations/{org_id}/facts/{fact.id}/edit", data={**FACT_FORM, "value": "€ 400 per jaar"})
    fact = _fact()
    assert fact.value == "€ 400 per jaar"
    assert fact.verified_by is None and fact.verified_on is None

    resp = client.get(f"/organizations/{org_id}/facts/{fact.id}/edit")
    assert resp.status_code == 200
    assert "€ 400 per jaar" in resp.text


def test_delete_fact_keeps_fact_checks_without_reference(client):
    from app.database import engine
    from app.models import CitationPrompt, CitationRun, FactCheck

    org_id = _org_id(client)
    client.post(f"/organizations/{org_id}/facts/new", data=FACT_FORM)
    fact = _fact()
    with Session(engine) as session:
        prompt = CitationPrompt(sector="Zorgverzekering", prompt_text="Hoe hoog is het eigen risico?")
        session.add(prompt)
        session.commit()
        run = CitationRun(organization_id=org_id, prompt_id=prompt.id, provider="claude", raw_response="€ 350")
        session.add(run)
        session.commit()
        session.add(FactCheck(citation_run_id=run.id, fact_id=fact.id, claim="€ 350", verdict="incorrect",
                              explanation="Register: € 385."))
        session.commit()

    resp = client.get(f"/organizations/{org_id}/citations")
    assert resp.status_code == 200
    assert "1 fout" in resp.text
    assert "Register: € 385." in resp.text
    assert "Verplicht eigen risico: € 385 per jaar" in resp.text

    client.post(f"/organizations/{org_id}/facts/{fact.id}/delete")
    with Session(engine) as session:
        check = session.exec(select(FactCheck)).one()
        assert check.fact_id is None


def test_citations_page_explains_missing_register(client):
    org_id = _org_id(client)
    resp = client.get(f"/organizations/{org_id}/citations")
    assert "niet op juistheid getoetst" in " ".join(resp.text.split())


def test_seed_script_is_idempotent():
    from sqlmodel import create_engine

    from scripts.seed_rijksoverheid_zorgverzekering import FACTS, PROMPTS, seed

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        first = seed(session)
        second = seed(session)

    assert first == {"organization": 1, "prompts": len(PROMPTS), "facts": len(FACTS)}
    assert second == {"organization": 0, "prompts": 0, "facts": 0}
    assert len(PROMPTS) == 38
