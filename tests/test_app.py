import csv
import io
import json

import pytest

from app import create_app


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_leadpilot.db"
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(db_file),
            "GEMINI_API_KEY": "",
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD": "TestPassword123!",
            "SEED_DEMO": False,
        }
    )
    with app.test_client() as test_client:
        yield test_client


def login_admin(client):
    return client.post(
        "/admin/login",
        data={"username": "admin", "password": "TestPassword123!"},
        follow_redirects=False,
    )


def test_public_routes_render(client):
    home = client.get("/")
    assert home.status_code == 200
    assert b"LeadPilot" in home.data

    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"


def test_lead_validation_rejects_bad_input(client):
    res = client.post(
        "/api/leads",
        json={"name": "A", "email": "not-an-email", "message": "short"},
    )
    assert res.status_code == 400
    data = res.get_json()
    assert "name" in data["field_errors"]
    assert "email" in data["field_errors"]
    assert "message" in data["field_errors"]


def test_lead_submission_qualifies_stores_and_auto_replies(client):
    res = client.post(
        "/api/leads",
        json={
            "name": "Jordan Blake",
            "email": "jordan@scaleops.io",
            "company": "ScaleOps Inc",
            "phone": "+1 415 555 0199",
            "role": "VP of Growth",
            "company_size": "201-500 employees",
            "budget": "$25,000+",
            "timeline": "Immediate (< 30 days)",
            "service_interest": "End-to-End AI Lead Pipeline",
            "message": "We need urgent Gemini API chatbot integration and automated CRM lead scoring for 2000 monthly leads.",
        },
    )
    assert res.status_code == 201
    lead = res.get_json()["lead"]
    assert 0 <= lead["ai_score"] <= 100
    assert lead["temperature"] == "HOT"
    assert lead["pipeline_stage"] == "New"
    assert "ScaleOps" in lead["auto_reply_body"] or "Jordan" in lead["auto_reply_body"]


def test_gemini_api_integration_mocked(tmp_path, monkeypatch):
    db_file = tmp_path / "gemini_test.db"
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(db_file),
            "GEMINI_API_KEY": "fake-gemini-key",
            "GEMINI_MODEL": "gemini-2.5-flash",
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD": "TestPassword123!",
            "SEED_DEMO": False,
        }
    )

    def fake_call_gemini(payload, api_key, model, timeout=18):
        assert api_key == "fake-gemini-key"
        if "responseMimeType" in payload.get("generationConfig", {}):
            text = json.dumps(
                {
                    "score": 89,
                    "temperature": "HOT",
                    "reasoning": "Strong enterprise intent and immediate timeline.",
                    "next_action": "Book architecture call today.",
                    "auto_reply_subject": "Priority Follow-up for NovaCorp",
                    "auto_reply_body": "Hi Maya, thanks for reaching out from NovaCorp!",
                }
            )
        else:
            text = "LeadPilot AI integrates directly with Gemini to score leads 0-100."
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    monkeypatch.setattr("services.ai_service._call_gemini", fake_call_gemini)

    with app.test_client() as test_client:
        chat_res = test_client.post("/api/chat", json={"message": "How do you score leads?"})
        assert chat_res.status_code == 200
        chat_json = chat_res.get_json()
        assert chat_json["used_gemini"] is True
        assert "0-100" in chat_json["reply"]

        lead_res = test_client.post(
            "/api/leads",
            json={
                "name": "Maya Lin",
                "email": "maya@novacorp.com",
                "company": "NovaCorp",
                "message": "Looking to deploy AI lead automation across our inbound team.",
            },
        )
        assert lead_res.status_code == 201
        lead = lead_res.get_json()["lead"]
        assert lead["ai_score"] == 89
        assert lead["temperature"] == "HOT"
        assert "Gemini AI" in lead["qualification_engine"]


def test_chatbot_validation_and_reply(client):
    bad = client.post("/api/chat", json={"message": "   "})
    assert bad.status_code == 400

    ok = client.post("/api/chat", json={"message": "What is your pricing?"})
    assert ok.status_code == 200
    assert len(ok.get_json()["reply"]) > 20


