import json
import logging
import re
from typing import Any

import requests

from config import Config

logger = logging.getLogger("leadpilot.ai")

GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-flash-latest")

SYSTEM_CHAT_PROMPT = """You are LeadPilot AI Assistant, the intelligent virtual consultant for LeadPilot AI — an AI-powered business automation, training, and lead management platform.

Your responsibilities:
1. Answer visitor questions clearly, concisely, and professionally about:
   - Business automation & LeadPilot AI capabilities:
     * Instant AI Lead Qualification (0-100 score + HOT / WARM / COLD classification)
     * Automated personalized follow-up responses and optional SMTP email alerts triggered immediately on lead capture
     * 5-stage Lead Pipeline (New, Contacted, Qualified, Converted, Lost)
     * Real-time Analytics Dashboard, Automation Activity Logs, and CSV Export
     * Custom Gemini API chatbots, CRM/webhook sync, and B2B workflow automation
   - AI / LLM / Automation programs, workshops, and training queries (explaining how teams and learners apply Python, Flask, Gemini/LLMs, SQLite, and workflow automation in real projects).
2. Help visitors evaluate automation ROI and identify which workflow or program fits their goals.
3. Encourage interested prospects to submit the Lead Capture form on the page so our system can qualify their request and send a tailored implementation plan.

Guidelines:
- Keep replies concise (2-4 short paragraphs or bullet points max), helpful, and grounded in what LeadPilot AI offers.
- Never invent fake customer guarantees or false pricing promises; if asked about pricing, explain typical project tiers range from Starter automations ($1k-$5k) to Growth pipelines ($5k-$25k) and Enterprise AI deployments ($25k+), and invite them to submit the form for an exact scoping quote.
"""


def classify_temperature(score: int) -> str:
    """Map numeric 0-100 score to HOT, WARM, or COLD classification."""
    if score >= 75:
        return "HOT"
    if score >= 45:
        return "WARM"
    return "COLD"


def _sanitize_error(exc: Exception) -> str:
    """Return a concise error summary without exposing API keys or credentials."""
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        status = exc.response.status_code
        try:
            err_msg = (exc.response.json().get("error") or {}).get("message", "")
        except Exception:
            err_msg = ""
        return f"HTTP {status}: {err_msg[:180]}" if err_msg else f"HTTP {status}"
    text = str(exc)
    text = re.sub(r"key=[^&\s]+", "key=***", text)
    return text[:200]


def _call_gemini(
    payload: dict[str, Any],
    api_key: str,
    model: str,
    timeout: int = 18,
) -> dict[str, Any]:
    """Execute a REST request to Google Gemini generateContent endpoint."""
    url = GEMINI_API_URL.format(model=model)
    response = requests.post(
        url,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout,
    )
    response.raise_for_status()
    return response.json()


def _call_gemini_with_model_fallback(
    payload: dict[str, Any],
    api_key: str,
    preferred_model: str,
    timeout: int = 18,
) -> tuple[dict[str, Any], str]:
    """Call Gemini using preferred_model, falling back to supported models on 404."""
    candidates: list[str] = []
    for candidate in (preferred_model, *FALLBACK_GEMINI_MODELS):
        name = (candidate or "").strip()
        if name and name not in candidates:
            candidates.append(name)

    last_exc: Exception | None = None
    for idx, model_name in enumerate(candidates):
        try:
            return _call_gemini(payload, api_key, model_name, timeout=timeout), model_name
        except requests.HTTPError as exc:
            last_exc = exc
            status = exc.response.status_code if exc.response is not None else None
            if status in (400, 404) and idx < len(candidates) - 1:
                logger.warning(
                    "Gemini model '%s' returned HTTP %s (%s); trying next fallback model.",
                    model_name,
                    status,
                    _sanitize_error(exc),
                )
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No Gemini model candidates configured.")


def _extract_gemini_text(raw_json: dict[str, Any]) -> str:
    """Safely extract non-thought generated text from Gemini API response JSON."""
    candidates = raw_json.get("candidates") or []
    if not candidates:
        raise ValueError("No candidates returned by Gemini API.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text_chunks = [
        p.get("text", "")
        for p in parts
        if isinstance(p, dict) and p.get("text") and not p.get("thought")
    ]
    if not text_chunks:
        text_chunks = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")]
    combined = "\n".join(text_chunks).strip()
    if not combined:
        raise ValueError("Empty response text from Gemini API.")
    return combined


