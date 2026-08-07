"""API integration tests — no browser required."""
import json
import http.client
import pytest
from conftest import API_BASE


def _api(method: str, path: str, body=None) -> tuple[int, dict | str]:
    host, port = "127.0.0.1", 8000
    conn = http.client.HTTPConnection(host, port, timeout=10)
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    conn.request(method, path, body=json.dumps(body) if body else None, headers=headers)
    res = conn.getresponse()
    raw = res.read().decode()
    conn.close()
    try:
        return res.status, json.loads(raw)
    except json.JSONDecodeError:
        return res.status, raw


# ── Health ────────────────────────────────────────────────────────────────────

def test_health():
    status, data = _api("GET", "/health")
    assert status == 200
    assert data.get("status") == "ok"


def test_ready():
    status, data = _api("GET", "/ready")
    assert status == 200


# ── Full flow: project → conversation ─────────────────────────────────────────

class TestConversationFlow:
    """End-to-end API flow from project creation to conversation start."""

    project_id: str = ""
    conversation_id: str = ""

    def test_01_get_or_create_project(self):
        status, data = _api("GET", "/api/projects")
        assert status == 200
        if data:
            TestConversationFlow.project_id = data[0]["project_id"]
            return
        status, data = _api("POST", "/api/projects", {"display_name": "Test Project"})
        assert status in (200, 201), f"Create project failed {status}: {data}"
        TestConversationFlow.project_id = data["project_id"]

    def test_02_agents_seeded(self):
        """Agents must be in DB (synced from .agent.md files at startup)."""
        status, data = _api("GET", "/api/agents")
        assert status == 200, f"GET /api/agents -> {status}: {data}"
        assert len(data) > 0, "No agents found — startup sync may have failed"
        slugs = [a["slug"] for a in data]
        assert "general-assistant" in slugs, f"general-assistant missing. Got: {slugs}"

    def test_03_create_conversation(self):
        proj_id = TestConversationFlow.project_id
        assert proj_id, "project_id not set"
        status, data = _api("POST", f"/api/projects/{proj_id}/conversations",
                            {"agent_id": "general-assistant"})
        assert status == 200, f"Create conversation failed {status}: {data}"
        assert "conversation_id" in data, f"No conversation_id in response: {data}"
        TestConversationFlow.conversation_id = data["conversation_id"]

    def test_04_list_conversations(self):
        proj_id = TestConversationFlow.project_id
        status, data = _api("GET", f"/api/projects/{proj_id}/conversations")
        assert status == 200
        assert isinstance(data, list)
        ids = [c["conversation_id"] for c in data]
        assert TestConversationFlow.conversation_id in ids, \
            f"Created conversation {TestConversationFlow.conversation_id} not in list"


# ── Token vault ───────────────────────────────────────────────────────────────

class TestTokenVault:
    """CRUD for user API keys via /api/tokens."""

    SERVICE_KEY = "anthropic:e2e-test"
    FAKE_VALUE = "sk-ant-e2e-test-fake-0000"

    def test_01_list_tokens_initially_empty_or_list(self):
        status, data = _api("GET", "/api/tokens")
        assert status == 200, f"GET /api/tokens -> {status}: {data}"
        assert isinstance(data, list)

    def test_02_put_token(self):
        status, data = _api("PUT", f"/api/tokens/{self.SERVICE_KEY}",
                            {"value": self.FAKE_VALUE, "display_name": "E2E test key"})
        assert status in (200, 201), f"PUT /api/tokens -> {status}: {data}"

    def test_03_list_shows_hint_not_plaintext(self):
        status, data = _api("GET", "/api/tokens")
        assert status == 200
        entry = next((t for t in data if t["service_key"] == self.SERVICE_KEY), None)
        assert entry is not None, f"{self.SERVICE_KEY} not found after PUT"
        assert entry.get("key_hint") == "0000", f"Expected hint '0000', got: {entry.get('key_hint')}"
        # Full value must NOT appear anywhere in the response
        assert self.FAKE_VALUE not in str(data), "Plaintext token leaked in list response"

    def test_04_update_token(self):
        status, data = _api("PUT", f"/api/tokens/{self.SERVICE_KEY}",
                            {"value": "sk-ant-e2e-updated-9999"})
        assert status in (200, 201), f"Update failed {status}: {data}"
        status, data = _api("GET", "/api/tokens")
        entry = next((t for t in data if t["service_key"] == self.SERVICE_KEY), None)
        assert entry["key_hint"] == "9999", f"Hint not updated: {entry}"

    def test_05_delete_token(self):
        status, data = _api("DELETE", f"/api/tokens/{self.SERVICE_KEY}")
        assert status in (200, 204), f"DELETE failed {status}: {data}"
        status, data = _api("GET", "/api/tokens")
        assert status == 200
        keys = [t["service_key"] for t in data]
        assert self.SERVICE_KEY not in keys, f"{self.SERVICE_KEY} still present after DELETE"
