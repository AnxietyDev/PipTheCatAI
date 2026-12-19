import argparse
from pathlib import Path

import uvicorn

from server.core import config
from server.dashboard.app import create_app


def main():
    parser = argparse.ArgumentParser(description="Run Pip and her live developer dashboard.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--save", type=Path, help="Use an alternate simulation save for an isolated run")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    if args.save is not None:
        config.SAVE_FILE = args.save.resolve()
        config.SAVE_FILE.parent.mkdir(parents=True, exist_ok=True)

    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
