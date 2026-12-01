# SmartResolve

SmartResolve combines service desk ticketing, incident investigation, monitored endpoint availability, and synthetic security monitoring. The React and Vite frontend uses a FastAPI API with SQLAlchemy and SQLite.

## Start locally

Run these commands from the repository root in Terminal 1. Reuse the existing `.venv` and database if you already have them. Startup applies additive schema changes.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cd backend
export SMARTRESOLVE_ENV=development
export SMARTRESOLVE_DEMO_ENABLED=1
python -m app.provision --local-demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

In Terminal 2, from the repository root:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

- **SmartResolve Operations** opens at `http://127.0.0.1:5173/operations`. Sign in with an existing technician account or the local-only account provisioned above. The CLI uses the existing local demo settings in [app/provision.py](backend/app/provision.py). Set `SMARTRESOLVE_DEMO_TECH_EMAIL` and `SMARTRESOLVE_DEMO_TECH_PASSWORD` before provisioning to use your own local credentials. Provisioning preserves an existing account and password.
- **SmartResolve Connect** opens at `http://127.0.0.1:5173/connect`. Register or sign in as a user to submit tickets, use the rule-based support assistant, and track your own requests.
- API docs are at `http://127.0.0.1:8000/docs`. Override the frontend API origin with `VITE_API_URL` when using another port.

Use a separate SQLite database for production by setting `SMARTRESOLVE_DATABASE_URL` to its absolute SQLite URL. Set `SMARTRESOLVE_ENV=production` and supply a private `SMARTRESOLVE_SECRET_KEY` for durable sessions. Production mode always disables the scenario controls and demo seeding. The server uses `backend/smartresolve.db` by default when started from `backend`.

## Demo Control Center

Sign in to Operations and select **Demo Control Center**. Run one scenario or use **Load Demo Dataset**. Security-capable technicians and admins can run suspicious login, load the combined dataset, and reset it. Other technicians can run the network and service desk scenarios.

| Control | Records and follow-up |
| --- | --- |
| Trigger Network Outage | Records failed Atkins Library endpoint checks, creates related Wi-Fi tickets, and recommends a linked incident. Accept the recommendation in Incidents to open an investigation. |
| Trigger Suspicious Login Activity | Creates an account-access ticket and related synthetic login, lockout, phishing, account, endpoint, and unauthorized-access signals. Open Security Monitoring for the risk breakdown and linked recommendation. |
| Trigger Classroom AV Failure | Creates related projector tickets for Woodward Hall, Room 120. Review similarity, possible duplicates, and assignment recommendations. Use **Recommended incident groups** in Incidents to create an investigation. |
| Trigger Duplicate Tickets | Creates two docking station reports for the same room. Inspect the possible duplicate recommendation in ticket details. |
| Trigger Campus-Wide Software Issue | Creates LockDown Browser tickets for three affected cohorts with 135 reported users. Review the group in Incidents to open a case using the combined impact. |
| Simulate Network Recovery | Persists a successful endpoint check and recovery evidence. Ticket and incident closure requires technician action. |
| Simulate Unknown Status | Records an inconclusive endpoint check and displays Unknown. |
| Load Demo Dataset | Loads the outage, login, classroom, duplicate, and software scenarios in one transaction. |
| Reset Generated Demo Data | Prompts for confirmation, removes explicitly generated records and dependent links, and restores the configured demo endpoint from retained history. User-created records, staff accounts, and manually created incidents are retained. |

Rerunning a scenario reuses its generated records until reset. Recovery and Unknown are monitoring transitions. The dashboard and Operations pages refresh on updates and poll every 20 seconds.

The Building Network Availability Monitor reports the status of configured endpoints. Tests and placeholders appear under the test filter. Simulated checks are labeled **Simulated Demo**. Checks run every 120 seconds by default. Configure `SMARTRESOLVE_MONITOR_INTERVAL_SECONDS` between 30 and 3600 seconds. An endpoint becomes Unknown when disabled, inconclusive, or stale. Stored dates are interpreted as UTC and availability APIs send explicit UTC offsets. The browser displays those dates in its local timezone. Network Availability defaults to campus endpoints, with a separate toggle for test endpoints. Its 24-hour success rate divides successful checks by all valid checks, excludes Unknown checks, and requires at least two valid results. For live monitoring, only enter health-check URLs you own or are authorized to check, and add them to the server's exact `SMARTRESOLVE_APPROVED_ENDPOINTS` allowlist. Separate multiple entries with semicolons.

