import csv
import io
import logging
import os
from datetime import datetime, timezone
from functools import wraps
from typing import Any

from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from config import Config
from database import (
    delete_lead,
    get_admin_by_username,
    get_analytics_summary,
    get_lead_by_id,
    init_db,
    list_automation_logs,
    list_leads,
    log_automation_event,
    update_lead,
)
from services.ai_service import chat_with_assistant
from services.automation_service import (
    change_lead_pipeline_stage,
    process_new_lead,
    requalify_existing_lead,
    validate_lead_payload,
)


def _sanitize_csv_cell(value: Any) -> str:
    """Prevent CSV formula injection in spreadsheet applications."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the LeadPilot AI Flask application."""
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )

    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    seed_demo = app.config.get("SEED_DEMO", True)
    init_db(
        app.config["DATABASE_PATH"],
        admin_username=app.config["ADMIN_USERNAME"],
        admin_password=app.config["ADMIN_PASSWORD"],
        seed_demo=seed_demo,
    )

    def login_required(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not session.get("admin_user"):
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("admin_login", next=request.path))
            return view_func(*args, **kwargs)

        return wrapped

    # ------------------------------------------------------------------
    # Public Routes
    # ------------------------------------------------------------------
    @app.route("/")
    def index():
        return render_template(
            "index.html",
            gemini_configured=bool(app.config.get("GEMINI_API_KEY")),
            pipeline_stages=Config.PIPELINE_STAGES,
        )

    @app.route("/health")
    def health():
        return jsonify(
            {
                "status": "ok",
                "service": "LeadPilot AI",
                "gemini_configured": bool(app.config.get("GEMINI_API_KEY")),
            }
        )

    @app.route("/api/leads", methods=["POST"])
    def submit_lead():
        payload = request.get_json(silent=True) or {}
        cleaned, errors = validate_lead_payload(payload)
        if errors:
            return jsonify({"error": "Validation failed.", "field_errors": errors}), 400

        lead = process_new_lead(
            app.config["DATABASE_PATH"],
            cleaned,
            api_key=app.config.get("GEMINI_API_KEY"),
            model=app.config.get("GEMINI_MODEL"),
        )

        return (
            jsonify(
                {
                    "message": "Lead captured, qualified by AI, and personalized response generated.",
                    "lead": {
                        "id": lead["id"],
                        "name": lead["name"],
                        "email": lead["email"],
                        "company": lead["company"],
                        "ai_score": lead["ai_score"],
                        "temperature": lead["temperature"],
                        "ai_reasoning": lead["ai_reasoning"],
                        "ai_next_action": lead["ai_next_action"],
                        "qualification_engine": lead["qualification_engine"],
                        "auto_reply_subject": lead["auto_reply_subject"],
                        "auto_reply_body": lead["auto_reply_body"],
                        "pipeline_stage": lead["pipeline_stage"],
                    },
                }
            ),
            201,
        )

    @app.route("/api/chat", methods=["POST"])
    def chat():
        payload = request.get_json(silent=True) or {}
        message = str(payload.get("message", "")).strip()
        history = payload.get("history", [])

        if not message:
            return jsonify({"error": "Please enter a message."}), 400
        if len(message) > 1500:
            return jsonify({"error": "Message is too long (max 1500 characters)."}), 400
        if not isinstance(history, list):
            history = []

        result = chat_with_assistant(
            message,
            history=history,
            api_key=app.config.get("GEMINI_API_KEY"),
            model=app.config.get("GEMINI_MODEL"),
        )

        preview = message[:80] + ("..." if len(message) > 80 else "")
        engine = result.get("engine", "Unknown Engine")
        reason = result.get("fallback_reason")
        details = f"[{engine}] AI Chatbot answered visitor prompt: \"{preview}\""
        if not result.get("used_gemini") and reason:
            details = f"{details} (Fallback reason: {reason})"

        log_automation_event(
            app.config["DATABASE_PATH"],
            event_type="CHATBOT_INTERACTION",
            status="SUCCESS" if result.get("used_gemini") else "INFO",
            details=details,
            metadata={
                "engine": engine,
                "used_gemini": bool(result.get("used_gemini")),
                **({"fallback_reason": reason} if reason else {}),
            },
        )

        return jsonify(
            {
                "reply": result["reply"],
                "engine": result["engine"],
                "used_gemini": result["used_gemini"],
            }
        )

    # ------------------------------------------------------------------
    # Admin Authentication Routes
    # ------------------------------------------------------------------
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if session.get("admin_user"):
            return redirect(url_for("admin_dashboard"))

        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = get_admin_by_username(app.config["DATABASE_PATH"], username)

            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["admin_user"] = user["username"]
                session["admin_role"] = user["role"]
                log_automation_event(
                    app.config["DATABASE_PATH"],
                    event_type="ADMIN_LOGIN",
                    status="SUCCESS",
                    details=f"Admin user '{username}' signed in to dashboard.",
                )
                next_url = request.args.get("next", "")
                if next_url.startswith("/admin"):
                    return redirect(next_url)
                return redirect(url_for("admin_dashboard"))

            log_automation_event(
                app.config["DATABASE_PATH"],
                event_type="ADMIN_LOGIN",
                status="WARNING",
                details=f"Failed login attempt for username '{username or 'empty'}'.",
            )
            flash("Invalid username or password.", "error")

        return render_template("login.html")

    @app.route("/admin/logout", methods=["POST", "GET"])
    def admin_logout():
        session.clear()
        return redirect(url_for("admin_login"))

    # ------------------------------------------------------------------
    # Protected Admin Dashboard & API Routes
    # ------------------------------------------------------------------
    @app.route("/admin")
    @login_required
    def admin_dashboard():
        return render_template(
            "admin.html",
            admin_user=session.get("admin_user"),
            pipeline_stages=Config.PIPELINE_STAGES,
            temperatures=Config.TEMPERATURES,
            gemini_configured=bool(app.config.get("GEMINI_API_KEY")),
        )

    @app.route("/api/admin/analytics")
    @login_required
    def admin_analytics():
        summary = get_analytics_summary(app.config["DATABASE_PATH"])
        summary["gemini_configured"] = bool(app.config.get("GEMINI_API_KEY"))
        return jsonify(summary)

    @app.route("/api/admin/leads")
    @login_required
    def admin_list_leads():
        search = request.args.get("q", "")
        temperature = request.args.get("temperature", "")
        stage = request.args.get("stage", "")
        sort = request.args.get("sort", "newest")
        leads = list_leads(
            app.config["DATABASE_PATH"],
            search=search,
            temperature=temperature,
            stage=stage,
            sort=sort,
        )
        return jsonify({"leads": leads, "count": len(leads)})

    @app.route("/api/admin/leads/<int:lead_id>")
    @login_required
    def admin_get_lead(lead_id: int):
        lead = get_lead_by_id(app.config["DATABASE_PATH"], lead_id)
        if not lead:
            return jsonify({"error": "Lead not found."}), 404
        return jsonify({"lead": lead})

    @app.route("/api/admin/leads/<int:lead_id>", methods=["PATCH"])
    @login_required
    def admin_update_lead(lead_id: int):
        payload = request.get_json(silent=True) or {}
        lead = get_lead_by_id(app.config["DATABASE_PATH"], lead_id)
        if not lead:
            return jsonify({"error": "Lead not found."}), 404

        if "pipeline_stage" in payload:
            new_stage = str(payload["pipeline_stage"]).strip()
            if new_stage not in Config.PIPELINE_STAGES:
                return jsonify({"error": "Invalid pipeline stage."}), 400
            lead = change_lead_pipeline_stage(
                app.config["DATABASE_PATH"],
                lead_id,
                new_stage,
                actor=session.get("admin_user", "admin"),
            )

        if "notes" in payload:
            notes = str(payload["notes"]).strip()[:2000]
            lead = update_lead(app.config["DATABASE_PATH"], lead_id, {"notes": notes})

        return jsonify({"lead": lead, "message": "Lead updated successfully."})

    @app.route("/api/admin/leads/<int:lead_id>/requalify", methods=["POST"])
    @login_required
    def admin_requalify_lead(lead_id: int):
        lead = requalify_existing_lead(
            app.config["DATABASE_PATH"],
            lead_id,
            api_key=app.config.get("GEMINI_API_KEY"),
            model=app.config.get("GEMINI_MODEL"),
        )
        if not lead:
            return jsonify({"error": "Lead not found."}), 404
        return jsonify({"lead": lead, "message": "AI qualification refreshed."})

    @app.route("/api/admin/leads/<int:lead_id>", methods=["DELETE"])
    @login_required
    def admin_delete_lead(lead_id: int):
        lead = get_lead_by_id(app.config["DATABASE_PATH"], lead_id)
        if not lead:
            return jsonify({"error": "Lead not found."}), 404

        deleted = delete_lead(app.config["DATABASE_PATH"], lead_id)
        if deleted:
            log_automation_event(
                app.config["DATABASE_PATH"],
                event_type="LEAD_DELETED",
                status="INFO",
                details=f"Deleted lead '{lead['name']}' ({lead['email']}) by {session.get('admin_user')}.",
            )
        return jsonify({"message": "Lead deleted."})

    @app.route("/api/admin/logs")
    @login_required
    def admin_logs():
        event_type = request.args.get("event_type", "").strip()
        limit = request.args.get("limit", 120)
        try:
            limit_int = int(limit)
        except ValueError:
            limit_int = 120
        logs = list_automation_logs(
            app.config["DATABASE_PATH"], event_type=event_type, limit=limit_int
        )
        return jsonify({"logs": logs, "count": len(logs)})

    @app.route("/admin/export.csv")
    @login_required
    def admin_export_csv():
        search = request.args.get("q", "")
        temperature = request.args.get("temperature", "")
        stage = request.args.get("stage", "")

        leads = list_leads(
            app.config["DATABASE_PATH"],
            search=search,
            temperature=temperature,
            stage=stage,
        )

        output = io.StringIO()
        writer = csv.writer(output)
        headers = [
            "ID",
            "Name",
            "Email",
            "Company",
            "Phone",
            "Role",
            "Company Size",
            "Budget",
            "Timeline",
            "Service Interest",
            "AI Score",
            "Temperature",
            "Pipeline Stage",
            "Source",
            "AI Reasoning",
            "Recommended Next Action",
            "Auto Reply Subject",
            "Message",
            "Notes",
            "Created At (UTC)",
        ]
        writer.writerow(headers)

        for item in leads:
            writer.writerow(
                [
                    _sanitize_csv_cell(item["id"]),
                    _sanitize_csv_cell(item["name"]),
                    _sanitize_csv_cell(item["email"]),
                    _sanitize_csv_cell(item["company"]),
                    _sanitize_csv_cell(item["phone"]),
                    _sanitize_csv_cell(item["role"]),
                    _sanitize_csv_cell(item["company_size"]),
                    _sanitize_csv_cell(item["budget"]),
                    _sanitize_csv_cell(item["timeline"]),
                    _sanitize_csv_cell(item["service_interest"]),
                    _sanitize_csv_cell(item["ai_score"]),
                    _sanitize_csv_cell(item["temperature"]),
                    _sanitize_csv_cell(item["pipeline_stage"]),
                    _sanitize_csv_cell(item["source"]),
                    _sanitize_csv_cell(item["ai_reasoning"]),
                    _sanitize_csv_cell(item["ai_next_action"]),
                    _sanitize_csv_cell(item["auto_reply_subject"]),
                    _sanitize_csv_cell(item["message"]),
                    _sanitize_csv_cell(item["notes"]),
                    _sanitize_csv_cell(item["created_at"]),
                ]
            )

        log_automation_event(
            app.config["DATABASE_PATH"],
            event_type="CSV_EXPORTED",
            status="SUCCESS",
            details=f"Exported {len(leads)} lead(s) to CSV by {session.get('admin_user')}.",
            metadata={"count": len(leads)},
        )

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        return Response(
            output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f"attachment; filename=leadpilot_leads_{stamp}.csv"
            },
        )

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_ENV", "development") != "production"
    app.run(host="0.0.0.0", port=port, debug=debug)