def chat_with_assistant(
    user_message: str,
    history: list[dict[str, str]] | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Generate an AI assistant response via Gemini API with smart fallback."""
    key = (api_key if api_key is not None else Config.GEMINI_API_KEY).strip()
    model_name = (model or Config.GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL

    if key:
        contents = []
        for item in (history or [])[-8:]:
            role = "model" if item.get("role") == "assistant" else "user"
            text = str(item.get("content", "")).strip()
            if text:
                contents.append({"role": role, "parts": [{"text": text[:1500]}]})
        contents.append({"role": "user", "parts": [{"text": user_message[:1500]}]})

        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_CHAT_PROMPT}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.6,
                "maxOutputTokens": 600,
            },
        }
        try:
            raw, active_model = _call_gemini_with_model_fallback(payload, key, model_name)
            reply = _extract_gemini_text(raw)
            logger.info("[CHATBOT] Handled by Gemini API (model=%s)", active_model)
            return {
                "reply": reply,
                "engine": f"Gemini API ({active_model})",
                "used_gemini": True,
            }
        except Exception as exc:
            reason = _sanitize_error(exc)
            logger.warning("[CHATBOT] Gemini API failed (%s); handled by Smart Fallback Engine", reason)
            fallback = _fallback_chat_reply(user_message)
            return {
                "reply": fallback,
                "engine": "Smart Fallback Engine",
                "used_gemini": False,
                "fallback_reason": reason,
            }

    logger.info("[CHATBOT] No GEMINI_API_KEY configured; handled by Smart Fallback Engine")
    return {
        "reply": _fallback_chat_reply(user_message),
        "engine": "Smart Fallback Engine (No API Key)",
        "used_gemini": False,
        "fallback_reason": "GEMINI_API_KEY is not configured.",
    }


def qualify_and_craft_reply(
    lead_data: dict[str, Any],
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Score a lead (0-100), classify HOT/WARM/COLD, and draft a personalized reply."""
    key = (api_key if api_key is not None else Config.GEMINI_API_KEY).strip()
    model_name = (model or Config.GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL

    if key:
        prompt = f"""Analyze this inbound B2B lead and return ONLY valid JSON with these exact keys:
- "score": integer from 0 to 100
- "temperature": one of "HOT", "WARM", "COLD" (HOT >= 75, WARM 45-74, COLD < 45)
- "reasoning": concise 1-2 sentence justification citing specific lead signals
- "next_action": concise recommended next step for the sales/automation team
- "auto_reply_subject": personalized email subject line
- "auto_reply_body": personalized 2-3 short paragraph email reply addressed to the lead by first name

Lead Details:
- Name: {lead_data.get('name', '')}
- Email: {lead_data.get('email', '')}
- Company: {lead_data.get('company', '')}
- Role: {lead_data.get('role', '')}
- Company Size: {lead_data.get('company_size', '')}
- Budget: {lead_data.get('budget', '')}
- Timeline: {lead_data.get('timeline', '')}
- Service Interest: {lead_data.get('service_interest', '')}
- Message: {lead_data.get('message', '')}
"""
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.25,
                "maxOutputTokens": 900,
                "responseMimeType": "application/json",
            },
        }
        try:
            raw, active_model = _call_gemini_with_model_fallback(payload, key, model_name)
            text = _extract_gemini_text(raw)
            parsed = _parse_json_object(text)

            score = max(0, min(100, int(parsed.get("score", 50))))
            temperature = classify_temperature(score)

            reasoning = str(parsed.get("reasoning", "")).strip()
            next_action = str(parsed.get("next_action", "")).strip()
            subject = str(parsed.get("auto_reply_subject", "")).strip()
            body = str(parsed.get("auto_reply_body", "")).strip()

            if not (reasoning and next_action and subject and body):
                raise ValueError("Incomplete JSON fields returned by Gemini.")

            logger.info(
                "[QUALIFICATION] Handled by Gemini API (model=%s, score=%s, temp=%s)",
                active_model,
                score,
                temperature,
            )
            return {
                "ai_score": score,
                "temperature": temperature,
                "ai_reasoning": reasoning,
                "ai_next_action": next_action,
                "auto_reply_subject": subject,
                "auto_reply_body": body,
                "qualification_engine": f"Gemini AI ({active_model})",
                "used_gemini": True,
            }
        except Exception as exc:
            reason = _sanitize_error(exc)
            logger.warning(
                "[QUALIFICATION] Gemini API failed (%s); handled by Smart Fallback Engine",
                reason,
            )
            result = _fallback_qualify_and_reply(lead_data)
            result["fallback_reason"] = reason
            return result

    logger.info("[QUALIFICATION] No GEMINI_API_KEY configured; handled by Smart Fallback Engine")
    return _fallback_qualify_and_reply(lead_data)


