"""Exercise the real installer without changing the user's config or making requests."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def installer(tmp_path):
    home = tmp_path / "user space"
    bin_dir = home / "bin"
    bin_dir.mkdir(parents=True)
    calls = home / "calls"
    for name in ("claude", "codex"):
        cli = bin_dir / name
        cli.write_text(
            "#!/bin/bash\n"
            'test -z "${JIPHYEONJEON_TOKEN:-}" || exit 8\n'
            'printf "%s\\n" "${0##*/} $*" >> "$HOME/calls"\n'
        )
        cli.chmod(0o755)

    def run(*args, token=None, check=True, codex_home=None):
        env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(home)}
        if codex_home:
            env["CODEX_HOME"] = str(codex_home)
        if token:
            env["JIPHYEONJEON_TOKEN"] = token
        return subprocess.run(
            [sys.executable, "-I", str(ROOT / "scripts/setup_client.py"), *args],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            check=check,
        )

    return home, calls, run


def test_codex_offline_without_claude_or_credentials(installer):
    home, calls, run = installer
    (home / "bin/claude").unlink()
    for _ in range(2):
        run("--client", "codex", "--offline", token="ignore-me")
    entries = calls.read_text().splitlines()
    assert len(entries) == 2 and entries[0] == entries[1]
    assert entries[0].startswith("codex mcp add jiphyeonjeon -- ")
    assert "-I -m jiphyeonjeon_mcp --offline" in entries[0]
    assert "ignore-me" not in entries[0]
    assert not (home / ".config").exists()
    assert not (home / ".claude").exists()
    files = list((home / ".agents/skills").glob("jh-*/SKILL.md"))
    assert len(files) == len(list((ROOT / "skills").glob("jh-*.md")))
    for skill in files:
        assert "name: " + skill.parent.name in skill.read_text()
        assert "/jh:" not in skill.read_text()


def test_default_client_preserves_claude_without_codex(installer):
    home, calls, run = installer
    (home / "bin/codex").unlink()
    run(token="test-account")
    assert "claude mcp add jiphyeonjeon --scope user -- " in calls.read_text()
    assert "codex" not in calls.read_text()
    assert (home / ".claude/skills/jh-setup/SKILL.md").read_bytes() == (
        ROOT / "skills/jh-setup.md"
    ).read_bytes()
    assert not (home / ".agents").exists()


def test_both_clients_use_private_profiles_and_never_print_secrets(installer):
    home, calls, run = installer
    for token in ("first-secret", "second-secret"):
        result = run("--client", "both", token=token)
        assert token not in result.stdout + result.stderr + calls.read_text()
    assert "--profile" in calls.read_text()
    for name in ("claude-user", "codex-*"):
        (path,) = (home / ".config/jiphyeonjeon-mcp").glob(name + ".json")
        assert path.stat().st_mode & 0o777 == 0o600
        data = json.loads(path.read_text())
        assert data["token"] == "second-secret"
        assert data["base_url"] == "https://jiphyeonjeon.kr"
    for name in (".agents", ".claude"):
        assert (home / name / "skills/jh-research-decision/SKILL.md").exists()


def test_codex_accounts_and_failed_reregistration_stay_isolated(installer):
    home, _, run = installer
    run("--client", "codex", token="for-cli")
    other = home / "other-client"
    run("--client", "codex", token="for-app", codex_home=other)
    (home / "bin/codex").write_text("#!/bin/bash\nexit 5\n")
    result = run("--client", "codex", token="failed", check=False, codex_home=other)
    assert result.returncode == 5
    profiles = (home / ".config/jiphyeonjeon-mcp").glob("codex-*.json")
    assert sorted(json.loads(p.read_text())["token"] for p in profiles) == ["for-app", "for-cli"]


def test_invalid_or_missing_cli_does_not_remove_any_client(installer):
    home, calls, run = installer
    assert run("--client", "bogus", check=False).returncode == 2
    (home / "bin/codex").unlink()
    assert run("--client", "both", check=False, token="test").returncode == 2
    assert not calls.exists() and not (home / ".config").exists()


def test_update_preview_targets_the_selected_client(tmp_path):
    repo = tmp_path / "clone"
    repo.mkdir()
    (repo / "scripts").mkdir()
    (repo / "scripts/update.sh").write_bytes((ROOT / "scripts/update.sh").read_bytes())
    (repo / "pyproject.toml").write_bytes((ROOT / "pyproject.toml").read_bytes())
    (repo / ".venv/bin").mkdir(parents=True)
    (repo / ".venv/bin/python").symlink_to(sys.executable)
    # No network interaction in dry-run mode.
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "fixture"],
    ):
        subprocess.run(["git", *args], cwd=repo, check=True)
    result = subprocess.run(
        ["bash", "scripts/update.sh", "--client", "codex", "--dry-run"],
        cwd=repo,
        env={**os.environ, "HOME": str(tmp_path)},
        text=True,
        capture_output=True,
        check=True,
    )
    assert "install skills for codex" in result.stdout
    assert not (tmp_path / ".claude").exists()
