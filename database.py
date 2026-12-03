import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from werkzeug.security import generate_password_hash

from config import Config


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def get_db(db_path: str):
    """Yield a SQLite connection with row factory and foreign keys enabled."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(
    db_path: str,
    admin_username: str = Config.ADMIN_USERNAME,
    admin_password: str = Config.ADMIN_PASSWORD,
    seed_demo: bool = True,
) -> None:
    """Create schema, ensure admin account exists, and optionally seed demo data."""
    with get_db(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                company TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL DEFAULT '',
                company_size TEXT NOT NULL DEFAULT '',
                budget TEXT NOT NULL DEFAULT '',
                timeline TEXT NOT NULL DEFAULT '',
                service_interest TEXT NOT NULL DEFAULT '',
                message TEXT NOT NULL,
                ai_score INTEGER NOT NULL DEFAULT 50 CHECK(ai_score >= 0 AND ai_score <= 100),
                temperature TEXT NOT NULL DEFAULT 'WARM' CHECK(temperature IN ('HOT', 'WARM', 'COLD')),
                ai_reasoning TEXT NOT NULL DEFAULT '',
                ai_next_action TEXT NOT NULL DEFAULT '',
                qualification_engine TEXT NOT NULL DEFAULT 'Gemini AI',
                auto_reply_subject TEXT NOT NULL DEFAULT '',
                auto_reply_body TEXT NOT NULL DEFAULT '',
                pipeline_stage TEXT NOT NULL DEFAULT 'New'
                    CHECK(pipeline_stage IN ('New', 'Contacted', 'Qualified', 'Converted', 'Lost')),
                source TEXT NOT NULL DEFAULT 'Lead Form',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS automation_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NULL,
                event_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'SUCCESS'
                    CHECK(status IN ('SUCCESS', 'WARNING', 'INFO', 'ERROR')),
                details TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_leads_temperature ON leads(temperature);
            CREATE INDEX IF NOT EXISTS idx_leads_stage ON leads(pipeline_stage);
            CREATE INDEX IF NOT EXISTS idx_leads_created_at ON leads(created_at);
            CREATE INDEX IF NOT EXISTS idx_logs_created_at ON automation_logs(created_at);
            CREATE INDEX IF NOT EXISTS idx_logs_event_type ON automation_logs(event_type);
            """
        )

        # Ensure configured admin user exists
        existing_admin = conn.execute(
            "SELECT id FROM admin_users WHERE username = ?", (admin_username,)
        ).fetchone()
        if not existing_admin:
            conn.execute(
                "INSERT INTO admin_users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                (
                    admin_username,
                    generate_password_hash(admin_password),
                    "admin",
                    utc_now_iso(),
                ),
            )

        if seed_demo:
            lead_count = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
            if lead_count == 0:
                _seed_demo_data(conn)


