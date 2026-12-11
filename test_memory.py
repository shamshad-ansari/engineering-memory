import concurrent.futures as cf
import json, os, subprocess as sp, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import memory as m

BASE = Path(__file__).resolve().parent


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(
            os.environ,
            EM_HOME=str(self.root / "private"),
            CODEX_HOME=str(self.root / "config"),
        )
        env.start()
        self.addCleanup(env.stop)
        attrs = patch.multiple(
            m, HOME=self.root / "private", DB=self.root / "private/data"
        )
        attrs.start()
        self.addCleanup(attrs.stop)
        m.init()
        self.repo = self.root / "code"
        self.repo.mkdir()
        m.git(self.repo, "init", "-b", "main")
        self.data = dict(
            cwd=str(self.repo),
            kind="experiment",
            title="Wide tree",
            summary="Throughput fell",
            rationale="Verification overhead",
            evidence="Synthetic benchmark",
            status="rejected",
            revisit="Change hardware",
        )

    def save(self, **kw):
        return m.save(**{**self.data, **kw})

    def test_negative(self):
        with self.assertRaises(ValueError):
            self.save(revisit="")
        self.save()
        self.assertIn("Change hardware", m.recall(self.repo, "tree"))
        self.assertEqual(m.recall(self.repo, "cache"), "")

    def test_isolation(self):
        self.save()
        other = self.root / "other"
        other.mkdir()
        m.git(other, "init")
        self.assertFalse(m.recall(other))

    def test_duplicate(self):
        self.assertEqual(self.save(), self.save())

    def test_history(self):
        a = self.save()
        self.save(title="Narrow", supersedes=a)
        self.assertNotIn("Wide", m.recall(self.repo))
        self.assertIn("Wide", m.recall(self.repo, history=True))

    def test_secret(self):
        with self.assertRaises(ValueError):
            self.save(summary="password=example")

    def test_worktrees(self):
        m.git(
            self.repo,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=x@example.com",
            "commit",
            "--allow-empty",
            "-m",
            "start",
        )
        other = self.root / "linked"
        m.git(self.repo, "worktree", "add", "-b", "test", str(other))
        self.assertEqual(m.project(other)[0], m.project(self.repo)[0])
        self.save(kind="state")
        self.assertFalse(m.recall(other))

    def test_remote(self):
        m.git(self.repo, "remote", "add", "origin", "git@github.com:Team/Demo.git")
        a = m.project(self.repo)[0]
        m.git(self.repo, "remote", "set-url", "origin", "https://github.com/team/demo")
        self.assertEqual(a, m.project(self.repo)[0])

    def test_parallel(self):
        with cf.ThreadPoolExecutor(4) as pool:
            self.assertEqual(
                len(set(pool.map(lambda n: self.save(title=str(n)), range(16)))), 16
            )
        self.assertLessEqual(len(m.recall(self.repo, "tree", 400)), 400)
        self.assertEqual(
            len(m.records(m.DB / "projects" / m.project(self.repo)[0])), 16
        )

    def test_public(self):
        m.git(m.DB, "remote", "add", "origin", "https://github.com/test/private.git")
        (m.HOME / "private").write_text("test/private")
        with patch.object(sp, "check_output", return_value="PUBLIC"):
            with self.assertRaisesRegex(ValueError, "non-private"):
                m.sync()

    def test_push_destination(self):
        m.git(m.DB, "remote", "add", "origin", "https://github.com/test/private.git")
        m.git(m.DB, "remote", "set-url", "--push", "origin", "https://github.com/test/public.git")
        (m.HOME / "private").write_text("test/private")
        with patch.object(sp, "check_output") as visibility:
            with self.assertRaisesRegex(ValueError, "push destination"):
                m.sync()
            visibility.assert_not_called()

    def test_absolute_project(self):
        self.assertIsNone(m.project("."))

    def test_sync_fast_forward_and_divergence(self):
        remote = self.root / "remote.git"
        m.git(self.root, "init", "--bare", str(remote))
        m.git(m.DB, "remote", "add", "origin", str(remote))
        m.git(m.DB, "push", "-u", "origin", "main")
        clone = self.root / "clone"
        m.git(self.root, "clone", "-b", "main", str(remote), str(clone))
        m.git(clone, "config", "user.name", "Test")
        m.git(clone, "config", "user.email", "memory@localhost")
        (m.HOME / "private").write_text("test/private")
        original_git = m.git

        def local_git(root, *args, **kw):
            if args[:2] == ("remote", "get-url"):
                return "https://github.com/test/private.git"
            return original_git(root, *args, **kw)

        with patch.object(m, "git", side_effect=local_git), patch.object(sp, "check_output", return_value="PRIVATE"):
            self.save()
            m.sync()
            self.assertEqual(original_git(m.DB, "rev-parse", "HEAD"), original_git(remote, "rev-parse", "main"))
            original_git(clone, "pull", "--ff-only")
            original_git(clone, "commit", "--allow-empty", "-m", "Remote change")
            original_git(clone, "push")
            m.sync()
            self.assertEqual(original_git(m.DB, "rev-parse", "HEAD"), original_git(clone, "rev-parse", "HEAD"))
            self.save(title="Local divergence")
            original_git(clone, "commit", "--allow-empty", "-m", "Divergent change")
            original_git(clone, "push")
            remote_head = original_git(remote, "rev-parse", "main")
            with self.assertRaises(RuntimeError):
                m.sync()
            self.assertEqual(original_git(remote, "rev-parse", "main"), remote_head)

    def test_malformed_mcp(self):
        output = sp.check_output(
            [sys.executable, str(BASE / "memory.py"), "serve"],
            input='broken\n[]\n{"id": 4, "method": "ping"}\n', text=True,
        )
        replies = [json.loads(line) for line in output.splitlines()]
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1]["error"]["code"], -32600)
        self.assertEqual(replies[2]["result"], {})

    def test_mcp_hooks(self):
        def run(mode, *events):
            payload = "".join(json.dumps(e) + "\n" for e in events)
            return [
                json.loads(x)
                for x in sp.check_output(
                    [sys.executable, str(BASE / "memory.py"), mode],
                    input=payload,
                    text=True,
                ).splitlines()
            ]

        r = run(
            "serve",
            dict(id=1, method="initialize", params=dict(protocolVersion="2025-06-18")),
            dict(id=2, method="tools/list"),
            dict(
                id=3,
                method="tools/call",
                params=dict(name="remember", arguments=self.data),
            ),
        )
        self.assertFalse(r[-1]["result"]["isError"])
        for name in [
            "SessionStart",
            "PostCompact",
            "UserPromptSubmit",
            "Stop",
            "PreCompact",
        ]:
            output = run(
                "hook",
                dict(
                    hook_event_name=name,
                    cwd=str(self.repo),
                    prompt="tree" if name == "UserPromptSubmit" else "",
                ),
            )
            if name == "PostCompact":
                self.assertEqual(output, [{}])
            elif name not in ["Stop", "PreCompact"]:
                self.assertIn("Wide tree", str(output))

    def test_installer(self):
        import shutil

        if not shutil.which("codex"):
            self.skipTest("No Codex")
        config = self.root / "config"
        config.mkdir()
        original = '[features]\nhooks = true\n\n[mcp_servers.existing]\ncommand = "existing"\nargs = []\n'
        (config / "config.toml").write_text(original)
        existing_hook = {"hooks": [{"type": "command", "command": "echo existing"}]}
        original_hooks = json.dumps({"hooks": {"Stop": [existing_hook]}})
        (config / "hooks.json").write_text(original_hooks)
        for _ in range(2):
            sp.run(
                [sys.executable, str(BASE / "setup.py")],
                check=True,
                capture_output=True,
            )
        hooks = json.loads((self.root / "config/hooks.json").read_text())["hooks"]
        self.assertTrue(all(len(h) == (2 if event == "Stop" else 1) for event, h in hooks.items()))
        self.assertEqual(hooks["Stop"][0], existing_hook)
        self.assertEqual((config / "config.pre-engineering.toml").read_text(), original)
        self.assertEqual((config / "hooks.pre-engineering.json").read_text(), original_hooks)
        self.assertTrue((config / "config.toml").read_text().startswith(original.rstrip()))
        self.assertIn(
            "engineering-memory",
            sp.check_output(["codex", "mcp", "list"], text=True, stderr=sp.DEVNULL),
        )


if __name__ == "__main__":
    unittest.main()
