"""Feitenregister per organisatie — de officiële feiten waartegen de
juistheidscheck (`app/citation/factcheck.py`) AI-antwoorden toetst."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session, select

from app.database import get_session
from app.models import Fact, FactCheck, Organization, utcnow
from app.templating import templates

router = APIRouter(prefix="/organizations/{org_id}/facts", tags=["facts"])


def _parse_date(raw: str) -> date | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _optional(raw: str) -> str | None:
    return raw.strip() or None


def _facts_url(org_id: int) -> str:
    return f"/organizations/{org_id}/facts"


@router.get("")
def list_facts(org_id: int, request: Request, session: Session = Depends(get_session)):
    org = session.get(Organization, org_id)
    if org is None:
        return RedirectResponse(url="/organizations", status_code=303)
    facts = session.exec(
        select(Fact).where(Fact.organization_id == org_id).order_by(Fact.topic, Fact.label, Fact.valid_from)
    ).all()
    by_topic: dict[str, list[Fact]] = {}
    for f in facts:
        by_topic.setdefault(f.topic, []).append(f)
    return templates.TemplateResponse(
        request,
        "facts.html",
        {"organization": org, "by_topic": by_topic, "today": date.today()},
    )


@router.get("/new")
def new_fact_form(org_id: int, request: Request, session: Session = Depends(get_session)):
    org = session.get(Organization, org_id)
    if org is None:
        return RedirectResponse(url="/organizations", status_code=303)
    return templates.TemplateResponse(request, "fact_form.html", {"organization": org, "fact": None})


@router.post("/new")
def create_fact(
    org_id: int,
    topic: str = Form(...),
    label: str = Form(...),
    value: str = Form(...),
    source_organization: str = Form(...),
    source_url: str = Form(...),
    valid_from: str = Form(""),
    valid_until: str = Form(""),
    legal_reference: str = Form(""),
    canonical_url: str = Form(""),
    source_retrieved_on: str = Form(""),
    notes: str = Form(""),
    session: Session = Depends(get_session),
):
    if session.get(Organization, org_id) is None:
        return RedirectResponse(url="/organizations", status_code=303)
    session.add(
        Fact(
            organization_id=org_id,
            topic=topic.strip(),
            label=label.strip(),
            value=value.strip(),
            source_organization=source_organization.strip(),
            source_url=source_url.strip(),
            valid_from=_parse_date(valid_from),
            valid_until=_parse_date(valid_until),
            legal_reference=_optional(legal_reference),
            canonical_url=_optional(canonical_url),
            source_retrieved_on=_parse_date(source_retrieved_on),
            notes=_optional(notes),
        )
    )
    session.commit()
    return RedirectResponse(url=_facts_url(org_id), status_code=303)


@router.get("/{fact_id}/edit")
def edit_fact_form(org_id: int, fact_id: int, request: Request, session: Session = Depends(get_session)):
    org = session.get(Organization, org_id)
    fact = session.get(Fact, fact_id)
    if org is None or fact is None or fact.organization_id != org_id:
        return RedirectResponse(url=_facts_url(org_id), status_code=303)
    return templates.TemplateResponse(request, "fact_form.html", {"organization": org, "fact": fact})


@router.post("/{fact_id}/edit")
def update_fact(
    org_id: int,
    fact_id: int,
    topic: str = Form(...),
    label: str = Form(...),
    value: str = Form(...),
    source_organization: str = Form(...),
    source_url: str = Form(...),
    valid_from: str = Form(""),
    valid_until: str = Form(""),
    legal_reference: str = Form(""),
    canonical_url: str = Form(""),
    source_retrieved_on: str = Form(""),
    notes: str = Form(""),
    session: Session = Depends(get_session),
):
    fact = session.get(Fact, fact_id)
    if fact is not None and fact.organization_id == org_id:
        changed = (fact.value, fact.valid_from, fact.valid_until) != (
            value.strip(),
            _parse_date(valid_from),
            _parse_date(valid_until),
        )
        fact.topic = topic.strip()
        fact.label = label.strip()
        fact.value = value.strip()
        fact.source_organization = source_organization.strip()
        fact.source_url = source_url.strip()
        fact.valid_from = _parse_date(valid_from)
        fact.valid_until = _parse_date(valid_until)
        fact.legal_reference = _optional(legal_reference)
        fact.canonical_url = _optional(canonical_url)
        fact.source_retrieved_on = _parse_date(source_retrieved_on)
        fact.notes = _optional(notes)
        if changed:
            # Een gewijzigde waarde of geldigheid is niet meer wat de redactie controleerde.
            fact.verified_on = None
            fact.verified_by = None
        fact.updated_at = utcnow()
        session.add(fact)
        session.commit()
    return RedirectResponse(url=_facts_url(org_id), status_code=303)


@router.post("/{fact_id}/verify")
def verify_fact(
    org_id: int,
    fact_id: int,
    verified_by: str = Form(...),
    session: Session = Depends(get_session),
):
    fact = session.get(Fact, fact_id)
    if fact is not None and fact.organization_id == org_id and verified_by.strip():
        fact.verified_by = verified_by.strip()
        fact.verified_on = date.today()
        fact.updated_at = utcnow()
        session.add(fact)
        session.commit()
    return RedirectResponse(url=_facts_url(org_id), status_code=303)


@router.post("/{fact_id}/delete")
def delete_fact(org_id: int, fact_id: int, session: Session = Depends(get_session)):
    fact = session.get(Fact, fact_id)
    if fact is not None and fact.organization_id == org_id:
        # Eerdere juistheidschecks blijven bestaan, alleen zonder verwijzing naar dit feit.
        for check in session.exec(select(FactCheck).where(FactCheck.fact_id == fact_id)).all():
            check.fact_id = None
            session.add(check)
        session.delete(fact)
        session.commit()
    return RedirectResponse(url=_facts_url(org_id), status_code=303)
