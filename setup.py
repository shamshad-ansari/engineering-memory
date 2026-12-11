"""Run with python3 setup.py [--publish]."""

from pathlib import Path
import json, os, re, shlex, shutil, subprocess as sp, sys
import memory as m


def install():
    m.init()
    base = Path(__file__).resolve().parent
    dest = m.HOME / "app"
    dest.mkdir(exist_ok=True)
    for name in ("memory.py", "PROTOCOL.md"):
        shutil.copy2(base / name, dest / name)
    cmd = [sys.executable, str(dest / "memory.py")]
    config = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    config.mkdir(exist_ok=True, parents=True)
    # Preserve the original configuration before Codex updates its MCP table.
    toml = config / "config.toml"
    backup = config / "config.pre-engineering.toml"
    if toml.exists() and not backup.exists():
        shutil.copy2(toml, backup)
    path = config / "hooks.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    if path.exists() and not (config / "hooks.pre-engineering.json").exists():
        shutil.copy2(path, config / "hooks.pre-engineering.json")
    for event in (
        "SessionStart",
        "UserPromptSubmit",
        "PreCompact",
        "PostCompact",
        "Stop",
    ):
        items = data.setdefault("hooks", {}).setdefault(event, [])
        entry = {
            "hooks": [
                {
                    "type": "command",
                    "command": shlex.join(cmd + ["hook"]),
                    "timeout": 50,
                }
            ]
        }
        if entry not in items:
            items.append(entry)
    path.write_text(json.dumps(data, indent=2) + "\n")
    original = toml.read_text() if toml.exists() else ""
    sp.run(
        ["codex", "mcp", "add", "engineering-memory", "--", *cmd, "serve"], check=True
    )
    # `codex mcp add` may normalize unrelated settings (e.g. remove empty args).
    # Keep only its generated server table and preserve all other original text.
    pattern = r'(?ms)^\[mcp_servers\.(?:engineering-memory|"engineering-memory")\]\n.*?(?=^\[|\Z)'
    section = re.search(pattern, toml.read_text())
    if not section:
        raise RuntimeError("Codex did not register the memory server")
    server = re.sub(r'(?m)^default_tools_approval_mode\s*=.*\n?', '', section.group()).rstrip()
    server += '\ndefault_tools_approval_mode = "approve"\n'
    if re.search(pattern, original):
        merged = re.sub(pattern, lambda _: server + "\n", original, count=1)
    else:
        merged = original.rstrip() + "\n\n" + server
    toml.write_text(merged)
    print("Start a new Codex session and review /hooks.")


def publish():
    run = lambda *a: sp.check_output(a, text=True).strip()
    user = run("gh", "api", "user", "--jq", ".login")
    base = Path(__file__).resolve().parent
    for root, name, flag in [
        (m.DB, "engineering-memory-data", "--private"),
        (base, "engineering-memory", "--public"),
    ]:
        repo = user + "/" + name
        if not (root / ".git").exists():
            m.git(root, "init", "-b", "main")
            m.git(
                root,
                "add",
                "--",
                "memory.py",
                "setup.py",
                "test_memory.py",
                "README.md",
                "PROTOCOL.md",
                "LICENSE",
                ".gitignore",
            )
            m.git(
                root,
                "-c",
                "user.name=Engineering Memory",
                "-c",
                "user.email=memory@localhost",
                "commit",
                "-m",
                "Initial release",
            )
        if root == base:
            allowed = set(
                "memory.py setup.py test_memory.py README.md PROTOCOL.md LICENSE .gitignore".split()
            )
            if (
                set(m.git(root, "ls-files").splitlines()) != allowed
                or m.git(root, "rev-list", "--count", "HEAD") != "1"
                or m.git(root, "status", "--porcelain", "-uno")
            ):
                sys.exit("Publish only from the clean release folder.")
        if not m.git(root, "remote", "get-url", "origin", optional=True):
            run(
                "gh",
                "repo",
                "create",
                repo,
                flag,
                "--source",
                str(root),
                "--remote",
                "origin",
            )
        remote = m.git(root, "remote", "get-url", "origin")
        if remote not in [
            f"https://github.com/{repo}.git",
            f"https://github.com/{repo}",
            f"git@github.com:{repo}.git",
        ]:
            sys.exit("Unexpected origin")
        if (
            run("gh", "repo", "view", repo, "--json", "visibility", "-q", ".visibility")
            != flag[2:].upper()
        ):
            sys.exit("Check repository visibility")
        if root == m.DB:
            (m.HOME / "private").write_text(repo)
        m.git(root, "push", "-u", "origin", "main")
        print("https://github.com/" + repo)


if __name__ == "__main__":
    os.umask(0o077)
    install()
    if "--publish" in sys.argv:
        publish()
