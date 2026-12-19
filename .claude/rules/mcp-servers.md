---
paths:
  - "claude/mcp-servers.json"
---
# User-scope MCP servers

Claude Code does not read this file. `mise run sync:claude-mcp` merges it into
`mcpServers` in `~/.claude.json`; run it after an edit. Sandboxed sessions get
the result at their next start, when `agent-sandbox` copies the host's
`mcpServers` into `~/.claude-nono`.
