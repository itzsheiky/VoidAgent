"""Real Windows desktop smoke test: discover apps/windows and open Calculator."""

import json
import sys
import time
from pathlib import Path

from voidagent.tools.desktop import DesktopRuntime


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    desktop = DesktopRuntime(Path(__file__).resolve().parents[1] / "workspace")
    apps = desktop.list_applications()
    before = desktop.list_windows()
    launched = desktop.open_application("calculator")
    time.sleep(1.0)
    after = desktop.list_windows()
    print(json.dumps({"applications": apps, "windows_before": len(before.get("windows", [])),
                      "launch": launched, "windows_after": len(after.get("windows", [])),
                      "calculator_detected": any("calculator" in row["title"].casefold()
                                                  for row in after.get("windows", []))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
