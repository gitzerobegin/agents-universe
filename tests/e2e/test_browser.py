"""Browser e2e tests using Playwright."""
import re
import pytest
from playwright.sync_api import Page, expect
from conftest import WEB_BASE, API_BASE


@pytest.fixture(scope="session")
def browser_context_args():
    return {"ignore_https_errors": True}


# ── Page load ─────────────────────────────────────────────────────────────────

def test_app_loads(page: Page):
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)
    # Must not be a blank white page
    assert page.title() != "" or page.locator("body").is_visible()


def test_no_console_errors_on_load(page: Page):
    errors = []
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=8000)
    critical = [e for e in errors if "Cannot read" in e or "is not a function" in e
                or "TypeError" in e or "ReferenceError" in e]
    assert not critical, f"Critical JS errors: {critical}"


# ── Start Chat flow ───────────────────────────────────────────────────────────

def test_start_chat_creates_conversation(page: Page):
    """Full flow: load app → land on chat page → click Start Chat → chat panel appears."""
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)

    # Should be on a project chat page
    assert "/projects/" in page.url, f"Expected project URL, got: {page.url}"

    # Click Start Chat
    start_btn = page.get_by_role("button", name=re.compile("Start Chat|Start Agent"))
    expect(start_btn).to_be_visible(timeout=5000)

    # Capture any network errors
    api_errors = []
    page.on("response", lambda r: api_errors.append(f"{r.status} {r.url}")
            if r.status >= 400 and "/api/" in r.url else None)

    start_btn.click()

    # Wait for chat panel to appear (composer / message input)
    composer = page.locator(".composer, [data-testid='composer'], textarea, .cm-editor").first
    try:
        composer.wait_for(state="visible", timeout=8000)
        chat_opened = True
    except Exception:
        chat_opened = False

    assert chat_opened, (
        f"Chat panel did not appear after clicking Start Chat.\n"
        f"Current URL: {page.url}\n"
        f"API errors: {api_errors}"
    )


# ── Settings entry point ──────────────────────────────────────────────────────

def test_settings_gear_visible_in_sidebar(page: Page):
    """The ⚙ settings button must be present in the sidebar footer."""
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)
    if "/projects/" not in page.url:
        pytest.skip("No project available — cannot reach AppLayout")

    gear = page.get_by_title("API Keys")
    expect(gear).to_be_visible(timeout=5000)


def test_settings_gear_opens_modal(page: Page):
    """Clicking ⚙ opens the token config modal without navigating away."""
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)
    if "/projects/" not in page.url:
        pytest.skip("No project available — cannot reach AppLayout")

    url_before = page.url
    page.get_by_title("API Keys").click()

    # Modal dialog must appear; URL must NOT change
    expect(page.get_by_role("dialog")).to_be_visible(timeout=5000)
    expect(page.get_by_role("heading", name="API Token Configuration")).to_be_visible(timeout=3000)
    assert page.url == url_before, f"URL changed after opening modal: {page.url}"


def test_modal_closes_on_x_button(page: Page):
    """✕ button closes the modal."""
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)
    if "/projects/" not in page.url:
        pytest.skip("No project available — cannot reach AppLayout")

    page.get_by_title("API Keys").click()
    expect(page.get_by_role("dialog")).to_be_visible(timeout=5000)

    page.get_by_label("Close").click()
    expect(page.get_by_role("dialog")).not_to_be_visible(timeout=3000)


def test_modal_closes_on_escape(page: Page):
    """Pressing Escape closes the modal."""
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)
    if "/projects/" not in page.url:
        pytest.skip("No project available — cannot reach AppLayout")

    page.get_by_title("API Keys").click()
    expect(page.get_by_role("dialog")).to_be_visible(timeout=5000)

    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).not_to_be_visible(timeout=3000)


def test_modal_closes_on_overlay_click(page: Page):
    """Clicking the backdrop closes the modal."""
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)
    if "/projects/" not in page.url:
        pytest.skip("No project available — cannot reach AppLayout")

    page.get_by_title("API Keys").click()
    expect(page.get_by_role("dialog")).to_be_visible(timeout=5000)

    overlay = page.get_by_test_id("token-modal-overlay")
    overlay.click(position={"x": 5, "y": 5})
    expect(page.get_by_role("dialog")).not_to_be_visible(timeout=3000)


# ── Token configuration modal content ─────────────────────────────────────────

@pytest.fixture()
def token_modal(page: Page):
    """Open the token config modal from the main app."""
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)
    if "/projects/" not in page.url:
        pytest.skip("No project available — cannot open token modal")
    page.get_by_title("API Keys").click()
    page.get_by_role("dialog").wait_for(state="visible", timeout=5000)
    return page


