# LeadPilot AI — AI-Powered Business Automation & Lead Management Platform

**LeadPilot AI** is a production-ready web application built with **Python Flask, SQLite, HTML, CSS, JavaScript, and Google Gemini API** for the **Codenixia Round-1 Practical Assessment (AI / LLM / Automation Internship Program)**.

---

## Codenixia Mandatory Modules Coverage

| Assessment Module | Implementation in LeadPilot AI |
| :--- | :--- |
| **AI Assistant / Chatbot** | Floating multi-turn AI chatbot (`POST /api/chat`) integrated with Google Gemini API (`gemini-3.5-flash-lite`) + smart local fallback; answers business automation and AI/LLM training queries. |
| **Lead Capture System** | Interactive lead capture form (`POST /api/leads`) with client-side & server-side validation for contact info, role, company size, budget, timeline, and automation goals. |
| **Data Storage** | Persistent SQLite database (`instance/leadpilot.db`) with `leads`, `automation_logs`, and `admin_users` tables, plus formula-safe CSV export (`/admin/export.csv`). |
| **Automation Workflow** | End-to-end automated pipeline: Form Submission → AI Qualification (`0–100` score & `HOT/WARM/COLD` tier) → Personalized Auto-Reply Generation (with optional live SMTP email & admin alert) → Persistent Activity Logging. |
| **Dashboard / Admin View** | Session-authenticated Admin Portal (`/admin/login` → `/admin`) with Chart.js analytics, searchable lead table, 5-stage drag-and-drop Kanban pipeline (`New → Contacted → Qualified → Converted → Lost`), lead inspector modal, and automation logs. |
| **Deployment** | Ready for Render (`Procfile`, `render.yaml`, `gunicorn`) and Docker (`Dockerfile`). |

---

## System Architecture & Data Flow

![LeadPilot AI System Architecture](docs/architecture-diagram.svg)

```mermaid
flowchart LR
    U[Visitor / Admin Browser] -->|Submit Lead Form| API1[POST /api/leads]
    U -->|Ask Chatbot| API2[POST /api/chat]
    U -->|Manage Pipeline / Export| ADM[Admin Routes /admin/*]

    API1 --> VAL[Validation & Sanitization]
    VAL --> AUTO[Automation Workflow Engine]
    AUTO --> AI[Gemini AI Service + Local Fallback]
    API2 --> AI

    AI -->|Score 0-100, Tier, Personalized Reply| AUTO
    AUTO -->|Store Lead + Audit Logs| DB[(SQLite Database)]
    AUTO -->|Optional SMTP Email + Alert| SMTP[SMTP Mail Server]

    ADM -->|Auth Check PBKDF2 Session| DB
    ADM -->|Analytics, Kanban, Logs, CSV| U
```

---

## Technology Stack

- **Language:** Python 3.13
- **Web Framework:** Flask 3.1, Jinja2, Gunicorn
- **AI / LLM Integration:** Google Gemini REST API (`gemini-3.5-flash-lite`) + Deterministic Local Fallback Engine
- **Database & Export:** SQLite (`sqlite3` with parameterized queries), Python `csv` (formula-injection safe)
- **Frontend:** Semantic HTML5, Responsive CSS3, Vanilla JavaScript, Chart.js 4
- **Testing & Hosting:** Pytest, Render (`render.yaml`, `Procfile`), Docker (`Dockerfile`)

---

## Project Structure

