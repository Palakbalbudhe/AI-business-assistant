import re
import smtplib
from email.message import EmailMessage
from typing import Any

from config import Config
from database import (
    create_lead,
    get_lead_by_id,
    log_automation_event,
    update_lead,
)
from services.ai_service import qualify_and_craft_reply

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_REGEX = re.compile(r"^[0-9+\-()\s.]{7,25}$")


def validate_lead_payload(payload: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Validate and sanitize inbound lead form data.

    Returns (cleaned_data, field_errors).
    """
    errors: dict[str, str] = {}

    name = str(payload.get("name", "")).strip()
    email = str(payload.get("email", "")).strip()
    company = str(payload.get("company", "")).strip()
    phone = str(payload.get("phone", "")).strip()
    role = str(payload.get("role", "")).strip()
    company_size = str(payload.get("company_size", "")).strip()
    budget = str(payload.get("budget", "")).strip()
    timeline = str(payload.get("timeline", "")).strip()
    service_interest = str(payload.get("service_interest", "")).strip()
    message = str(payload.get("message", "")).strip()
    source = str(payload.get("source", "Lead Form")).strip() or "Lead Form"

    if len(name) < 2 or len(name) > 100:
        errors["name"] = "Please enter your full name (2-100 characters)."

    if not email or len(email) > 150 or not EMAIL_REGEX.match(email):
        errors["email"] = "Please enter a valid work email address."

    if len(company) > 120:
        errors["company"] = "Company name must be under 120 characters."

    if phone and not PHONE_REGEX.match(phone):
        errors["phone"] = "Phone number must be 7-25 characters (digits, +, -, spaces)."

    if len(role) > 100:
        errors["role"] = "Job title/role must be under 100 characters."

    if len(message) < 10 or len(message) > 2000:
        errors["message"] = "Please describe your automation goals (10-2000 characters)."

    cleaned = {
        "name": name,
        "email": email.lower(),
        "company": company,
        "phone": phone,
        "role": role,
        "company_size": company_size[:60],
        "budget": budget[:60],
        "timeline": timeline[:60],
        "service_interest": service_interest[:120],
        "message": message,
        "source": source[:40],
    }
    return cleaned, errors


def process_new_lead(
    db_path: str,
    cleaned_data: dict[str, str],
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Run full LeadPilot AI intake workflow: qualify, store, auto-reply, and log."""
    ai_result = qualify_and_craft_reply(cleaned_data, api_key=api_key, model=model)

    lead_record = create_lead(
        db_path,
        {
            **cleaned_data,
            "ai_score": ai_result["ai_score"],
            "temperature": ai_result["temperature"],
            "ai_reasoning": ai_result["ai_reasoning"],
            "ai_next_action": ai_result["ai_next_action"],
            "qualification_engine": ai_result["qualification_engine"],
            "auto_reply_subject": ai_result["auto_reply_subject"],
            "auto_reply_body": ai_result["auto_reply_body"],
            "pipeline_stage": "New",
        },
    )

    lead_id = lead_record["id"]
    log_automation_event(
        db_path,
        event_type="LEAD_CAPTURED",
        status="SUCCESS",
        lead_id=lead_id,
        details=f"Captured new lead {lead_record['name']} ({lead_record['company'] or 'Individual'}) via {lead_record['source']}.",
        metadata={"email": lead_record["email"], "source": lead_record["source"]},
    )

    qual_status = "SUCCESS" if ai_result.get("used_gemini") else "INFO"
    log_automation_event(
        db_path,
        event_type="AI_QUALIFICATION",
        status=qual_status,
        lead_id=lead_id,
        details=(
            f"Qualified {lead_record['name']} with score {lead_record['ai_score']}/100 "
            f"({lead_record['temperature']}) using {lead_record['qualification_engine']}."
        ),
        metadata={
            "score": lead_record["ai_score"],
            "temperature": lead_record["temperature"],
            "engine": lead_record["qualification_engine"],
        },
    )

    email_mode, email_note = _dispatch_email_notification(lead_record)
    log_automation_event(
        db_path,
        event_type="AUTO_RESPONSE_SENT",
        status="SUCCESS" if email_mode != "smtp_error" else "WARNING",
        lead_id=lead_id,
        details=email_note,
        metadata={"subject": lead_record["auto_reply_subject"], "mode": email_mode},
    )

    return lead_record


def _dispatch_email_notification(lead: dict[str, Any]) -> tuple[str, str]:
    """Send personalized auto-reply via SMTP if configured, else log simulated dispatch."""
    smtp_host = Config.SMTP_HOST
    smtp_user = Config.SMTP_USERNAME
    smtp_pass = Config.SMTP_PASSWORD
    sender = Config.SMTP_FROM or smtp_user

    if not (smtp_host and smtp_user and smtp_pass and sender):
        return (
            "simulated",
            f"Generated & logged personalized {lead['temperature']} auto-reply for {lead['email']} (SMTP not configured).",
        )

    try:
        msg = EmailMessage()
        msg["Subject"] = lead["auto_reply_subject"]
        msg["From"] = sender
        msg["To"] = lead["email"]
        msg.set_content(lead["auto_reply_body"])

        with smtplib.SMTP(smtp_host, Config.SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

            if Config.ADMIN_NOTIFY_EMAIL:
                alert = EmailMessage()
                alert["Subject"] = f"[LeadPilot AI] {lead['temperature']} Lead ({lead['ai_score']}/100): {lead['name']}"
                alert["From"] = sender
                alert["To"] = Config.ADMIN_NOTIFY_EMAIL
                alert.set_content(
                    f"New lead captured:\nName: {lead['name']}\nEmail: {lead['email']}\n"
                    f"Company: {lead['company']}\nScore: {lead['ai_score']}/100 ({lead['temperature']})\n"
                    f"Next Action: {lead['ai_next_action']}\n"
                )
                server.send_message(alert)

        return (
            "smtp",
            f"Sent live SMTP personalized {lead['temperature']} email to {lead['email']}.",
        )
    except Exception as exc:
        return (
            "smtp_error",
            f"Auto-reply generated for {lead['email']}, but SMTP delivery failed: {exc}",
        )


def change_lead_pipeline_stage(
    db_path: str, lead_id: int, new_stage: str, actor: str = "admin"
) -> dict[str, Any] | None:
    """Validate and update lead pipeline stage with audit logging."""
    if new_stage not in Config.PIPELINE_STAGES:
        raise ValueError(f"Invalid pipeline stage: {new_stage}")

    existing = get_lead_by_id(db_path, lead_id)
    if not existing:
        return None

    old_stage = existing["pipeline_stage"]
    updated = update_lead(db_path, lead_id, {"pipeline_stage": new_stage})
    if updated and old_stage != new_stage:
        log_automation_event(
            db_path,
            event_type="PIPELINE_UPDATED",
            status="SUCCESS",
            lead_id=lead_id,
            details=f"Moved {existing['name']} from {old_stage} → {new_stage} (by {actor}).",
            metadata={"old_stage": old_stage, "new_stage": new_stage, "actor": actor},
        )
    return updated


def requalify_existing_lead(
    db_path: str,
    lead_id: int,
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, Any] | None:
    """Re-run AI qualification on an existing lead and log the update."""
    existing = get_lead_by_id(db_path, lead_id)
    if not existing:
        return None

    ai_result = qualify_and_craft_reply(existing, api_key=api_key, model=model)
    updated = update_lead(
        db_path,
        lead_id,
        {
            "ai_score": ai_result["ai_score"],
            "temperature": ai_result["temperature"],
            "ai_reasoning": ai_result["ai_reasoning"],
            "ai_next_action": ai_result["ai_next_action"],
            "qualification_engine": ai_result["qualification_engine"],
            "auto_reply_subject": ai_result["auto_reply_subject"],
            "auto_reply_body": ai_result["auto_reply_body"],
        },
    )
    log_automation_event(
        db_path,
        event_type="AI_QUALIFICATION",
        status="SUCCESS" if ai_result.get("used_gemini") else "INFO",
        lead_id=lead_id,
        details=(
            f"Re-qualified {existing['name']}: {ai_result['ai_score']}/100 "
            f"({ai_result['temperature']}) via {ai_result['qualification_engine']}."
        ),
        metadata={"score": ai_result["ai_score"], "temperature": ai_result["temperature"]},
    )
    return updated
