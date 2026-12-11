"""Portable engineering records. Python 3.10+, Git, macOS/Linux."""

import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import urllib.parse as url
from contextlib import contextmanager

HOME = Path(os.environ.get("EM_HOME", Path.home() / ".engineering-memory")).resolve()
DB = HOME / "data"
KINDS = "context architecture decision experiment pitfall session state".split()
FIELDS = "title summary rationale evidence revisit tags supersedes".split()
SECRET = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY|(?:gh[pousr]_|github_pat_|sk-|AKIA|xox[baprs]-)[\w-]{10,}|(?:token|secret|password|api[_-]?key)\s*[:=]|bearer\s+\S+|://[^/\s]*@|[A-Za-z0-9+/=_-]{55,}"
)


def git(root, *args, optional=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    p = sp.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        env=dict(env, GIT_TERMINAL_PROMPT="0"),
        timeout=12,
    )
    if p.returncode and not optional:
        raise RuntimeError("Git failed: " + args[0])
    return p.stdout.strip() if not p.returncode else ""


def project(cwd):
    if not Path(cwd).is_absolute():
        return None
    root = git(cwd, "rev-parse", "--show-toplevel", optional=True)
    if not root or Path(root).is_relative_to(HOME):
        return None
    remote = git(root, "config", "--get", "remote.origin.url", optional=True)
    if remote:
        u = url.urlsplit(
            re.sub(r"^(?:[^/@]+@)?([\w.-]+):([^/])", r"ssh://\1/\2", remote)
        )
        key = (u.hostname or "") + u.path.rstrip("/").removesuffix(".git")
        if u.hostname == "github.com":
            key = key.lower()
    else:
        key = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    name = re.sub(
        "[^a-zA-Z0-9_-]", "-", Path(key).name if remote else Path(key).parent.name
    )[:48]
    return (name + "-" + hashlib.sha256(key.encode()).hexdigest()[:16], root)