```text
leadpilot-ai/
├── app.py                         # Flask app factory, public & admin routes
├── config.py                      # Environment configuration loader
├── database.py                    # SQLite schema, demo seeding, and query helpers
├── services/
│   ├── ai_service.py              # Gemini REST API integration + smart fallback engine
│   └── automation_service.py      # Validation, AI intake workflow, SMTP dispatch, logging
├── templates/
│   ├── base.html                  # Shared HTML layout
│   ├── index.html                 # Modern landing page, lead form & AI chatbot
│   ├── login.html                 # Admin login page
│   └── admin.html                 # Analytics, Lead Table, Kanban Pipeline & Logs
├── static/
│   ├── css/style.css              # Public landing page & chatbot responsive styles
│   ├── css/admin.css              # Admin dashboard, Kanban & modal styles
│   ├── js/main.js                 # Form validation, AI result card, chatbot widget
│   └── js/admin.js                # Chart.js analytics, search, Kanban drag-drop, modal
├── docs/
│   └── architecture-diagram.svg   # Visual system architecture diagram
├── tests/
│   └── test_app.py                # Automated pytest suite
├── .env.example
├── requirements.txt
├── Procfile
├── render.yaml
└── Dockerfile
```

---

## Running Locally

### 1. Navigate to the project folder
```bash
cd leadpilot-ai
```

### 2. Create & activate a virtual environment
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure environment variables
Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```
Edit `.env` as needed:
- `GEMINI_API_KEY`: Your Google AI Studio API key (optional—without it, LeadPilot AI uses its Smart Fallback Engine seamlessly).
- `SECRET_KEY`: Random production secret key.
- `ADMIN_USERNAME` / `ADMIN_PASSWORD`: Admin login credentials (defaults: `admin` / `LeadPilot2026!`).
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `ADMIN_NOTIFY_EMAIL`: Optional SMTP credentials if you want live emails sent on lead submission.

### 5. Run the application
```bash
python app.py
```
Visit:
- **Public Landing Page & AI Chatbot:** http://localhost:5000
- **Admin Dashboard:** http://localhost:5000/admin

### 6. Run automated tests
```bash
python -m pytest -v
```

---

## Deploying to Render

1. Push the `leadpilot-ai` folder to a **public/accessible GitHub repository**.
2. In **Render**, choose **New + → Blueprint** (using `render.yaml`) or **New + → Web Service**.
3. Confirm settings:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60`
4. Set Environment Variables in Render:
   - `FLASK_ENV=production`
   - `SECRET_KEY` (auto-generated or random string)
   - `GEMINI_API_KEY` (your Gemini API key)
   - `ADMIN_USERNAME` and `ADMIN_PASSWORD`
5. *(Optional)* Attach a Render Persistent Disk at `/var/data` and set `DATABASE_PATH=/var/data/leadpilot.db` to persist SQLite data across redeploys.

---

## 5–7 Minute Demo Video Outline (For Assessment Submission)

1. **0:00–1:00 — Architecture Overview:** Show `docs/architecture-diagram.svg` and explain the Flask + Gemini API + SQLite + Automation data flow.
2. **1:00–2:15 — Landing Page & Gemini AI Chatbot:** Walk through the responsive landing page, open the AI chatbot, ask a business/automation question and a course/training question, and show the response.
3. **2:15–3:45 — Lead Capture & Live AI Qualification:** Demonstrate client-side validation on invalid input, then submit a realistic high-intent lead and highlight the instant `0–100` score, `HOT/WARM/COLD` classification, AI reasoning, and personalized auto-reply.
4. **3:45–5:30 — Admin Dashboard, Pipeline & Logs:** Log in at `/admin/login`, tour the KPI cards & Chart.js charts, search/filter leads, move a lead across the 5-stage Kanban pipeline (`New → Qualified → Converted`), inspect notes, view the **Automation Activity Logs**, and export a CSV.
5. **5:30–6:30 — Code Structure & Live Deployment:** Briefly show the modular codebase (`app.py`, `database.py`, `services/`) and the live hosted Render URL.

---

## Submission Checklist

- [ ] GitHub Repository Link
- [ ] Live Hosted Project Link (Render)
- [ ] 5–7 Minute Demo Video
- [x] Project Architecture Diagram (`docs/architecture-diagram.svg` + Mermaid diagram in `README.md`)
- [x] README / Documentation (`README.md`)