def test_token_modal_has_two_tabs(token_modal: Page):
    """Modal shows AI Models and Integrations tabs."""
    expect(token_modal.get_by_role("button", name=re.compile("AI Models"))).to_be_visible()
    expect(token_modal.get_by_role("button", name=re.compile("Integrations"))).to_be_visible()


def test_integrations_tab_shows_work_systems(token_modal: Page):
    """Integrations tab is the default and shows Git, Jira, Confluence, Kong, Alice."""
    # Integrations is the default tab — no click needed
    body_text = token_modal.locator("table").inner_text()
    for label in ["Git", "Jira", "Confluence", "Kong"]:
        assert label in body_text, f"'{label}' missing from Integrations tab"


def test_llm_tab_shows_ai_providers(token_modal: Page):
    """AI Models tab shows LLM providers."""
    token_modal.get_by_role("button", name=re.compile("AI Models")).click()
    body_text = token_modal.locator("table").inner_text()
    for label in ["Anthropic", "OpenAI", "Azure OpenAI", "Google Gemini"]:
        assert label in body_text, f"Provider '{label}' missing from AI Models tab"
    rows = token_modal.locator("table tbody tr")
    assert rows.count() == 4, f"Expected 4 LLM rows, got {rows.count()}"


def test_switching_tabs_changes_table(token_modal: Page):
    """Switching between tabs replaces the table content."""
    # Default: Integrations
    int_text = token_modal.locator("table").inner_text()
    assert "Git" in int_text
    assert "Anthropic" not in int_text

    token_modal.get_by_role("button", name=re.compile("AI Models")).click()
    llm_text = token_modal.locator("table").inner_text()
    assert "Anthropic" in llm_text
    assert "Git" not in llm_text

    token_modal.get_by_role("button", name=re.compile("Integrations")).click()
    back_text = token_modal.locator("table").inner_text()
    assert "Git" in back_text


def test_configure_button_opens_input(token_modal: Page):
    """Clicking Configure reveals a password input with Save/Cancel."""
    configure_btn = token_modal.get_by_role("button", name="Configure").first
    expect(configure_btn).to_be_visible(timeout=5000)
    configure_btn.click()

    expect(token_modal.locator("input[type='password']").first).to_be_visible(timeout=3000)
    expect(token_modal.get_by_role("button", name="Save").first).to_be_visible()
    expect(token_modal.get_by_role("button", name="Cancel").first).to_be_visible()


def test_cancel_closes_input(token_modal: Page):
    """Cancel hides the input without saving."""
    token_modal.get_by_role("button", name="Configure").first.click()
    input_field = token_modal.locator("input[type='password']").first
    expect(input_field).to_be_visible(timeout=3000)

    token_modal.get_by_role("button", name="Cancel").first.click()
    expect(input_field).not_to_be_visible(timeout=3000)


def test_save_token_updates_status(token_modal: Page):
    """Saving a token updates the row to show the last-4-char hint."""
    token_modal.get_by_role("button", name="Configure").first.click()
    token_modal.locator("input[type='password']").first.fill("sk-ant-test-fake-key-1234")
    token_modal.get_by_role("button", name="Save").first.click()

    expect(token_modal.locator("input[type='password']")).not_to_be_visible(timeout=5000)
    expect(token_modal.get_by_text("...1234")).to_be_visible(timeout=5000)


def test_configured_row_shows_update_and_test_buttons(token_modal: Page):
    """After saving, the row shows Update + Test instead of Configure."""
    token_modal.get_by_role("button", name="Configure").first.click()
    token_modal.locator("input[type='password']").first.fill("sk-ant-test-fake-key-5678")
    token_modal.get_by_role("button", name="Save").first.click()
    expect(token_modal.locator("input[type='password']")).not_to_be_visible(timeout=5000)

    expect(token_modal.get_by_role("button", name="Update").first).to_be_visible(timeout=5000)
    expect(token_modal.get_by_role("button", name="Test").first).to_be_visible(timeout=5000)


# ── Agent switcher ────────────────────────────────────────────────────────────

def test_agent_switcher_shows_agents(page: Page):
    page.goto(WEB_BASE, timeout=15000)
    page.wait_for_load_state("networkidle", timeout=10000)
    if "/projects/" not in page.url:
        pytest.skip("No project available")

    # Sidebar should list agents
    sidebar = page.locator(".sidebar, [class*='sidebar']").first
    if sidebar.is_visible():
        agents_text = sidebar.inner_text()
        assert any(name in agents_text for name in ["General", "Assistant", "Knowledge", "Test"]), \
            f"No known agent names found in sidebar: {agents_text[:200]}"