def _seed_demo_data(conn: sqlite3.Connection) -> None:
    """Populate realistic initial leads and automation logs for first-run showcase."""
    now = datetime.now(timezone.utc)

    def ts(days_ago: int, hours_ago: int = 0) -> str:
        dt = now - timedelta(days=days_ago, hours=hours_ago)
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    demo_leads = [
        {
            "name": "Sarah Jenkins",
            "email": "s.jenkins@finscale.io",
            "company": "FinScale Technologies",
            "phone": "+1 (415) 890-3321",
            "role": "VP of Revenue Operations",
            "company_size": "51-200 employees",
            "budget": "$10,000 - $25,000",
            "timeline": "Immediate (< 30 days)",
            "service_interest": "End-to-End AI Lead Pipeline",
            "message": "We process 1,200+ inbound B2B leads monthly and lose deals due to 6-hour manual response delays. Looking to deploy Gemini-powered instant qualification and CRM sync this month.",
            "ai_score": 94,
            "temperature": "HOT",
            "ai_reasoning": "Decision-maker (VP RevOps) with immediate <30 day timeline, strong $10k-$25k budget, and clear quantifiable pain point (1,200 leads/mo, 6h SLA gap).",
            "ai_next_action": "Schedule priority architecture call within 2 hours and share B2B RevOps case study.",
            "qualification_engine": "Gemini AI",
            "auto_reply_subject": "Priority Fast-Track: Automating FinScale's 1,200+ Monthly Leads",
            "auto_reply_body": "Hi Sarah,\n\nThank you for reaching out from FinScale Technologies. Eliminating a 6-hour response lag on 1,200+ monthly leads is exactly where LeadPilot AI delivers immediate ROI.\n\nBecause your rollout timeline is immediate, I've flagged your request for priority architecture review. We can walk through a live Gemini qualification workflow and CRM integration tailored to your $10,000 - $25,000 scope.\n\nBest regards,\nLeadPilot AI Automation Team",
            "pipeline_stage": "Qualified",
            "source": "Lead Form",
            "notes": "Confirmed HubSpot + Slack webhook integration needed.",
            "created_at": ts(5, 3),
            "updated_at": ts(2, 1),
        },
        {
            "name": "Marcus Chen",
            "email": "marcus@cloudpulse.ai",
            "company": "CloudPulse Systems",
            "phone": "+1 (650) 412-9904",
            "role": "Head of Growth",
            "company_size": "201-500 employees",
            "budget": "$25,000+",
            "timeline": "Immediate (< 30 days)",
            "service_interest": "Custom LLM Chatbot & Support Triage",
            "message": "Need an intelligent website assistant integrated with Gemini API that qualifies enterprise prospects and triggers automated onboarding emails.",
            "ai_score": 91,
            "temperature": "HOT",
            "ai_reasoning": "Enterprise growth leader with $25k+ budget and urgent deployment goal matching core AI chatbot & automated response capabilities.",
            "ai_next_action": "Send enterprise SLA overview and book technical scoping demo.",
            "qualification_engine": "Gemini AI",
            "auto_reply_subject": "CloudPulse Systems x LeadPilot AI — Enterprise Chatbot Scoping",
            "auto_reply_body": "Hi Marcus,\n\nGreat connecting with CloudPulse Systems! Deploying a Gemini-powered qualification assistant that routes enterprise prospects directly into automated onboarding is our core specialty.\n\nOur solutions architect has prepared a live sandbox demo for your team. Reply with your preferred slot this week and we'll get you launched fast.\n\nBest,\nLeadPilot AI Team",
            "pipeline_stage": "Converted",
            "source": "Lead Form",
            "notes": "Signed pilot agreement for Q1 rollout.",
            "created_at": ts(6, 5),
            "updated_at": ts(1, 2),
        },
        {
            "name": "Elena Rostova",
            "email": "elena@mediflowhealth.com",
            "company": "MediFlow Health",
            "phone": "+1 (312) 774-2019",
            "role": "Operations Director",
            "company_size": "51-200 employees",
            "budget": "$5,000 - $10,000",
            "timeline": "1-3 months",
            "service_interest": "Workflow & Follow-Up Automation",
            "message": "We want to automate patient clinic inquiry triage and send customized follow-up summaries to our intake coordinators.",
            "ai_score": 68,
            "temperature": "WARM",
            "ai_reasoning": "Solid mid-market budget ($5k-$10k) and clear workflow use case, with a 1-3 month planning horizon.",
            "ai_next_action": "Share healthcare intake automation blueprint and book discovery call next week.",
            "qualification_engine": "Gemini AI",
            "auto_reply_subject": "Automating Intake Triage at MediFlow Health",
            "auto_reply_body": "Hi Elena,\n\nThanks for contacting LeadPilot AI! Streamlining clinic inquiry triage and coordinator summaries can save hours of manual follow-up each day.\n\nI've attached our Workflow Automation Blueprint for Operations teams planning a 1-3 month rollout. Let us know when you'd like a 20-minute walkthrough.\n\nWarm regards,\nLeadPilot AI Team",
            "pipeline_stage": "Contacted",
            "source": "AI Chatbot",
            "notes": "Sent discovery invite for Thursday.",
            "created_at": ts(4, 2),
            "updated_at": ts(3, 4),
        },
        {
            "name": "David Okafor",
            "email": "david@nordicbuild.co",
            "company": "NordicBuild Supply",
            "phone": "+44 20 7946 0821",
            "role": "Managing Partner",
            "company_size": "11-50 employees",
            "budget": "$5,000 - $10,000",
            "timeline": "1-3 months",
            "service_interest": "Lead Scoring & CRM Pipeline",
            "message": "Our sales team spends too much time chasing unqualified quote requests. Interested in automated lead scoring 0-100 and priority alerts.",
            "ai_score": 76,
            "temperature": "HOT",
            "ai_reasoning": "Managing Partner (final decision maker) with well-defined scoring pain point and ready budget.",
            "ai_next_action": "Demonstrate 0-100 HOT/WARM/COLD scoring matrix and CSV reporting.",
            "qualification_engine": "Gemini AI",
            "auto_reply_subject": "Prioritizing High-Intent Quotes for NordicBuild Supply",
            "auto_reply_body": "Hi David,\n\nThank you for reaching out from NordicBuild Supply. Filtering out low-intent quote requests using AI 0-100 scoring ensures your sales team focuses only on high-value deals.\n\nWe'd love to show you how LeadPilot AI flags HOT leads in real time. Would Tuesday or Wednesday work for a quick demo?\n\nBest regards,\nLeadPilot AI Team",
            "pipeline_stage": "New",
            "source": "Lead Form",
            "notes": "",
            "created_at": ts(2, 6),
            "updated_at": ts(2, 6),
        },
        {
            "name": "Priya Nair",
            "email": "priya@brightcart.in",
            "company": "BrightCart Commerce",
            "phone": "+91 98201 44510",
            "role": "Product Manager",
            "company_size": "11-50 employees",
            "budget": "$1,000 - $5,000",
            "timeline": "3-6 months",
            "service_interest": "AI Chatbot Integration",
            "message": "Exploring AI chatbots for D2C merchant onboarding. Just gathering vendor comparisons for next quarter's roadmap.",
            "ai_score": 54,
            "temperature": "WARM",
            "ai_reasoning": "Relevant product fit for D2C onboarding chatbot, though smaller budget ($1k-$5k) and 3-6 month exploratory timeline.",
            "ai_next_action": "Send interactive ROI calculator and schedule Q2 follow-up.",
            "qualification_engine": "Gemini AI",
            "auto_reply_subject": "LeadPilot AI Overview & Merchant Onboarding Guide for BrightCart",
            "auto_reply_body": "Hi Priya,\n\nThanks for exploring LeadPilot AI for BrightCart Commerce! Since you're evaluating solutions for next quarter's roadmap, we've put together a concise comparison guide covering Gemini chatbot integration and automated lead routing.\n\nFeel free to reply whenever you're ready to test a prototype.\n\nBest,\nLeadPilot AI Team",
            "pipeline_stage": "Contacted",
            "source": "Lead Form",
            "notes": "Follow up at start of next month.",
            "created_at": ts(3, 1),
            "updated_at": ts(1, 5),
        },
        {
            "name": "Liam Gallagher",
            "email": "liam.g@freelancestudio.net",
            "company": "Independent Studio",
            "phone": "",
            "role": "Solo Consultant",
            "company_size": "1-10 employees",
            "budget": "< $1,000",
            "timeline": "Just exploring",
            "service_interest": "Workflow & Follow-Up Automation",
            "message": "Just curious how AI lead automation works for a one-person design portfolio.",
            "ai_score": 28,
            "temperature": "COLD",
            "ai_reasoning": "Solo consultant with <$1,000 budget and exploratory intent; low immediate commercial fit.",
            "ai_next_action": "Enroll in self-serve educational newsletter sequence.",
            "qualification_engine": "Gemini AI",
            "auto_reply_subject": "Getting Started with Lightweight Lead Automation",
            "auto_reply_body": "Hi Liam,\n\nThanks for stopping by LeadPilot AI! Even for solo consultants, automating first-response emails saves valuable creative time.\n\nHere's our free starter checklist on lead capture best practices. Reach out anytime as your studio grows!\n\nBest,\nLeadPilot AI Team",
            "pipeline_stage": "Lost",
            "source": "Lead Form",
            "notes": "Self-serve only; archived from active sales queue.",
            "created_at": ts(1, 8),
            "updated_at": ts(0, 12),
        },
        {
            "name": "Hannah Al-Mansoor",
            "email": "hannah@vertexlogistics.ae",
            "company": "Vertex Freight & Logistics",
            "phone": "+971 50 321 8840",
            "role": "Chief Digital Officer",
            "company_size": "201-500 employees",
            "budget": "$10,000 - $25,000",
            "timeline": "Immediate (< 30 days)",
            "service_interest": "End-to-End AI Lead Pipeline",
            "message": "Looking to replace spreadsheet lead tracking across 3 regional sales offices with an automated AI pipeline and instant executive analytics.",
            "ai_score": 88,
            "temperature": "HOT",
            "ai_reasoning": "C-level executive at 201-500 employee firm with immediate timeline and $10k-$25k budget replacing manual spreadsheets.",
            "ai_next_action": "Assign senior automation architect for immediate multi-office demo.",
            "qualification_engine": "Gemini AI",
            "auto_reply_subject": "Priority Response: Replacing Lead Spreadsheets at Vertex Logistics",
            "auto_reply_body": "Hi Hannah,\n\nThank you for reaching out from Vertex Freight & Logistics. Transitioning 3 regional offices from spreadsheets to a unified AI-qualified pipeline is something we can launch rapidly.\n\nI've prioritized your request for an executive walkthrough covering multi-stage pipeline tracking and real-time analytics.\n\nWarm regards,\nLeadPilot AI Team",
            "pipeline_stage": "New",
            "source": "Lead Form",
            "notes": "High-priority regional expansion opportunity.",
            "created_at": ts(0, 4),
            "updated_at": ts(0, 4),
        },
    ]

    for lead in demo_leads:
        cursor = conn.execute(
            """
            INSERT INTO leads (
                name, email, company, phone, role, company_size, budget, timeline,
                service_interest, message, ai_score, temperature, ai_reasoning,
                ai_next_action, qualification_engine, auto_reply_subject,
                auto_reply_body, pipeline_stage, source, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead["name"],
                lead["email"],
                lead["company"],
                lead["phone"],
                lead["role"],
                lead["company_size"],
                lead["budget"],
                lead["timeline"],
                lead["service_interest"],
                lead["message"],
                lead["ai_score"],
                lead["temperature"],
                lead["ai_reasoning"],
                lead["ai_next_action"],
                lead["qualification_engine"],
                lead["auto_reply_subject"],
                lead["auto_reply_body"],
                lead["pipeline_stage"],
                lead["source"],
                lead["notes"],
                lead["created_at"],
                lead["updated_at"],
            ),
        )
        lead_id = cursor.lastrowid
        conn.execute(
            """
            INSERT INTO automation_logs (lead_id, event_type, status, details, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                "LEAD_CAPTURED",
                "SUCCESS",
                f"Captured lead {lead['name']} ({lead['company']}) via {lead['source']}.",
                json.dumps({"email": lead["email"], "source": lead["source"]}),
                lead["created_at"],
            ),
        )
        conn.execute(
            """
            INSERT INTO automation_logs (lead_id, event_type, status, details, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                "AI_QUALIFICATION",
                "SUCCESS",
                f"Scored {lead['name']} at {lead['ai_score']}/100 ({lead['temperature']}) via {lead['qualification_engine']}.",
                json.dumps({"score": lead["ai_score"], "temperature": lead["temperature"]}),
                lead["created_at"],
            ),
        )
        conn.execute(
            """
            INSERT INTO automation_logs (lead_id, event_type, status, details, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                "AUTO_RESPONSE_SENT",
                "SUCCESS",
                f"Dispatched personalized {lead['temperature']} auto-response to {lead['email']}.",
                json.dumps({"subject": lead["auto_reply_subject"]}),
                lead["created_at"],
            ),
        )


