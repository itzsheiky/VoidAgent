from __future__ import annotations

import argparse

import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Start the local VoidAgent graphical interface")
    parser.add_argument("--host", default="127.0.0.1", help="bind address; default is local-only")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("Remote binding is disabled; VoidAgent UI must remain local-only")
    uvicorn.run("voidagent.api.app:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