def _parse_json_object(text: str) -> dict[str, Any]:
    """Parse JSON even if wrapped in markdown code fences."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _fallback_chat_reply(user_message: str) -> str:
    """Intelligent rule-based chatbot fallback when Gemini API key is unavailable."""
    msg = user_message.lower()

    if any(k in msg for k in ("score", "qualif", "hot", "warm", "cold")):
        return (
            "LeadPilot AI evaluates every inbound prospect across budget, rollout urgency, "
            "company size, decision-maker seniority, and intent signals in their message.\n\n"
            "• **HOT (75–100):** High budget, immediate timeline (<30 days), strong fit — triggers priority fast-track outreach.\n"
            "• **WARM (45–74):** Solid fit with a 1–3 month horizon — receives tailored blueprints and discovery invites.\n"
            "• **COLD (0–44):** Early exploration — enrolled in lightweight educational nurture.\n\n"
            "Try submitting the Lead Capture form below to watch the live qualification engine score your request!"
        )

    if any(k in msg for k in ("price", "pricing", "cost", "budget", "plan")):
        return (
            "LeadPilot AI automation implementations are scoped around workflow complexity and lead volume:\n\n"
            "• **Starter Automation ($1,000 – $5,000):** AI chatbot + smart lead capture + automated email responses.\n"
            "• **Growth Pipeline ($5,000 – $25,000):** Full Gemini qualification, multi-stage CRM pipeline, analytics & webhook sync.\n"
            "• **Enterprise AI ($25,000+):** Custom multi-agent triage, ERP/CRM integrations, and dedicated SLAs.\n\n"
            "Share your goals in the form below and our AI will generate an instant tailored recommendation."
        )

    if any(k in msg for k in ("roi", "benefit", "how it works", "workflow", "automat")):
        return (
            "Teams using LeadPilot AI typically reduce lead response time from hours to under **5 seconds**:\n\n"
            "1. **Capture & Validate:** Prospects submit clean, structured inquiries via form or AI chat.\n"
            "2. **Gemini Qualification:** AI assigns a 0–100 score, HOT/WARM/COLD tag, and recommended next action.\n"
            "3. **Automated Response & Pipeline:** A personalized reply is drafted and logged immediately, while your team tracks deals from New → Converted.\n\n"
            "Want to test it? Fill out the Get Started form on this page!"
        )

    if any(k in msg for k in ("hello", "hi", "hey", "help")):
        return (
            "Hello! Welcome to **LeadPilot AI** 👋\n\n"
            "I can help you explore how we automate inbound lead qualification, Gemini-powered chat triage, "
            "personalized follow-ups, and CRM pipeline analytics.\n\n"
            "Ask me about **lead scoring**, **automation workflows**, or **pricing**, or scroll to the form to see an instant AI qualification in action."
        )

    return (
        "Great question! **LeadPilot AI** combines a Gemini-powered website assistant, instant 0–100 lead scoring "
        "(HOT / WARM / COLD), automated personalized follow-ups, and a full 5-stage admin pipeline.\n\n"
        "If you'd like a tailored automation plan for your team, submit your project details in the Lead Capture form "
        "below—you'll see your live AI qualification score and personalized response right away."
    )


def _fallback_qualify_and_reply(lead_data: dict[str, Any]) -> dict[str, Any]:
    """Deterministic multi-factor scoring and personalized reply generator."""
    score = 12
    signals: list[str] = []

    budget = lead_data.get("budget", "")
    budget_points = {
        "$25,000+": 28,
        "$10,000 - $25,000": 23,
        "$5,000 - $10,000": 15,
        "$1,000 - $5,000": 8,
        "< $1,000": 2,
    }
    b_pts = budget_points.get(budget, 6)
    score += b_pts
    if b_pts >= 20:
        signals.append(f"strong budget ({budget})")
    elif b_pts >= 14:
        signals.append(f"qualified mid-market budget ({budget})")

    timeline = lead_data.get("timeline", "")
    timeline_points = {
        "Immediate (< 30 days)": 24,
        "1-3 months": 16,
        "3-6 months": 8,
        "Just exploring": 2,
    }
    t_pts = timeline_points.get(timeline, 6)
    score += t_pts
    if t_pts >= 20:
        signals.append("immediate deployment urgency")
    elif t_pts >= 15:
        signals.append("near-term 1-3 month rollout")

    size = lead_data.get("company_size", "")
    size_points = {
        "500+ employees": 15,
        "201-500 employees": 14,
        "51-200 employees": 11,
        "11-50 employees": 7,
        "1-10 employees": 4,
    }
    score += size_points.get(size, 5)

    role = lead_data.get("role", "").lower()
    if any(k in role for k in ("ceo", "cto", "cfo", "cdo", "vp", "vice president", "founder", "head", "director", "partner", "owner")):
        score += 12
        signals.append("senior decision-maker role")
    elif any(k in role for k in ("manager", "lead", "architect")):
        score += 7
    else:
        score += 3

    message = lead_data.get("message", "").lower()
    high_intent_keywords = (
        "automate", "automation", "crm", "gemini", "api", "chatbot", "leads",
        "pipeline", "integrate", "integration", "urgent", "asap", "demo",
        "scale", "workflow", "roi", "sales", "enterprise",
    )
    hits = sum(1 for kw in high_intent_keywords if kw in message)
    msg_pts = min(16, hits * 3 + (4 if len(message) > 80 else 0))
    score += msg_pts
    if hits >= 3:
        signals.append("clear technical automation requirements")

    score = max(5, min(98, score))
    temperature = classify_temperature(score)

    first_name = (lead_data.get("name") or "there").strip().split()[0]
    company = lead_data.get("company") or "your organization"
    interest = lead_data.get("service_interest") or "AI Lead Automation"

    if not signals:
        signals.append("standard inbound inquiry profile")

    reasoning = (
        f"Scored {score}/100 ({temperature}) based on {', '.join(signals[:3])}."
    )

    if temperature == "HOT":
        next_action = f"Fast-track {lead_data.get('name')} for a priority architecture call within 2 hours."
        subject = f"Priority Fast-Track: {interest} for {company}"
        body = (
            f"Hi {first_name},\n\n"
            f"Thank you for contacting LeadPilot AI from {company}. Based on your goals around {interest}"
            f"{f' and your {timeline} timeline' if timeline else ''}, we've prioritized your inquiry for our senior automation team.\n\n"
            f"We're ready to map out a tailored Gemini-powered workflow and lead pipeline built for your team's scale"
            f"{f' ({budget})' if budget else ''}. Reply with your availability over the next 48 hours and we will lock in a live walkthrough.\n\n"
            f"Best regards,\nLeadPilot AI Solutions Team"
        )
    elif temperature == "WARM":
        next_action = f"Send {interest} blueprint and schedule a 20-minute discovery session."
        subject = f"Tailored Automation Blueprint for {company} — LeadPilot AI"
        body = (
            f"Hi {first_name},\n\n"
            f"Thanks for reaching out to LeadPilot AI on behalf of {company}! We'd love to help you streamline {interest}.\n\n"
            f"Given your {timeline or 'upcoming'} planning window, our team has prepared an implementation checklist covering AI lead scoring, "
            f"automated follow-ups, and pipeline analytics. Would you like to book a brief 20-minute discovery call next week?\n\n"
            f"Warm regards,\nLeadPilot AI Solutions Team"
        )
    else:
        next_action = f"Send self-serve automation starter guide and nurture {first_name} in 14 days."
        subject = f"Your AI Automation Starter Guide from LeadPilot AI"
        body = (
            f"Hi {first_name},\n\n"
            f"Thank you for exploring LeadPilot AI! We appreciate you sharing your thoughts around {interest}.\n\n"
            f"Since you're currently in the research phase, we've put together our quick-start guide on AI lead capture and automated qualification. "
            f"Whenever {company} is ready to launch a live pilot, just reply to this message and our team will be happy to assist.\n\n"
            f"Best,\nLeadPilot AI Team"
        )

    return {
        "ai_score": score,
        "temperature": temperature,
        "ai_reasoning": reasoning,
        "ai_next_action": next_action,
        "auto_reply_subject": subject,
        "auto_reply_body": body,
        "qualification_engine": "Smart Fallback Engine",
        "used_gemini": False,
    }