def log_automation_event(
    db_path: str,
    event_type: str,
    details: str,
    status: str = "SUCCESS",
    lead_id: Optional[int] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> int:
    """Insert an automation activity log entry."""
    with get_db(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO automation_logs (lead_id, event_type, status, details, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                event_type,
                status,
                details,
                json.dumps(metadata or {}),
                utc_now_iso(),
            ),
        )
        return int(cursor.lastrowid)


def create_lead(db_path: str, data: dict[str, Any]) -> dict[str, Any]:
    """Persist a new lead and return its stored dictionary representation."""
    now = utc_now_iso()
    with get_db(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO leads (
                name, email, company, phone, role, company_size, budget, timeline,
                service_interest, message, ai_score, temperature, ai_reasoning,
                ai_next_action, qualification_engine, auto_reply_subject,
                auto_reply_body, pipeline_stage, source, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"],
                data["email"],
                data.get("company", ""),
                data.get("phone", ""),
                data.get("role", ""),
                data.get("company_size", ""),
                data.get("budget", ""),
                data.get("timeline", ""),
                data.get("service_interest", ""),
                data["message"],
                int(data["ai_score"]),
                data["temperature"],
                data.get("ai_reasoning", ""),
                data.get("ai_next_action", ""),
                data.get("qualification_engine", "Gemini AI"),
                data.get("auto_reply_subject", ""),
                data.get("auto_reply_body", ""),
                data.get("pipeline_stage", "New"),
                data.get("source", "Lead Form"),
                data.get("notes", ""),
                now,
                now,
            ),
        )
        lead_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row)


