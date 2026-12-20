import os
import json
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.error import HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


DEFAULT_PAGES_URL = "https://anxietydev.github.io/PipTheCatAI/"
TUNNEL_URL = re.compile(r"\|\s*(https://[a-z0-9-]+\.trycloudflare\.com)\s*\|")


def https_origin(url: str) -> str:
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("The public viewer address must be an HTTPS URL without credentials, query, or fragment")
    return f"https://{parsed.netloc}"


def viewer_links(pages_url: str, public_url: str, token: str) -> tuple[str, str]:
    public_origin = https_origin(public_url)
    https_origin(pages_url)
    if urlparse(public_url).path not in ("", "/"):
        raise ValueError("The public backend address must point to the root of the server")
    pages = pages_url.rstrip("/") + "/#" + urlencode({"api": public_origin, "token": token})
    direct = public_origin + "/#" + urlencode({"token": token})
    return pages, direct


def find_cloudflared(root: Path) -> str | None:
    executable = shutil.which("cloudflared")
    if executable:
        return executable
    name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
    local = root / ".tools" / name
    return str(local) if local.is_file() else None


def verify_protected_backend(port: int, token: str):
    url = f"http://127.0.0.1:{port}/api/state"
    try:
        with urlopen(url, timeout=3):
            raise RuntimeError("The dashboard is not access-protected; the tunnel was not opened")
    except HTTPError as error:
        try:
            if error.code != 401:
                raise RuntimeError("The dashboard did not respond with the expected access protection") from error
        finally:
            error.close()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        request = Request(url, headers={"Authorization": f"Bearer {token}"})
        with urlopen(request, timeout=3) as response:
            if response.status != 200:
                raise RuntimeError("The protected dashboard could not be verified")
            state = json.load(response)
        if state.get("status") == "error":
            raise RuntimeError("The simulation could not start: " + str(state.get("error")))
        if state.get("type") == "snapshot" and state.get("status") == "running":
            return
        time.sleep(0.2)
    raise RuntimeError("The protected simulation did not become ready")


class ViewerSharing:
    """Publish a link only after the authenticated local backend is listening."""

    def __init__(self, port: int, pages_url: str, executable: str | None, public_url: str | None = None,
                 *, owner_token: str | None = None):
        self.port = port
        self.pages_url = pages_url
        self.executable = executable
        self.public_url = public_url
        self.token = secrets.token_urlsafe(32)
        self.owner_token = owner_token
        self.stop = Event()
        self.lock = Lock()
        self.process = None
        self.worker = None

    def start(self, server):
        self.worker = Thread(target=self.run, args=(server,), daemon=True, name="pip-viewer-tunnel")
        self.worker.start()

    def run(self, server):
        try:
            while not server.started:
                if self.stop.wait(0.1):
                    return
            if self.stop.is_set():
                return
            verify_protected_backend(self.port, self.token)
            if self.stop.is_set():
                return
            credentials = {"token": self.token}
            if self.owner_token:
                credentials["owner"] = self.owner_token
            local = f"http://127.0.0.1:{self.port}/#" + urlencode(credentials)
            print(f"Local owner dashboard: {local}", flush=True)
            if self.public_url:
                self.print_links(self.public_url)
                return

            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            with self.lock:
                if self.stop.is_set():
                    return
                self.process = subprocess.Popen(
                    [
                        self.executable, "tunnel", "--protocol", "http2",
                        "--url", f"http://127.0.0.1:{self.port}",
                    ],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace", creationflags=creationflags,
                )
            published = False
            connected = False
            public_url = None
            for line in self.process.stdout:
                match = TUNNEL_URL.search(line)
                if match:
                    public_url = match.group(1)
                if "registered tunnel connection" in line.lower():
                    connected = True
                if public_url and connected and not published:
                    self.print_links(public_url)
                    print("The temporary hostname may take a short time to become reachable.", flush=True)
                    published = True
            if not self.stop.is_set():
                if published:
                    print("The public tunnel stopped. Restart sharing to create a new viewer link.", flush=True)
                else:
                    print("Cloudflare did not create a public URL. Check the network connection and retry.", flush=True)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Sharing unavailable: {error}", flush=True)

    def print_links(self, public_url: str):
        pages, direct = viewer_links(self.pages_url, public_url, self.token)
        print(f"GitHub Pages viewer link: {pages}", flush=True)
        print(f"Direct viewer link: {direct}", flush=True)

    def close(self):
        self.stop.set()
        with self.lock:
            process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if self.worker is not None:
            self.worker.join(timeout=5)
