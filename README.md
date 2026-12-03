# IT Desk – Helpdesk & Asset Management

Flask + SQLite app: tickets, categories, priorities with SLA timers, technician assignment, resolution workflow,
asset inventory, maintenance history, warranty/maintenance-due alerts, and a dashboard.

## demo
---
![images](demo/IT.PNG)
---
---
![images](demo/IT2.PNG)
---
---
![images](demo/IT3.PNG)
---
---
![images](demo/IT4.PNG)
---
## Run
```
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py        # http://localhost:5000  (sample data is seeded on first run)
pytest               # run tests
```
Env vars: `SECRET_KEY` (set in production), `PORT`, `FLASK_DEBUG=1`. Production: `gunicorn "app:create_app()"`.

## Design
- `schema.sql`: users (technicians), categories, tickets, ticket_events (audit trail), assets, maintenance; foreign keys + indexes.
- SLA hours by priority: Critical 4, High 8, Medium 24, Low 72 (`SLA_HOURS` in `app.py`); overdue tickets are flagged.
- Resolving/closing a ticket requires a resolution summary; every change is logged to ticket history.
- Parameterized SQL everywhere, Jinja auto-escaping, CSRF token on all POSTs, server-side validation.
- Ideas to extend: authentication/roles, email notifications, file attachments, CSV export, REST API.