def list_leads(
    db_path: str,
    search: str = "",
    temperature: str = "",
    stage: str = "",
    sort: str = "newest",
) -> list[dict[str, Any]]:
    """Query leads with safe parameterized filtering and sorting."""
    clauses = []
    params: list[Any] = []

    if search:
        term = f"%{search.strip()}%"
        clauses.append(
            "(name LIKE ? OR email LIKE ? OR company LIKE ? OR service_interest LIKE ? OR message LIKE ?)"
        )
        params.extend([term, term, term, term, term])

    if temperature and temperature in Config.TEMPERATURES:
        clauses.append("temperature = ?")
        params.append(temperature)

    if stage and stage in Config.PIPELINE_STAGES:
        clauses.append("pipeline_stage = ?")
        params.append(stage)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    order_map = {
        "newest": "created_at DESC, id DESC",
        "oldest": "created_at ASC, id ASC",
        "score_desc": "ai_score DESC, id DESC",
        "score_asc": "ai_score ASC, id DESC",
    }
    order_sql = order_map.get(sort, "created_at DESC, id DESC")

    with get_db(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM leads {where_sql} ORDER BY {order_sql}",
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def get_lead_by_id(db_path: str, lead_id: int) -> Optional[dict[str, Any]]:
    """Fetch a single lead by primary key."""
    with get_db(db_path) as conn:
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row) if row else None


