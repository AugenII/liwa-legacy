# Liwa Legacy

**Team Astra | Tatweer Hackathon 2026 | Community Track | COM-P002**

Liwa Legacy is a proposed visitor-to-artisan commission coordination tool that helps heritage artisans and productive families in Liwa turn initial visitor interest into customized craft requests, quotations and repeat commercial opportunities through their existing sales channels.

## Check-in 2 — 10 December 2026

- [First piece of work: technical design and worked example](docs/check-in-2-design.md)
- [Development plan and real-user validation](docs/development-plan.md)
- [AI assistance and evidence disclosure](docs/ai-disclosure.md)

A synthetic working core now exists (Python, Flask, SQLite3). It has not been tested by real users. No real artisan, order, payment, or income is claimed. A separate earlier browser-only prototype is reported in the Community Lab's internal records; its original source is not included here. The worked example in the design doc is fictional, and the seeded database is fictional too.

## Run the synthetic core

From this directory:

```bash
pip install -r requirements.txt && python app.py
pytest
```

The first run creates `data/synthetic_demo.sqlite`. That file is demo data, not a record of real artisans or orders. Sign in with the credentials printed on the login screen (`visitor` / `demo` and `maker` / `demo`). Delete that file and start again to restore the opening batch (capacity 8, 2 already reserved).

## What makes the approach different?

The proposed focus is artisan-controlled customization, quotations, capacity and repeat requests linked to a visitor encounter, not a new marketplace or payment platform. We will validate the remaining workflow gap against Siaa, Al Ghadeer, WhatsApp Business and other existing commission tools. No partnership with them is implied.

## Milestone 3 — 15 December 2026

Implement a working commission flow, conduct tests with at least two genuine users in the UAE who operate it themselves, obtain written feedback and record the working core being used. A genuine Liwa artisan and a relevant prospective buyer are preferred. Remote testing is permitted by the organizer's 10 December email.

No real artisan, order, payment, partnership or income outcome is claimed. Publish only synthetic or explicitly authorized anonymized data; do not copy real craft photographs or designs without permission. No private commercial or participant information belongs in this public repository.

Software license selection is pending Team Astra's confirmation; third-party libraries must be used under their applicable licenses.
