"""Pilot rijksoverheid.nl — zorgverzekering.

Zet in de database klaar:
- de organisatie "Rijksoverheid" (rijksoverheid.nl, sector "Zorgverzekering");
- een promptset met de 38 burgervragen uit de vraag-en-antwoordpagina's over
  zorgverzekering op rijksoverheid.nl (de paginatitels, opgehaald op 28-11-2026);
- een eerste feitenregister, letterlijk overgenomen van die pagina's, met
  bron-URL en overnamedatum. Deze feiten zijn NIET redactioneel
  gecontroleerd: dat gebeurt in het dashboard ("Markeer gecontroleerd").

Idempotent: bestaande organisatie, prompts en feiten (zelfde label en
geldigheid) worden niet dubbel aangemaakt.

Gebruik:  python scripts/seed_rijksoverheid_zorgverzekering.py
"""

from __future__ import annotations

import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlmodel import Session, select  # noqa: E402

from app.database import engine, init_db  # noqa: E402
from app.models import CitationPrompt, Fact, Organization  # noqa: E402

ORG_NAME = "Rijksoverheid"
ORG_DOMAIN = "rijksoverheid.nl"
TOPIC = "Zorgverzekering"
RETRIEVED_ON = date(2026, 11, 28)
VA = "https://www.rijksoverheid.nl/onderwerpen/zorgverzekering/vraag-en-antwoord/"

PROMPTS = [
    "Moet een zorgverzekeraar mij accepteren voor een zorgverzekering?",
    "Is een zorgverzekering verplicht?",
    "Ben ik voor zorg verzekerd als ik in het buitenland woon?",
    "Wanneer betaal ik een eigen risico voor mijn zorg?",
    "Wat kan ik doen als ik veel zorgkosten heb?",
    "Heb ik een aanvullende zorgverzekering nodig?",
    "Ben ik voor zorg verzekerd als ik op vakantie ben in het buitenland?",
    "Wat kan ik doen als ik een klacht heb over mijn zorgverzekeraar?",
    "Zijn fysiotherapie en oefentherapie opgenomen in het basispakket?",
    "Is ziekenvervoer opgenomen in het basispakket van de zorgverzekering?",
    "Krijgt een asielzoeker zonder verblijfsvergunning een zorgverzekering?",
    "Kan ik ziektekosten via de belasting aftrekken?",
    "Kan ik zorgtoeslag krijgen?",
    "Kan ik korting krijgen op een collectieve zorgverzekering?",
    "Krijg ik een behandeling in een zelfstandig behandelcentrum vergoed?",
    "Krijg ik tandartskosten vergoed?",
    "Krijg ik te maken met wachttijden als ik zorg nodig heb?",
    "Welke misverstanden zijn er rond de zorgverzekering?",
    "Moet ik een boete betalen als ik niet op een ziekenhuisafspraak kom?",
    "Waar moet ik aan denken als ik wil overstappen naar een andere zorgverzekeraar?",
    "Welke polissen biedt de zorgverzekeraar?",
    "Wat kost het om een zorgverzekering af te sluiten?",
    "Krijg ik slaapmiddelen en kalmeringsmiddelen vergoed?",
    "Hoe zorg ik dat ik goed verzekerd ben voor zorgkosten?",
    "Wat verandert er in het basispakket van de zorgverzekering in 2026?",
    "Wat is het verschil tussen eigen bijdrage en eigen risico voor de zorgverzekering?",
    "Kan ik zorg krijgen die tijdelijk in het basispakket zit?",
    "Wanneer betaal ik een eigen bijdrage voor zorg?",
    "Wat gebeurt er als ik de premie van mijn zorgverzekering niet betaal?",
    "Wat gebeurt er als ik niet verzekerd ben voor de zorgverzekering?",
    "Wat gebeurt er met mijn zorgverzekering als ik in detentie zit?",
    "Wat is een aanvullende zorgverzekering?",
    "Hoe krijg ik een second opinion in de zorg?",
    "Welke zorg zit in het basispakket van de zorgverzekering?",
    "Zijn medische hulpmiddelen opgenomen in het basispakket?",
    "Hoe kan ik een zorgnota controleren?",
    "Mag ik een zorgverzekering afsluiten voor iemand anders?",
    "Waar vind ik informatie over de zorgverzekering in Nederlandse Gebarentaal?",
]