def update_lead(db_path: str, lead_id: int, updates: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Update allowed fields of an existing lead."""
    allowed = {
        "pipeline_stage",
        "notes",
        "ai_score",
        "temperature",
        "ai_reasoning",
        "ai_next_action",
        "qualification_engine",
        "auto_reply_subject",
        "auto_reply_body",
    }
    filtered = {k: v for k, v in updates.items() if k in allowed}
    if not filtered:
        return get_lead_by_id(db_path, lead_id)

    filtered["updated_at"] = utc_now_iso()
    assignments = ", ".join(f"{col} = ?" for col in filtered)
    values = list(filtered.values()) + [lead_id]

    with get_db(db_path) as conn:
        conn.execute(f"UPDATE leads SET {assignments} WHERE id = ?", values)
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row) if row else None


def delete_lead(db_path: str, lead_id: int) -> bool:
    """Delete a lead by ID; returns True if a row was removed."""
    with get_db(db_path) as conn:
        cursor = conn.execute("DELETE FROM leads WHERE id = ?", (lead_id,))
        return cursor.rowcount > 0


def list_automation_logs(
    db_path: str, event_type: str = "", limit: int = 100
) -> list[dict[str, Any]]:
    """Fetch recent automation logs joined with optional lead info."""
    safe_limit = max(1, min(int(limit), 500))
    clauses = []
    params: list[Any] = []
    if event_type:
        clauses.append("l.event_type = ?")
        params.append(event_type)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(safe_limit)

    with get_db(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT l.*, ld.name AS lead_name, ld.company AS lead_company
            FROM automation_logs l
            LEFT JOIN leads ld ON l.lead_id = ld.id
            {where_sql}
            ORDER BY l.created_at DESC, l.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def get_analytics_summary(db_path: str) -> dict[str, Any]:
    """Compute KPI metrics and chart datasets for the admin dashboard."""
    with get_db(db_path) as conn:
        totals = conn.execute(
            """
            SELECT
                COUNT(*) AS total_leads,
                COALESCE(ROUND(AVG(ai_score), 1), 0) AS avg_score,
                SUM(CASE WHEN temperature = 'HOT' THEN 1 ELSE 0 END) AS hot_leads,
                SUM(CASE WHEN temperature = 'WARM' THEN 1 ELSE 0 END) AS warm_leads,
                SUM(CASE WHEN temperature = 'COLD' THEN 1 ELSE 0 END) AS cold_leads,
                SUM(CASE WHEN pipeline_stage = 'Converted' THEN 1 ELSE 0 END) AS converted_leads,
                SUM(CASE WHEN pipeline_stage = 'Qualified' THEN 1 ELSE 0 END) AS qualified_leads
            FROM leads
            """
        ).fetchone()

        total_leads = totals["total_leads"] or 0
        converted = totals["converted_leads"] or 0
        conversion_rate = round((converted / total_leads) * 100, 1) if total_leads else 0.0

        log_count = conn.execute("SELECT COUNT(*) FROM automation_logs").fetchone()[0]

        stage_rows = conn.execute(
            "SELECT pipeline_stage, COUNT(*) AS cnt FROM leads GROUP BY pipeline_stage"
        ).fetchall()
        stage_counts = {stage: 0 for stage in Config.PIPELINE_STAGES}
        for row in stage_rows:
            stage_counts[row["pipeline_stage"]] = row["cnt"]

        # 7-day daily trend (including zero days)
        today = datetime.now(timezone.utc).date()
        day_labels = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
        trend_rows = conn.execute(
            """
            SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS cnt, ROUND(AVG(ai_score), 1) AS avg_score
            FROM leads
            WHERE substr(created_at, 1, 10) >= ?
            GROUP BY day
            """,
            (day_labels[0],),
        ).fetchall()
        trend_map = {r["day"]: {"count": r["cnt"], "avg_score": r["avg_score"] or 0} for r in trend_rows}
        daily_trend = [
            {
                "date": d,
                "label": datetime.strptime(d, "%Y-%m-%d").strftime("%b %d"),
                "count": trend_map.get(d, {}).get("count", 0),
                "avg_score": trend_map.get(d, {}).get("avg_score", 0),
            }
            for d in day_labels
        ]

        return {
            "kpis": {
                "total_leads": total_leads,
                "hot_leads": totals["hot_leads"] or 0,
                "warm_leads": totals["warm_leads"] or 0,
                "cold_leads": totals["cold_leads"] or 0,
                "avg_score": totals["avg_score"] or 0,
                "converted_leads": converted,
                "qualified_leads": totals["qualified_leads"] or 0,
                "conversion_rate": conversion_rate,
                "automation_runs": log_count,
            },
            "temperature_breakdown": {
                "HOT": totals["hot_leads"] or 0,
                "WARM": totals["warm_leads"] or 0,
                "COLD": totals["cold_leads"] or 0,
            },
            "pipeline_breakdown": stage_counts,
            "daily_trend": daily_trend,
        }


def get_admin_by_username(db_path: str, username: str) -> Optional[dict[str, Any]]:
    """Fetch admin user record for authentication."""
    with get_db(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM admin_users WHERE username = ?", (username,)
        ).fetchone()
        return dict(row) if row else None
