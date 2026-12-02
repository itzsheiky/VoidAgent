"""Real browser smoke check against Wikipedia using the installed system browser."""

from pathlib import Path

from voidagent.tools.browser import BrowserRuntime


def main():
    browser = BrowserRuntime(Path(__file__).resolve().parents[1] / "workspace")
    try:
        opened = browser.navigate("https://www.wikipedia.org")
        page = browser.read()
        screenshot = browser.screenshot("browser-check.png")
        print({"opened": opened, "read_chars": len(page["text"]),
               "has_wikipedia": "Wikipedia" in page["text"], "screenshot": screenshot})
        if not opened.get("title") or not page["text"] or not screenshot["bytes"]:
            raise SystemExit("Browser smoke check failed to observe page data")
        second = browser.open_tab("https://example.com")
        tabs = browser.tabs()["tabs"]
        browser.activate_tab(0)
        results = browser.search("quantum computing")
        print({"second_tab": second, "tab_count": len(tabs),
               "search_result_count": len(results["results"]),
               "search_result_sample": results["results"][:2]})
        if len(tabs) < 2 or not results["results"]:
            raise SystemExit("Browser tab or real web-search check failed")
    finally:
        browser.close()


if __name__ == "__main__":
    main()