## Database and API changes

Startup adds nullable timestamps and demo identifiers to existing SQLite tables, along with security and incident investigation fields. The new `investigation_entries` table records technician notes, status changes, assignments, links, and resolution history. The additive `dismissed_recommendations` table remembers dismissed ticket-group fingerprints. Existing tables and records are retained. The legacy seeded examples are separate from scenario-generated records and survive a scenario reset.

- `GET /api/demo` reports whether the center is enabled. `POST /api/demo/{action}` triggers or resets scenarios. Reset requires `{"confirm":true}`.
- `GET /api/tickets/{id}/intelligence` provides category evidence, priority factors, similar tickets, incident links, and assignment recommendations. Ticket PATCH accepts a category correction.
- `POST /api/incidents`, `GET /api/incidents/recommendations`, and `PATCH /api/incidents/{id}` support incident creation and investigation. Use PUT or DELETE on `/api/incidents/{id}/tickets/{ticket_id}` to change links.
- `GET` and `PATCH /api/security-events/{id}` expose authorized event details and investigation updates. The security list includes linked incident counts. Incident recommendations have review, accept, and dismiss actions. Recommendations based on tickets use category, equipment or service text, location, and a 48-hour submission window. Reported impact is a sum across tickets.
- `GET /api/network-availability/{id}/suggestion` includes recovery evidence. `GET /api/network-availability/{id}/availability-summary` returns 24-hour counts, observed status transitions, and the success rate when supported. History accepts an offset. The dashboard includes recent investigation activity and a separate exact Open-status count.

## Verify

From the repository root:

```bash
(cd backend && ../.venv/bin/python -m pytest)
(cd frontend && npm test && npm run build)
git diff --check
```

The backend tests use a temporary SQLite database. They cover both portal roles, ticket classification and assignment, incident workflows, network transitions, security scoring, repeat scenario runs, dashboard counts, and reset safety. The capstone uses rule-based classification, risk, and recommendations. Technicians confirm investigation findings and closures. The project does not connect to university security logs.

## Implementation files

- **Database and startup** — `backend/app/{main,migrations,seed}.py`, `backend/app/models/__init__.py`, and `backend/app/schemas/__init__.py`.
- **HTTP APIs** — `backend/app/routers/{availability,dashboard,demo,incidents,network,portal,security,technicians,tickets}.py`.
- **Rules and workflows** — `backend/app/services/{availability,clock,correlation,demo,demo_config,intelligence,investigations,locations,monitor_scheduler,workload}.py`.
- **Operations UI** — `frontend/src/{App.jsx,index.css}`, `frontend/src/components/{InvestigationForm,MetricCard,OperationsDialog,Sidebar}.jsx`, `frontend/src/pages/{Dashboard,Demo,Incidents,Network,Security,Tickets}.jsx`, and `frontend/src/services/{dashboard,navigation,operations}.js`.
- **Verification and setup** — `backend/tests/{conftest,test_dashboard_consistency,test_demo_workflows,test_operations_refinement,test_services}.py`, `frontend/src/services/navigation.test.js`, `.gitignore`, and this README.

## Capstone presentation dataset

Choose **Demonstration → Demo Control Center → Load Capstone Dataset** with a security-authorized Operations account. From the repository root, the equivalent terminal command is:

```bash
cd backend
SMARTRESOLVE_DEMO_ENABLED=1 ../.venv/bin/python -m app.seed --capstone
```

The loader adds 20 tagged tickets, eight linked incidents, 12 fictional security signals, and up to three tagged technician profiles. It configures eight simulated building monitors and records a five-check history for each. Existing accounts, tickets, incidents, and monitor configurations are retained. Existing matching simulated monitors are reused, so workspace totals can exceed the capstone cohort counts.

For the walkthrough, open the Atkins Library incident and inspect its linked Wi-Fi tickets and endpoint failures. Then use **Simulate Network Recovery** to record a successful check while keeping the investigation open. In **Incidents**, the unlinked Woodward 142 Zoom Room camera reports demonstrate an incident recommendation. In **Security Monitoring**, the suspicious MFA and simulated payroll cases demonstrate scoring, evidence, and timelines. Keep demo mode and the monitoring scheduler enabled so the endpoint checks stay current.

Repeated loads reuse the tagged records and preserve technician updates. The confirmed reset removes generated tickets, incidents, events, and checks. Technician profiles are retained because they may have acquired ordinary assignments.