def test_admin_auth_pipeline_search_logs_and_csv_export(client):
    # Unauthenticated checks
    assert client.get("/admin").status_code == 302
    assert client.get("/api/admin/leads").status_code == 401
    assert client.get("/admin/export.csv").status_code == 302

    # Wrong password rejected
    bad_login = client.post(
        "/admin/login", data={"username": "admin", "password": "wrong"}
    )
    assert bad_login.status_code == 200
    assert b"Invalid username or password" in bad_login.data

    # Valid login
    good_login = login_admin(client)
    assert good_login.status_code == 302

    # Create two leads (one with potential CSV formula payload)
    client.post(
        "/api/leads",
        json={
            "name": "Alice Formula",
            "email": "alice@example.com",
            "company": "=CMD()",
            "budget": "$10,000 - $25,000",
            "timeline": "Immediate (< 30 days)",
            "role": "CTO",
            "message": "We need CRM automation and AI chatbot workflows right away.",
        },
    )
    client.post(
        "/api/leads",
        json={
            "name": "Bob Explorer",
            "email": "bob@smallshop.org",
            "company": "SmallShop",
            "budget": "< $1,000",
            "timeline": "Just exploring",
            "message": "Just browsing automation ideas for future planning.",
        },
    )

    # Search filter
    search_res = client.get("/api/admin/leads?q=Alice")
    assert search_res.status_code == 200
    leads = search_res.get_json()["leads"]
    assert len(leads) == 1
    alice_id = leads[0]["id"]

    # Update pipeline stage & notes
    patch_res = client.patch(
        f"/api/admin/leads/{alice_id}",
        json={"pipeline_stage": "Qualified", "notes": "Discovery scheduled"},
    )
    assert patch_res.status_code == 200
    assert patch_res.get_json()["lead"]["pipeline_stage"] == "Qualified"

    # Invalid stage rejected
    bad_patch = client.patch(
        f"/api/admin/leads/{alice_id}",
        json={"pipeline_stage": "InvalidStage"},
    )
    assert bad_patch.status_code == 400

    # Analytics reflects counts
    analytics = client.get("/api/admin/analytics").get_json()
    assert analytics["kpis"]["total_leads"] == 2
    assert analytics["pipeline_breakdown"]["Qualified"] == 1

    # Automation logs contain pipeline update
    logs = client.get("/api/admin/logs?event_type=PIPELINE_UPDATED").get_json()["logs"]
    assert len(logs) == 1
    assert "Qualified" in logs[0]["details"]

    # CSV export protects against formula injection
    csv_res = client.get("/admin/export.csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.content_type
    rows = list(csv.reader(io.StringIO(csv_res.data.decode("utf-8"))))
    assert rows[0][0] == "ID"
    companies = [r[3] for r in rows[1:]]
    assert "'=CMD()" in companies

    # Delete lead
    del_res = client.delete(f"/api/admin/leads/{alice_id}")
    assert del_res.status_code == 200
    assert client.get(f"/api/admin/leads/{alice_id}").status_code == 404


def test_smtp_dispatch_when_configured(client, monkeypatch):
    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=10):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr("config.Config.SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr("config.Config.SMTP_USERNAME", "bot@example.com")
    monkeypatch.setattr("config.Config.SMTP_PASSWORD", "secret")
    monkeypatch.setattr("config.Config.SMTP_FROM", "bot@example.com")
    monkeypatch.setattr("config.Config.ADMIN_NOTIFY_EMAIL", "owner@example.com")
    monkeypatch.setattr("services.automation_service.smtplib.SMTP", FakeSMTP)

    res = client.post(
        "/api/leads",
        json={
            "name": "Priya Verma",
            "email": "priya@techstart.in",
            "company": "TechStart",
            "message": "Interested in deploying an AI chatbot and automated lead pipeline.",
        },
    )
    assert res.status_code == 201
    assert len(sent_messages) == 2
    assert sent_messages[0]["To"] == "priya@techstart.in"
    assert sent_messages[1]["To"] == "owner@example.com"


def test_gemini_model_fallback_and_logging(tmp_path, monkeypatch, caplog):
    import logging
    import requests as req_lib

    db_file = tmp_path / "fallback_test.db"
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(db_file),
            "GEMINI_API_KEY": "secret-test-key-should-not-leak",
            "GEMINI_MODEL": "gemini-2.5-flash",
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD": "TestPassword123!",
            "SEED_DEMO": False,
        }
    )

    attempted_models = []

    def fake_call_gemini(payload, api_key, model, timeout=18):
        attempted_models.append(model)
        if model == "gemini-2.5-flash":
            resp = req_lib.Response()
            resp.status_code = 404
            resp._content = b'{"error": {"message": "Model no longer available"}}'
            raise req_lib.HTTPError("404 Client Error", response=resp)
        return {
            "candidates": [
                {"content": {"parts": [{"text": "Recovered via gemini-3.5-flash-lite!"}]}}
            ]
        }

    monkeypatch.setattr("services.ai_service._call_gemini", fake_call_gemini)

    with caplog.at_level(logging.INFO, logger="leadpilot.ai"):
        with app.test_client() as test_client:
            res = test_client.post("/api/chat", json={"message": "Hello Gemini"})
            assert res.status_code == 200
            body = res.get_json()
            assert body["used_gemini"] is True
            assert body["engine"] == "Gemini API (gemini-3.5-flash-lite)"
            assert attempted_models == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]

            # Also verify fallback logging when all models fail
            def always_fail(*args, **kwargs):
                raise RuntimeError("Simulated outage with key=secret-test-key-should-not-leak")

            monkeypatch.setattr("services.ai_service._call_gemini", always_fail)
            res2 = test_client.post("/api/chat", json={"message": "Still working?"})
            assert res2.status_code == 200
            body2 = res2.get_json()
            assert body2["used_gemini"] is False
            assert "Smart Fallback Engine" in body2["engine"]

            # Login and check automation_logs
            test_client.post(
                "/admin/login",
                data={"username": "admin", "password": "TestPassword123!"},
            )
            logs = test_client.get("/api/admin/logs?event_type=CHATBOT_INTERACTION").get_json()["logs"]
            assert len(logs) == 2
            assert any("Gemini API (gemini-3.5-flash-lite)" in l["details"] for l in logs)
            assert any("Smart Fallback Engine" in l["details"] for l in logs)
            assert all("secret-test-key-should-not-leak" not in l["details"] for l in logs)

    assert "Handled by Gemini API (model=gemini-3.5-flash-lite)" in caplog.text
    assert "handled by Smart Fallback Engine" in caplog.text
    assert "secret-test-key-should-not-leak" not in caplog.text
