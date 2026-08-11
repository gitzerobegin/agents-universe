"""Playwright browser tool — headless Chromium automation."""
from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from .base import Tool, ToolContext
from ._http import validate_outbound_url
from ._ssrf import SSRFError

_log = logging.getLogger(__name__)


class BrowserPlaywrightTool(Tool):
    name = "browser_playwright"
    prompt_hint = (
        "Use when you must interact with a live page — JS-heavy sites, clicks, form "
        "fills, screenshots. For plain text retrieval prefer web_fetch; it is cheaper."
    )
    description = (
        "Control a headless Chromium browser. Supports navigation, clicks, form fills, "
        "screenshots, and JavaScript evaluation."
    )
    parameters = {
        "type": "object",
        "properties": {
            "operation": {
                "type": "string",
                "enum": ["goto", "click", "fill", "screenshot", "wait_for_selector", "evaluate", "get_text"],
                "description": "Browser operation to perform",
            },
            "url": {"type": "string", "description": "URL for goto operation"},
            "selector": {"type": "string", "description": "CSS selector for element operations"},
            "value": {"type": "string", "description": "Value for fill operation"},
            "script": {"type": "string", "description": "JavaScript expression for evaluate"},
            "full_page": {"type": "boolean", "default": True, "description": "Full page screenshot"},
            "timeout": {"type": "integer", "default": 30000, "description": "Timeout in ms"},
        },
        "required": ["operation"],
    }

    async def execute(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        operation = params["operation"]

        # Initialize browser lazily, sharing the session lifecycle with other tools.
        try:
            browser = await context.ensure_browser()
        except Exception as e:
            msg = repr(e) if not str(e) else str(e)
            return {"error": f"Failed to start browser ({type(e).__name__}): {msg}. Run: playwright install chromium"}

        # Get or create a page; recreate if previous page was closed or crashed
        page = getattr(context, "_browser_page", None)
        if page is not None:
            try:
                await page.title()
            except Exception:
                try:
                    await page.close()
                except Exception:
                    pass
                page = None
                context._browser_page = None

        if page is None:
            ignore_https = not getattr(context, "browser_ssl_verify", True)
            page = await browser.new_page(ignore_https_errors=ignore_https)
            context._browser_page = page

        try:
            if operation == "goto":
                url = params.get("url", "")
                # SSRF validation: block navigation to internal/cloud-metadata URLs
                try:
                    validate_outbound_url(url)
                except SSRFError as e:
                    return {"error": f"URL blocked by SSRF protection: {e}"}
                failed_requests: list[str] = []

                def _on_request_failed(req):
                    failed_requests.append(f"{req.method} {req.url} — {req.failure}")

                page.on("requestfailed", _on_request_failed)
                try:
                    _log.info("browser goto: %s (timeout=%s, ignore_https=%s)",
                              url, params.get("timeout", 30000),
                              not getattr(context, "browser_ssl_verify", True))
                    response = await page.goto(url, timeout=params.get("timeout", 30000))
                    await page.wait_for_load_state("domcontentloaded")
                finally:
                    page.remove_listener("requestfailed", _on_request_failed)

                result: dict[str, Any] = {
                    "title": await page.title(),
                    "url": page.url,
                    "status": response.status if response else None,
                }
                if failed_requests:
                    _log.warning("browser goto failed requests: %s", failed_requests)
                    result["failed_requests"] = failed_requests
                return result

            elif operation == "click":
                selector = params.get("selector", "")
                await page.click(selector, timeout=params.get("timeout", 30000))
                return {"success": True, "selector": selector}

            elif operation == "fill":
                selector = params.get("selector", "")
                value = params.get("value", "")
                await page.fill(selector, value, timeout=params.get("timeout", 30000))
                return {"success": True, "selector": selector}

            elif operation == "screenshot":
                media_path = Path(context.conversation_media_dir)
                media_path.mkdir(parents=True, exist_ok=True)
                filename = f"screenshot_{uuid.uuid4().hex[:8]}.png"
                screenshot_path = str(media_path / filename)
                full_page = params.get("full_page", True)
                await page.screenshot(path=screenshot_path, full_page=full_page)
                rel_path = f"/api/media/{context.project_id}/{context.conversation_id}/{filename}"
                return {
                    "screenshot_path": screenshot_path,
                    "url": rel_path,
                    "title": await page.title(),
                    "page_url": page.url,
                    "images": [{"id": filename, "url": rel_path, "alt": f"Screenshot of {page.url}", "path": screenshot_path}],
                }

            elif operation == "wait_for_selector":
                selector = params.get("selector", "")
                await page.wait_for_selector(selector, timeout=params.get("timeout", 30000))
                return {"found": True, "selector": selector}

            elif operation == "evaluate":
                script = params.get("script", "")
                result = await page.evaluate(script)
                return {"result": result}

            elif operation == "get_text":
                selector = params.get("selector", "body")
                text = await page.inner_text(selector)
                return {"text": text[:5000]}

        except Exception as e:
            # If page crashed, clear reference so next call creates a fresh one
            if "Target closed" in str(e) or "crashed" in str(e).lower():
                context._browser_page = None
            return {"error": str(e)}

        return {"error": f"Unknown operation: {operation}"}
