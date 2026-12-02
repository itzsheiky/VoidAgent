"""Run a real Qwen tool task through the rendered local web interface in Edge."""

import json
from uuid import uuid4

from playwright.sync_api import sync_playwright

from voidagent.config import Settings


def main():
    settings = Settings.load()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        test_session = f"ui-smoke-{uuid4().hex[:10]}"
        def isolate_test_conversation(route):
            payload = route.request.post_data_json
            payload["session"] = test_session
            route.continue_(post_data=json.dumps(payload))
        page.route("**/api/chat", isolate_test_conversation)
        page.goto("http://127.0.0.1:8765/", wait_until="domcontentloaded")
        page.wait_for_function(
            "model => document.querySelector('#model')?.textContent === model",
            arg=settings.model, timeout=20_000,
        )
        page.locator("#prompt").fill("Use calculator_evaluate to compute 19 * 21 and report the verified answer.")
        page.locator("#send").click()
        page.wait_for_function(
            "() => document.querySelector('#send')?.getAttribute('aria-label') === 'Send message' && "
            "!document.querySelector('#send')?.classList.contains('stop') && "
            "document.querySelector('#messages')?.textContent.includes('399')",
            timeout=90_000,
        )
        tool_text = page.locator("#tools").inner_text()
        if "calculator evaluate" not in tool_text.lower() or "verified success" not in tool_text.lower():
            raise SystemExit(f"Rendered UI did not show verified tool evidence: {tool_text}")
        if "399" not in page.locator("#messages").inner_text():
            raise SystemExit("Rendered UI did not show the actual computed result")
        print({"model": settings.model, "rendered_page": page.title(),
               "session": test_session, "real_tool": "calculator_evaluate", "verified_result": 399,
               "tool_status_visible": True, "completion_visible": True})
        browser.close()


if __name__ == "__main__":
    main()
