from pathlib import Path
from urllib.parse import quote_plus
import sys

from voidagent.tools.browser import BrowserRuntime


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    browser = BrowserRuntime(Path(__file__).resolve().parents[1] / "workspace")
    try:
        for engine_url in ("https://html.duckduckgo.com/html/?q=quantum+computing+NIST",
                           "https://search.brave.com/search?q=quantum+computing+NIST"):
            result = browser.navigate(engine_url)
            page = browser.read()
            print({"title": result["title"], "url": result["url"], "text": page["text"][:1800]})
    finally:
        browser.close()


if __name__ == "__main__":
    main()
