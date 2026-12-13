# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [0.3.0] - 2026-12-13

Continued in [Atidel111/social-publish-mcp](https://github.com/Atidel111/social-publish-mcp).

### Added
- `validate` MCP tool and `social-publish-mcp validate <file>` command: check a whole batch without opening
  Chrome - files, text limits, schedule windows, option values, batch duplicates - plus the plan per job
  (derived YouTube title, description length, TikTok's 5-minute rounding).
- CSV batch files for `batch`/`validate`: one row per post, `tags` separated by `|`, `options` as a JSON object,
  quoted fields with commas or line breaks supported.
- `status` now warns when the extension and server versions differ (with reload instructions).

### Fixed
- The Chrome extension's manifest version had drifted from the package version (0.1.0 vs 0.2.0); both now track
  `__version__`, guarded by a test.
- Facebook dry runs now record a screenshot like the YouTube and TikTok dry runs.
- `history.jsonl` is rotated past 512 KB (up to 2,000 recent entries kept) so long-lived installs stay fast.
- The CDP key map used by `Page.type_keys` now covers punctuation (`: . , / ; - _ = +`) instead of falling back to
  an invalid key code.

## [0.2.0] - 2026-10-31

### Added
- One-line installers: `install.ps1` (Windows) and `install.sh` (macOS/Linux).
- `social-publish-mcp setup`: copies the Chrome extension to `~/.social-publish-mcp/extension`, installs the Claude Code
  skill and registers the MCP server in Claude Code, Claude Desktop, Cursor, Windsurf, VS Code, Gemini CLI and Codex
  (configs merged and backed up); opens `chrome://extensions` and the extension folder.
- `docs/AGENT_INSTALL.md`: install instructions an AI agent can follow end to end.
- The extension and the skill now ship inside the Python package.

## [0.1.0] - 2026-10-31

First public release.

### Added
- MCP server (stdio) with the tools `publish`, `publish_batch`, `check_accounts`, `status` and `history`.
- Command line: `--check`, `post`, `batch`, `status`, `history`.
- Chrome MV3 companion extension: a generic Chrome DevTools Protocol relay (one tab per job, dedicated window and
  tab group), pinned on first use.
- Drivers for YouTube Studio (title, description, tags, playlists, audience, altered-content disclosure, publish or
  schedule), Facebook Page reels in Meta Business Suite (upload, caption, remix setting, share or schedule) and
  TikTok Studio (upload, caption, visibility, comments, AI label, post or schedule).
- Validation of every job before anything runs; dry runs; read-back of date and time before scheduling.
- Results history (`history.jsonl`), failure screenshots and DOM summaries.
- Hub/peer mode so several agents and the CLI share one bridge.
- Agent skill (`skill/SKILL.md`) and documentation of verified site behaviour (`docs/platform_notes.md`).
