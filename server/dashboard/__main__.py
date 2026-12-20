import argparse
import secrets
from pathlib import Path
from urllib.parse import urlparse

import uvicorn

from server.core import config
from server.dashboard.app import create_app
from server.dashboard.sharing import DEFAULT_PAGES_URL, ViewerSharing, find_cloudflared, https_origin


def main():
    parser = argparse.ArgumentParser(description="Run Pip and her live developer dashboard.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--save", type=Path, help="Use an alternate simulation save for an isolated run")
    parser.add_argument("--share", action="store_true", help="Create a protected, shareable viewer link")
    parser.add_argument("--pages-url", default=DEFAULT_PAGES_URL, help="GitHub Pages viewer URL")
    parser.add_argument("--public-url", help="Use an existing HTTPS backend URL instead of a temporary tunnel")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    if args.save is not None:
        config.SAVE_FILE = args.save.resolve()
        config.SAVE_FILE.parent.mkdir(parents=True, exist_ok=True)

    if args.public_url and not args.share:
        parser.error("--public-url requires --share")
    owner_token = secrets.token_urlsafe(32)
    if not args.share:
        print(f"Local owner dashboard: http://127.0.0.1:{args.port}/#owner={owner_token}", flush=True)
        uvicorn.run(create_app(owner_token=owner_token), host="127.0.0.1", port=args.port, access_log=False)
        return

    try:
        pages_origin = https_origin(args.pages_url)
        if args.public_url:
            https_origin(args.public_url)
            if urlparse(args.public_url).path not in ("", "/"):
                raise ValueError("The public backend address must point to the root of the server")
    except ValueError as error:
        parser.error(str(error))
    executable = find_cloudflared(config.ROOT_DIR) if args.public_url is None else None
    if args.public_url is None and executable is None:
        parser.error("Install cloudflared or place cloudflared.exe in .tools before using --share.")

    sharing = ViewerSharing(args.port, args.pages_url, executable, args.public_url, owner_token=owner_token)
    app = create_app(share_token=sharing.token, share_origin=pages_origin, owner_token=owner_token)
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=args.port, access_log=False, ws_max_size=4096
    ))
    sharing.start(server)
    try:
        server.run()
    finally:
        sharing.close()


if __name__ == "__main__":
    main()