@contextmanager
def locked():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (HOME / "lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def init():
    with locked():
        DB.mkdir(mode=0o700, exist_ok=True)
        if not (DB / ".git").exists():
            git(DB, "init", "-b", "main")
            git(DB, "config", "user.email", "memory@localhost")
            git(DB, "config", "user.name", "Engineering Memory")
            (DB / "README.md").write_text(
                "# Private engineering history\n\nBrowse projects by date in projects/.\n"
            )
            git(DB, "add", "README.md")
            git(DB, "commit", "-m", "Initialize private history")


def records(folder):
    result = []
    for f in sorted(folder.glob("????-??/*.md"), reverse=True):
        row = json.loads(f.read_text().splitlines()[1])
        result.append(row)
    return result


def active(rows):
    retired = {r["supersedes"] for r in rows}
    seen = set()
    for r in rows:
        if r["id"] in retired:
            continue
        if r["kind"] == "state":
            if r["branch"] in seen:
                continue
            seen.add(r["branch"])
        yield r


def index(folder):
    rows = list(active(records(folder)))
    links = [
        f'- {r["kind"]} · [{r["title"]}]({r["id"][:7]}/{r["id"]}.md)' for r in rows
    ]
    (folder / "INDEX.md").write_text("# Current records\n\n" + "\n".join(links) + "\n")


def save(cwd, kind, status="observed", **data):
    p = project(cwd)
    if (
        not p
        or kind not in KINDS
        or status not in "observed accepted rejected inconclusive abandoned".split()
    ):
        raise ValueError("Invalid project, kind or status")
    folder = DB / "projects" / p[0]
    r = {k: " ".join(data.get(k, "").split()) for k in FIELDS}
    if (
        not all(r[k] for k in FIELDS[:4])
        or any(len(v) > 800 for v in r.values())
        or len(r["title"]) > 100
    ):
        raise ValueError("Supply concise title, summary, rationale and evidence")
    if status in ("rejected", "abandoned", "inconclusive") and not r["revisit"]:
        raise ValueError("Specify when to revisit")
    r.update(
        kind=kind,
        status=status,
        branch=git(cwd, "branch", "--show-current") or "detached",
    )
    if SECRET.search(json.dumps(r)):
        raise ValueError("Potential credential or opaque data. Redact first.")
    with locked():
        old = records(folder)
        if r["supersedes"] and not any(a["id"] == r["supersedes"] for a in old):
            raise ValueError("Unknown predecessor")
        for a in active(old):
            if all(a[k] == v for k, v in r.items()):
                return a["id"]
        now = dt.datetime.now(dt.timezone.utc)
        ident = now.strftime("%Y-%m-%dT%H%M%S%fZ")
        r.update(
            id=ident,
            head=git(cwd, "rev-parse", "--verify", "HEAD", optional=True) or "unborn",
            dirty=bool(git(cwd, "status", "--porcelain", "-uno")),
        )
        path = folder / ident[:7] / (ident + ".md")
        path.parent.mkdir(parents=True, exist_ok=True)
        body = (
            "---\n"
            + json.dumps(r, ensure_ascii=False)
            + "\n---\n\n# "
            + r["title"]
            + "\n"
        )
        for k in ["kind", "status", *FIELDS[1:], "branch", "head", "dirty"]:
            if r[k] != "":
                body += f"\n**{k.title()}**  \n{r[k]}\n"
        path.write_text(body)
        index(folder)
        git(DB, "add", "--", str(folder))
        git(DB, "commit", "-m", kind + " " + ident, "--", str(folder))
        return ident


def words(s):
    return set(re.findall(r"[a-z0-9_]{3,}", s.lower())) - set(
        "and for the with this that can try what how".split()
    )


def recall(cwd, query="", budget=2400, history=False):
    p = project(cwd)
    if not p:
        return ""
    with locked():
        rows = records(DB / "projects" / p[0])
    terms = words(query)
    branch = git(cwd, "branch", "--show-current") or "detached"
    ranked = []
    for r in rows if history else active(rows):
        score = len(terms & words(" ".join(r[k] for k in FIELDS)))
        if query and not score:
            continue
        if not query and r["kind"] == "state" and r["branch"] != branch:
            continue
        rank = (
            score * 10
            + int(r["branch"] == branch)
            + int(r["kind"] == "state" and not query) * 4
        )
        line = f'{r["id"]} {r["branch"]} {r["kind"]}/{r["status"]} {r["title"]}: {r["summary"][:220]}'
        if query:
            line += " | " + " | ".join(
                r[k] for k in ("rationale", "evidence", "revisit") if r[k]
            )
        line = line[: min(1800, budget)]
        ranked.append((rank, line))
    out = ""
    for _, line in sorted(ranked, key=lambda x: -x[0]):
        if len(out) + len(line) + 1 <= budget:
            out += line + "\n"
    return out


def sync():
    with locked():
        remote = git(DB, "remote", "get-url", "origin", optional=True)
        if not remote:
            return
        repo = (HOME / "private").read_text().strip()
        if remote not in [
            f"https://github.com/{repo}.git",
            f"https://github.com/{repo}",
            f"git@github.com:{repo}.git",
        ]:
            raise ValueError("Unexpected memory remote")
        destinations = git(DB, "remote", "get-url", "--push", "--all", "origin").splitlines()
        if not destinations or any(d not in [
            f"https://github.com/{repo}.git",
            f"https://github.com/{repo}",
            f"git@github.com:{repo}.git",
        ] for d in destinations):
            raise ValueError("Unexpected memory push destination")
        visibility = sp.check_output(
            ["gh", "repo", "view", repo, "--json", "visibility", "-q", ".visibility"],
            text=True,
            timeout=10,
        )
        if visibility.strip() != "PRIVATE":
            raise ValueError("Refusing non-private destination")
        git(DB, "fetch", "origin", "main")
        git(DB, "merge", "--ff-only", "origin/main")
        git(DB, "push", "origin", "main")


def hook(event):
    cwd = event["cwd"]
    name = event["hook_event_name"]
    if not project(cwd):
        return
    if name == "PostCompact":
        # Codex accepts only common output fields here. SessionStart(source=
        # compact) supplies the refreshed protocol and project overview.
        print("{}")
        return
    warning = {}
    if name in ["Stop", "PreCompact", "SessionStart"]:
        try:
            sync()
        except Exception:
            warning = {
                "systemMessage": "Engineering memory sync pending. Check private remote and git status."
            }
        if name != "SessionStart":
            print(json.dumps(warning))
            return
    prompt = event.get("prompt", "") if name == "UserPromptSubmit" else ""
    msg = Path(__file__).with_name("PROTOCOL.md").read_text() if not prompt else ""
    msg += recall(cwd, prompt)
    if msg:
        print(
            json.dumps(
                {
                    **warning,
                    "hookSpecificOutput": {
                        "hookEventName": name,
                        "additionalContext": msg,
                    },
                }
            )
        )


def serve():
    def tool(name, desc, fields, required):
        return dict(
            name=name,
            description=desc,
            inputSchema=dict(
                type="object",
                properties={k: dict(type="string") for k in ["cwd", *fields]},
                required=["cwd", *required],
                additionalProperties=False,
            ),
        )

    tools = [
        tool(
            "remember",
            "Save meaningful verified engineering knowledge. cwd is absolute project path. kind: "
            + ", ".join(KINDS)
            + ". status: observed, accepted, rejected, abandoned, inconclusive. revisit required for negative outcomes. supersedes is a record ID.",
            ["kind", "status", *FIELDS],
            ["kind", *FIELDS[:4]],
        ),
        tool(
            "recall",
            "Search this Git project's records. Supply absolute cwd and keywords.",
            ["query"],
            ["query"],
        ),
    ]
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps(dict(jsonrpc="2.0", id=None, error=dict(
                code=-32700, message="Parse error"))), flush=True)
            continue
        if not isinstance(req, dict) or not isinstance(req.get("method"), str):
            print(json.dumps(dict(jsonrpc="2.0", id=None, error=dict(
                code=-32600, message="Invalid request"))), flush=True)
            continue
        if "id" not in req:
            continue
        method = req["method"]
        resp = {"jsonrpc": "2.0", "id": req["id"]}
        if method == "initialize":
            resp["result"] = dict(
                protocolVersion=req.get("params", {}).get("protocolVersion", "2025-06-18"),
                capabilities={"tools": {}},
                serverInfo=dict(name="engineering-memory", version="0.1.0"),
            )
        elif method == "tools/list":
            resp["result"] = {"tools": tools}
        elif method == "tools/call":
            try:
                params = req["params"]
                result = {"remember": save, "recall": recall}[params["name"]](
                    **params["arguments"]
                )
                err = False
            except Exception as e:
                result = (
                    str(e)
                    if isinstance(e, ValueError)
                    else "Memory operation failed. Check local data."
                )
                err = True
            resp["result"] = dict(
                content=[dict(type="text", text=result or "No match")], isError=err
            )
        elif method == "ping":
            resp["result"] = {}
        else:
            resp["error"] = dict(code=-32601, message="Unknown method")
        print(json.dumps(resp), flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    command, *args = sys.argv[1:]
    if command == "serve":
        serve()
    elif command == "hook":
        hook(json.load(sys.stdin))
    elif command == "init":
        init()
    elif command == "sync":
        sync()
    elif command in ("search", "history"):
        print(recall(os.getcwd(), " ".join(args), 20000, command == "history"))
    else:
        sys.exit("Use init, search, history, sync, serve or hook")
