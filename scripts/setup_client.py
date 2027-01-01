"""Register a checkout's stdio command without putting credentials on CLI arguments."""

import argparse
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SERVER = "jiphyeonjeon"


def login(base: str) -> str:
    if not sys.stdin.isatty():
        raise SystemExit("Use --offline or run interactively to log in to 집현전.")
    username = input("집현전 username: ")
    password = getpass.getpass("집현전 password: ")
    try:
        response = httpx.post(
            base + "/api/auth/login",
            json={"username": username, "password": password},
            timeout=30,
        )
        response.raise_for_status()
        token = response.json()["access_token"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise SystemExit("집현전 login failed. Check your credentials and backend.") from None
    if not isinstance(token, str) or not token.strip():
        raise SystemExit("집현전 did not return an access token.")
    return token


def profile_path(client: str, scope: str) -> Path:
    # Separate account registrations for distinct Codex homes and Claude project scopes.
    name = "codex" if client == "codex" else f"claude-{scope}"
    if client == "codex":
        location = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    else:
        location = Path.cwd() if scope != "user" else None
    if location:
        key = hashlib.sha256(os.fsencode(location.resolve())).hexdigest()[:16]
        name += f"-{key}"
    directory = Path.home() / ".config" / "jiphyeonjeon-mcp"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory / f"{name}.json"


def save_profile(path: Path, base: str, timeout: float, token: str) -> None:
    # NamedTemporaryFile creates a private (0600) file. Keep endpoint and token together.
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump({"base_url": base, "timeout": timeout, "token": token}, f)
    os.replace(f.name, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, prog="bash scripts/setup.sh")
    parser.add_argument("--client", choices=("claude", "codex", "both"), default="claude")
    parser.add_argument("--offline", action="store_true", help="Read-only access without login")
    args = parser.parse_args()
    clients = ("claude", "codex") if args.client == "both" else (args.client,)
    executables = {}
    for client in clients:
        executable = shutil.which(client)
        if not executable:
            parser.error(f"Install the {client} CLI first.")
        executables[client] = executable
    scope = os.getenv("JIPHYEONJEON_SCOPE", "user")
    if "claude" in clients and scope not in {"user", "local", "project"}:
        parser.error("JIPHYEONJEON_SCOPE must be user, local or project")
    base = os.getenv("JIPHYEONJEON_BASE_URL", "https://jiphyeonjeon.kr").rstrip("/")
    try:
        timeout = float(os.getenv("JIPHYEONJEON_TIMEOUT", "90"))
        url = httpx.URL(base)
    except (ValueError, httpx.InvalidURL):
        parser.error("Invalid backend URL or timeout.")
    if (
        not 1 <= timeout <= 600
        or url.scheme not in {"http", "https"}
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        parser.error("Use an HTTP(S) backend without credentials and a timeout of 1–600 seconds.")

    supplied = os.environ.pop("JIPHYEONJEON_TOKEN", "").strip()
    token = None if args.offline else supplied or login(base)
    for client in clients:
        command = [sys.executable, "-I", "-m", "jiphyeonjeon_mcp"]
        profile = None
        if token is None:
            command.append("--offline")
        else:
            profile = profile_path(client, scope)
            command.extend(["--profile", str(profile)])
        add = [executables[client], "mcp", "add", SERVER]
        if client == "claude":
            subprocess.run(  # noqa: S603
                [executables[client], "mcp", "remove", SERVER, "--scope", scope],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            add.extend(["--scope", scope])
        # Codex replaces an existing entry directly, without removing it first.
        subprocess.run([*add, "--", *command], check=True)  # noqa: S603
        if token and profile:
            save_profile(profile, base, timeout, token)
        print(f"Registered {SERVER} in {client} ({'offline' if args.offline else 'account'}).")
    subprocess.run(["bash", str(ROOT / "scripts/install-skills.sh"), args.client], check=True)  # noqa: S603, S607
    print("Restart the selected client and check /mcp. Try: 집현전에서 GFM-RAG 해설 찾아줘")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None
