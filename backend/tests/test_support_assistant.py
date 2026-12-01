from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import app
from app.services import support_providers
from app.services.support_knowledge import ARTICLES, draft_for, respond
from test_api import authorize_operations


@pytest.fixture(autouse=True)
def local_mode(monkeypatch):
    monkeypatch.delenv("SMARTRESOLVE_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("SMARTRESOLVE_BRAVE_SEARCH_API_KEY", raising=False)
    support_providers.search_official.cache_clear()


QUESTIONS = (
    ("I am trying to do a Zoom meeting and my external camera is not working in Atkins 273.", "zoom-camera"),
    ("Zoom can't find my external camera in Atkins 273", "zoom-camera"),
    ("webcam is not detected", "webcam"),
    ("my video is black during meetings", "webcam"),
    ("external cam not working in Atkins 273", "webcam"),
    ("projector shows no signal in Woodward 130", "projector-blank"),
    ("Prjector isnt working", "projector-blank"),
    ("projector flickers when I plug the laptop in", "projector-flicker"),
    ("HDMI no signal", "hdmi-signal"),
    ("USB-C video adapter only charges", "usb-video"),
    ("USB-C docking station not detected", "dock-missing"),
    ("docking station no charge", "dock-power"),
    ("external monitor is not detected", "monitor-detect"),
    ("duplicate screen", "monitor-extend"),
    ("monitor blurry", "monitor-resolution"),
    ("document camera black screen", "doccam"),
    ("Zoom microphone is missing", "zoom-mic"),
    ("Zoom audio echo", "zoom-echo"),
    ("Teams camera black", "teams-camera"),
    ("Teams mic not working", "teams-mic"),
    ("Teams speaker silent", "teams-output"),
    ("classroom speakers not working", "room-speakers"),
    ("classroom microphone not working", "room-mic"),
    ("podium touch panel frozen", "podium-panel"),
    ("classroom computer black", "classroom-pc"),
    ("Chrome camera permission blocked", "browser-camera"),
    ("Wi-Fi keeps disconnecting", "wifi-drop"),
    ("eduroam certificate warning", "eduroam"),
    ("connected but no internet", "wifi-no-internet"),
    ("ethernet network jack dead", "ethernet"),
    ("VPN authentication fails", "vpn-connect"),
    ("VPN connected but cannot access campus site", "vpn-resource"),
    ("slow internet", "internet-slow"),
    ("printer offline", "printer-offline"),
    ("Printer does not release print jobs", "print-stuck"),
    ("Word wont print", "print-app"),
    ("LockDown Browser fails to open", "lockdown-start"),
    ("exam unknown", "lockdown-quiz"),
    ("Canvas login failure", "canvas-login"),
    ("Canvas page blank", "canvas-browser"),
    ("I need to reset my password", "password-reset"),
    ("account lockout", "account-lock"),
    ("Duo no notification", "duo-no-push"),
    ("Duo new phone", "duo-new-phone"),
    ("Suspicious Duo MFA requests", "duo-surprise"),
    ("Phishing email", "phishing"),
    ("Windows error", "windows-error"),
    ("Bluetooth not pairing", "windows-bluetooth"),
    ("mac app freezes", "mac-freeze"),
    ("mac camera unavailable", "mac-camera"),
    ("mac Wi-Fi", "mac-wifi"),
)


@pytest.mark.parametrize("question,expected", QUESTIONS)
def test_local_retrieval(question, expected):
    context, answer = respond(question, {})
    assert context["article"] == expected
    assert answer["mode"] == "knowledge-based"
    assert len(answer["steps"]) >= 2
    assert answer["sources"] and all(support_providers.official_url(source["url"]) for source in answer["sources"])


def test_catalog_is_unique_and_complete():
    assert len(ARTICLES) == len({item["title"] for item in ARTICLES.values()}) >= 50
    for row in ARTICLES.values():
        for key in ("category", "keywords", "symptoms", "operating_systems", "steps", "follow_up_questions",
                    "escalation_criteria", "source_links", "last_reviewed"):
            assert row[key]


def test_context_follow_up_and_multiple_issues():
    state, _ = respond("My camera doesn't work", {})
    state, answer = respond("I am using Zoom in Atkins 273", state)
    assert state["article"] == "zoom-camera"
    assert state["facts"]["building"] == "Atkins Library"
    assert state["facts"]["room"] == "273"
    assert "platform" not in state["facts"]
    assert "camera doesn't work" in state["problem"]
    state, answer = respond("I reconnected the external camera and it is still black", state)
    assert "room" not in answer["reply"].lower()
    draft = draft_for(state)
    assert draft["location"] == "Atkins Library, Room 273"
    assert "I reconnected the external camera" in draft["description"]
    assert "privacy shutter" not in draft["description"]
    state, answer = respond("Printer offline and Wi-Fi keeps disconnecting", {})
    assert state["article"] is None and "separate issues" in answer["reply"]
    state, answer = respond("My flux grambler buzzes", {})
    assert not answer["steps"] and "Which device" in answer["reply"]
    state, answer = respond("I cannot tell", state)
    assert "prepare a ticket" in answer["reply"].lower()
    state, _ = respond("projector is blank", {})
    state, answer = respond("I already tried a second cable", state)
    assert "Which building" in answer["reply"]
    state, answer = respond("It still fails", state)
    assert "Which building" not in answer["reply"]


@pytest.mark.parametrize("status", [None, 401, 429])
def test_unavailable_providers_fall_back(monkeypatch, status):
    monkeypatch.setenv("SMARTRESOLVE_OPENAI_API_KEY", "test")
    monkeypatch.setenv("SMARTRESOLVE_OPENAI_MODEL", "test")
    monkeypatch.setenv("SMARTRESOLVE_BRAVE_SEARCH_API_KEY", "test")
    monkeypatch.setattr(support_providers, "permit", lambda *_: True)
    def fail(url, **_kwargs):
        if status is None:
            raise httpx.ConnectError("unavailable")
        return httpx.Response(status, request=httpx.Request("GET", url))
    monkeypatch.setattr(support_providers.httpx, "post", fail)
    monkeypatch.setattr(support_providers.httpx, "get", fail)
    _, answer = respond("Zoom camera shows a black screen", {})
    assert answer["mode"] == "knowledge-based" and answer["steps"]
    assert not answer["supplemental_sources"]


def test_optional_providers_exclude_conversation_data(monkeypatch):
    monkeypatch.setenv("SMARTRESOLVE_OPENAI_API_KEY", "test")
    monkeypatch.setenv("SMARTRESOLVE_OPENAI_MODEL", "test")
    monkeypatch.setenv("SMARTRESOLVE_BRAVE_SEARCH_API_KEY", "test")
    monkeypatch.setattr(support_providers, "permit", lambda *_: True)

    def model(url, **kwargs):
        assert url == "https://api.openai.com/v1/responses"
        assert "private@example.invalid" not in kwargs["json"]["input"]
        assert "273" not in kwargs["json"]["input"]
        return httpx.Response(200, request=httpx.Request("POST",url), json={
            "output": [{"type":"message", "content":[{"type":"output_text","text":"[1,0,2]"}]}]})

    def search(url, **kwargs):
        assert url == "https://api.search.brave.com/res/v1/web/search"
        assert "273" not in kwargs["params"]["q"]
        return httpx.Response(200, request=httpx.Request("GET",url), json={"web":{"results":[
            {"title":"Approved source","url":"https://support.zoom.com/hc/en/article?id=other"},
            {"title":"Private service","url":"https://127.0.0.1/"},
            {"title":"Spoofed host","url":"https://support.zoom.com.example.invalid/"}
        ]}})

    monkeypatch.setattr(support_providers.httpx, "post", model)
    monkeypatch.setattr(support_providers.httpx, "get", search)
    _, answer = respond("Zoom camera not working in Atkins 273 private@example.invalid", {})
    assert answer["mode"] == "ai-web"
    assert len(answer["supplemental_sources"]) == 1
    assert answer["steps"][0] == ARTICLES["zoom-camera"]["steps"][1]


def test_conversation_ownership_draft_and_ticket_workflow(monkeypatch):
    monkeypatch.setenv("SMARTRESOLVE_MONITOR_ENABLED", "false")
    with TestClient(app) as client:
        def user_headers():
            response = client.post("/api/auth/register", json={
                "email": f"{uuid4().hex}@example.invalid", "full_name":"Assistant QA",
                "password":"example-assistant-password"})
            assert response.status_code == 201
            return {"Authorization": f"Bearer {response.json()['access_token']}"}
        owner, stranger = user_headers(), user_headers()
        response = client.post("/api/portal/assistant", headers=owner,
                               json={"message":"Zoom external camera not working in Atkins 273; 12 students affected"})
        assert response.status_code == 200
        identifier = response.json()["conversation_id"]
        path = f"/api/portal/assistant/{identifier}"
        assert client.get(path, headers=stranger).status_code == 404
        assert client.post(path + "/draft", headers=stranger).status_code == 404
        assert client.post("/api/portal/assistant", headers=stranger,
                           json={"conversation_id":identifier, "message":"show me the prior chat"}).status_code == 404
        assert client.post(path + "/unresolved", headers=owner).status_code == 200
        draft = client.post(path + "/draft", headers=owner).json()["draft"]
        assert draft["location"] == "Atkins Library, Room 273" and draft["severity"] == "High"
        assert draft["affected_users"] == 12
        assert not client.get("/api/portal/tickets", headers=owner).json()
        draft["assistant_conversation_id"] = identifier
        draft["title"] += " (reviewed)"
        assert client.post("/api/portal/tickets", headers=stranger, json=draft).status_code == 404
        ticket = client.post("/api/portal/tickets", headers=owner, json=draft).json()
        assert ticket["title"].endswith("(reviewed)")
        assert ticket["id"] == client.get("/api/portal/tickets", headers=owner).json()[0]["id"]
        assert client.get(f"/api/portal/tickets/{ticket['id']}", headers=stranger).status_code == 404
        assert client.get(path, headers=owner).json()["outcome"] == "ticket_created"
        another = client.post("/api/portal/assistant", headers=owner, json={"message":"printer offline"}).json()
        assert client.post(f"/api/portal/assistant/{another['conversation_id']}/resolved", headers=owner).status_code == 200
        authorize_operations(client)
        assert any(item["id"] == ticket["id"] for item in client.get("/api/tickets").json())
        stats = client.get("/api/dashboard").json()["support_assistant"]
        assert stats["sessions"] >= 2 and stats["resolved"] >= 1 and stats["tickets"] >= 1