# Elke waarde staat letterlijk (of als directe samenvatting van één zin) op de
# genoemde bronpagina. Geen eigen aanvullingen, geen wetsverwijzingen die niet
# op de pagina staan.
FACTS = [
    dict(
        label="Verplicht eigen risico",
        value="€ 385 per jaar",
        valid_from=date(2026, 1, 1),
        valid_until=date(2026, 12, 31),
        source_url=VA + "eigen-risico-zorgverzekering",
        notes="Geldt voor zorg uit het basispakket, voor verzekerden van 18 jaar of ouder.",
    ),
    dict(
        label="Verplicht eigen risico",
        value="€ 400 per jaar",
        valid_from=date(2027, 1, 1),
        valid_until=date(2027, 12, 31),
        source_url=VA + "eigen-risico-zorgverzekering",
        notes="Bron: 'Vanaf 2027 is dat € 400.'",
    ),
    dict(
        label="Eigen risico voor kinderen tot 18 jaar",
        value="Geen eigen risico voor kinderen tot 18 jaar, voor alle zorg uit het basispakket",
        source_url=VA + "eigen-risico-zorgverzekering",
    ),
    dict(
        label="Eigen risico voor huisartsenzorg",
        value="Geen eigen risico voor huisartsenzorg (waaronder de huisartsenpost)",
        source_url=VA + "eigen-risico-zorgverzekering",
        notes="Ook geen eigen risico voor onder meer verloskundige zorg, kraamzorg en wijkverpleging.",
    ),
    dict(
        label="Gemiddelde premie basisverzekering",
        value="€ 1.884 per jaar (gemiddeld € 157 per maand)",
        valid_from=date(2026, 1, 1),
        valid_until=date(2026, 12, 31),
        source_url=VA + "premie-zorgverzekering",
        notes="Gemiddelde; premies verschillen per zorgverzekeraar en per verzekering.",
    ),
    dict(
        label="Premie voor kinderen onder 18 jaar",
        value="Geen premie voor kinderen onder de 18 jaar",
        source_url=VA + "premie-zorgverzekering",
    ),
    dict(
        label="Zorgverzekering opzeggen bij overstappen",
        value="Uiterlijk 31 december; een nieuwe zorgverzekering afsluiten kan tot 1 februari, met terugwerkende kracht vanaf 1 januari",
        source_url=VA + "overstappen-zorgverzekeraar",
        notes="Sluit u uiterlijk 31 december een nieuwe verzekering af, dan zegt de nieuwe verzekeraar de oude automatisch op.",
    ),
    dict(
        label="Zorgtoeslag: minimumleeftijd",
        value="18 jaar of ouder; de zorgtoeslag gaat in op de 1e dag van de maand na de maand waarin u 18 wordt",
        source_url=VA + "kan-ik-zorgtoeslag-krijgen",
    ),
    dict(
        label="Zorgtoeslag: inkomens- en vermogensgrenzen",
        value="De maximale hoogte van inkomen en vermogen staat op de site van Dienst Toeslagen (toeslagen.nl)",
        source_url=VA + "kan-ik-zorgtoeslag-krijgen",
        notes="Doorverwijzing: rijksoverheid.nl noemt de grenzen zelf niet.",
    ),
    dict(
        label="Niet verzekerd: termijn na brief CAK",
        value="Binnen 3 maanden na de brief van het CAK een zorgverzekering afsluiten, anders volgt een boete",
        source_url=VA + "wat-gebeurt-er-als-ik-niet-verzekerd-ben-voor-de-zorgverzekering",
    ),
    dict(
        label="Niet verzekerd: aanmelding door CAK",
        value="Na 2 boetes meldt het CAK u aan bij een zorgverzekeraar en houdt 12 maanden premie in (bestuursrechtelijke premie: 110% van de gemiddelde nominale premie)",
        source_url=VA + "wat-gebeurt-er-als-ik-niet-verzekerd-ben-voor-de-zorgverzekering",
    ),
]


def seed(session: Session) -> dict[str, int]:
    created = {"organization": 0, "prompts": 0, "facts": 0}

    org = session.exec(select(Organization).where(Organization.domain == ORG_DOMAIN)).first()
    if org is None:
        org = Organization(name=ORG_NAME, domain=ORG_DOMAIN, sector=TOPIC)
        session.add(org)
        session.commit()
        session.refresh(org)
        created["organization"] = 1

    existing_prompts = {
        p.prompt_text for p in session.exec(select(CitationPrompt).where(CitationPrompt.sector == TOPIC)).all()
    }
    for text in PROMPTS:
        if text not in existing_prompts:
            session.add(CitationPrompt(sector=TOPIC, prompt_text=text))
            created["prompts"] += 1

    existing_facts = {
        (f.label, f.valid_from, f.valid_until)
        for f in session.exec(select(Fact).where(Fact.organization_id == org.id, Fact.topic == TOPIC)).all()
    }
    for spec in FACTS:
        key = (spec["label"], spec.get("valid_from"), spec.get("valid_until"))
        if key in existing_facts:
            continue
        session.add(
            Fact(
                organization_id=org.id,
                topic=TOPIC,
                source_organization="Rijksoverheid",
                source_retrieved_on=RETRIEVED_ON,
                **spec,
            )
        )
        created["facts"] += 1

    session.commit()
    return created


if __name__ == "__main__":
    init_db()
    with Session(engine) as s:
        result = seed(s)
    print(
        f"Aangemaakt: {result['organization']} organisatie, {result['prompts']} prompts, "
        f"{result['facts']} feiten (nog niet redactioneel gecontroleerd)."
    )
