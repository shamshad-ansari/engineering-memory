# Engineering Memory

Keep dated, searchable engineering decisions across Codex sessions. Python 3.10+, Git 2.31+, macOS or Linux. Uses the standard library. The private store lives at ~/.engineering-memory/data. No transcript ingestion, embedding API or background model.

## Install

Use a clean extracted release directory and a current local Codex CLI. For GitHub publication install GitHub CLI and sign in with gh auth login. For HTTPS Git credentials run gh auth setup-git if needed. Confirm the selected personal account with gh api user --jq .login.

    python3 -m unittest -v
    python3 setup.py --publish

Omit --publish for local-only use. Publication creates engineering-memory-data privately first, then engineering-memory publicly. It expects unused names. It will not adopt existing GitHub repos. Once installed, restart Codex, review the five commands in /hooks and confirm engineering-memory in /mcp. The installer copies the runtime to ~/.engineering-memory/app, merges user hooks, backs up pre-existing hooks and config.toml once and registers the MCP server. The local memory server is approved for automatic tool calls; other MCP permissions and native memory settings are preserved. Review and trust the five hooks in /hooks before they run. Keep the installed Python interpreter available.

## Check a real session

In a disposable Git repo, ask Codex to compare two implementations, measure both, and revert the slower version. Start a fresh session and ask why that version lost and when to retry it. Compare with the observed timings. Try a typo correction and verify it adds no record. This tests agent judgment, which the automated tests cannot guarantee.

## Daily use

Open any Git project. SessionStart syncs and supplies current records, including the SessionStart emitted after compaction. UserPromptSubmit ranks by keyword overlap, branch and recency. Each injection caps record text at 2,400 characters. PostCompact returns an acknowledgement; Codex does not accept context injection there. The model decides when to call remember during work. Each call commits immediately to the private store. Stop and PreCompact retry private sync. A crash before the model calls remember can lose an observation. No post-tool transcript logging. Empty projects initialize on first meaningful write.

From your code directory run

    python3 ~/.engineering-memory/app/memory.py search verification
    python3 ~/.engineering-memory/app/memory.py history
    python3 ~/.engineering-memory/app/memory.py sync

Browse projects/<name-hash>/INDEX.md on private GitHub. Monthly folders preserve chronological history. Metadata is JSON inside YAML front matter. HEAD is a snapshot reference. Dirty covers tracked files only. Include exact code commits, files and measurements in evidence when available. A discarded experiment needs no code commit.

Active views suppress exact duplicates, older branch states and explicitly superseded records. No semantic merging or destructive pruning. Use short, distinctive titles. Query history for older records. Keyword ranking can miss synonyms. Budgets apply per hook, not to the cumulative conversation.

## Portability and privacy

Other MCP clients can launch python3 with the absolute path to ~/.engineering-memory/app/memory.py and argument serve over stdio. Supply PROTOCOL.md as instructions. Clients without hooks must call recall and trigger sync themselves. Plain Markdown also works without the server. Only Codex has a bundled installer.

GitHub SSH and HTTPS origins map to one project. Local-only repos use the shared Git directory. Adding or renaming a remote changes the key. Worktrees share project knowledge. Check branch labels before reusing results. On another machine clone the private repo to ~/.engineering-memory/data before installing locally, then write owner/engineering-memory-data to ~/.engineering-memory/private. Keep the same origin on both machines.

Use only on trusted projects permitted to sync to your personal account. Global hooks apply across repos. MCP accepts caller-supplied project paths. This is not an isolation boundary. The heuristic credential check can miss sensitive content. Local records and git history are plaintext. Visibility and all effective push destinations are checked before sync. A private remote does not protect against later visibility changes. Never publish the data directory.

Local writes serialize under a lock. Offline commits remain local. Divergent histories stop automatic sync. Inspect git status and git log --all --oneline in the data repo, reconcile both histories, then run sync. Never force push. If interrupted during a write inspect uncommitted records. To disable, remove only the engineering-memory commands in the active Codex hooks.json, run codex mcp remove engineering-memory and restart. This preserves data.

## Development

Run python3 -m unittest -v. Tests use temporary repositories and isolated Codex settings. They check MCP requests, fresh-process recall, compaction, rejected experiments, project separation, duplicate suppression, concurrent writes, worktrees and public destination refusal. They do not measure model quality or live GitHub behavior.
