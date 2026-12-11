# Human Rounds roadmap

High level only: what exists, what is being worked on, what comes next. No implementation detail (that lives in [docs/architecture](docs/architecture/README.md)) and no dates unless someone has committed to one. Anyone who sees an item here and can take it is welcome to: pick it, open a task in your own tracker, and link back.

Human Rounds is an appointment, intake and front-desk platform for hospitals, clinics and health centers, public or private. Hospital de Pinamar and its health centers (Argentina) are the first real deployment; everything below is written for any facility.

Horizons: **Done** (running today), **Now** (in progress), **Next** (decided direction, not started), **Later** (evaluated, not committed).

## Product

### Done

- Patient site: search by service, doctor or center; booking wizard with held slots and a confirmation step; referral-order upload read by AI; account and appointment history; ten languages.
- Booking chat on the site and over WhatsApp.
- Pre-consult interview with triage and a red-flag floor; doctor confirmation.
- Front-desk panel: request queue, «Pacientes de hoy», doctor agendas and calendar, patients, catalog editor, reports.
- Per-installation data packs (catalog, schedules, branding, legal texts) on top of one engine; a fictional example pack and a public demo.
- Booking rules as data: limits per patient, per service and per site; walk-in services never offer appointments; same-day opening.
- Pre-visit patient summary and lab-result reading in the patient account.
- EMR connector layer with a push to the hospital's record system (HSI) and a browser extension that loads the day's appointments into it; every external dependency (email, AI, EMR, identity) degrades without blocking a booking.
- Identity through a municipal or national portal, or DNI sign-up, chosen per installation.
- Privacy and audit: clinical access log, data-subject export and erasure, personal-data registry, PII scrubbing before any external AI call.
- Schema under migrations, parallel test suite, nightly full CI.

### Now

- Usability rounds on the patient site and the panel (search ranking, phone layouts, list wording, touch targets).
- Hospital onboarding: staff accounts, doctor accounts and catalog upkeep handed to the facility's own team.
- HSI extension: Chrome Web Store listing.
- Keeping the municipal installation on tested release packages.

### Next

- Women's health module: pregnancy follow-up (visit schedule, reminders, check-up checklist, referral to the maternity service).
- WhatsApp identity verification on the production number.
- Second installation outside Pinamar, public or private, to prove the pack model on a different catalog.
- Reading clinical history from the EMR into the pre-visit summary (today it uses our own records and uploaded orders).

### Later

- Teleconsulta: a video appointment through the same request and approval flow ([design](docs/roadmap/teleconsulta.md)).
- Connectors for other countries' EMR, coverage and identity services.
- Self-hosted AI inference profile for facilities that cannot send data to a cloud model.

## Grants

Intentions, not commitments to apply. The point is that the product shapes below keep programs reachable, so the team does not have to hunt for them one by one. Programs and their dates are external, not commitments of ours, and may be stale: check the program page before planning against a date. The list follows the project's weekly grant calendar.

Intentions that open doors:

- **Open source.** Publish the code under AGPL-3.0, for example to qualify for Mozilla Foundation programs. The code is licensed AGPL-3.0 but the repository is not public yet; publication is a fresh single-commit cut, never the existing history, and waits on five institutional approvals (data processing agreement, data map, clinical safety, high availability, incident response) and pre-publication checks ([readiness](docs/roadmap/tier7-readiness.md)). Until those are signed, nothing is published.
- **Women's health.** The module above makes the product eligible for women's and maternal health programs.
- **A large-city letter of intent.** Some city-focused programs require a signed letter from a city; see Sales and partnerships.

Programs worth watching:

| Program | Admission requirement | Nearest known window |
|---|---|---|
| [Mozilla, Human-Scale AI Incubator](https://www.mozillafoundation.org/en/what-we-do/grantmaking/incubator/human-scale-ai/) | working technology in use, open license | last call closed 2026-11-20; repeat not announced |
| [NLnet](https://nlnet.nl/funding.html) | open license for everything funded; EUR 5-50k | 2027-01-03, 2027-03-03, then every odd month |
| [Digital Public Goods Alliance registration](https://www.digitalpublicgoods.net/digital-public-goods/submission-guide) | open code, documentation, DPG principles | rolling, after publication |
| [AWS Health Impact Initiative](https://aws.amazon.com/about-aws/our-impact/health-impact-initiative) | health tech; themes include access and women's and children's health | rolling |
| [UNICEF Venture Fund](https://www.unicefventurefund.org/apply-funding) | company registered in a program country, prototype, open license | rolling; next thematic round expected spring 2027 (estimate) |
| [Rockefeller Foundation and OpenAI Foundation, Cities Deliver](https://www.rockefellerfoundation.org/cities-deliver-ai-solutions-for-public-services) | letter from the city, legal entity, evaluation and responsible-AI plan | round 2 on 2027-03-01 (invited applicants only) |
| [Google.org Impact Challenges](https://www.google.org/impact-challenges/ai-government-innovation) | nonprofit or social enterprise with a government partner | new series expected around 2027-02 (estimate) |
| [AI for Good, Innovation Factory](https://aiforgood.itu.int/eventcat/innovation/) and [Impact Awards](https://aiforgood.itu.int/ai-for-good-impact-awards/) | legal entity, short deck, working system | Impact Awards 2027-01-15 to 2027-03-31; women-entrepreneurs session 2027-06-23 (estimate) |
| [Impact4kids](https://www.innovation4kids.org/en/impact4kids-2026-2027) | child and maternal health solution | next edition about mid-2027 (estimate); needs the women's health module |

## Sales and partnerships

- Keep Pinamar as the reference deployment and the real case behind every claim we make; claims stay at inventory facts until post-deployment data exists.
- Find a large city willing to sign a letter of intent to adopt the system (required by some grants above).
- Pilot with a second facility, public or private; a private clinic is as good a fit as a municipal hospital.
- Work with the development partners who take over the technical items below.
- Maintain the public site and demo so a facility can see the product without a call.
- Decide a product launch listing (Product Hunt or similar) once a second installation exists.

## Technical

Reserved for the engineering team. Add your items here (design system, admin panel front end, anything you want to take) in the same Done / Now / Next / Later shape.
