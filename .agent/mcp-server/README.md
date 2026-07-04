# Antigravity Agent Kit MCP

Local MCP server for the `.agent` folder in this project.

## What it exposes

Tools:

- `list_agent_items` - list `agents`, `skills`, `workflows`, `commands`, or `rules`
- `read_agent_item` - read one item by category/name
- `search_agent_kit` - search across the kit
- `get_agent_profile` - read an agent profile
- `get_skill` - read a skill `SKILL.md`
- `get_workflow` - read a workflow

Resources:

- `agentkit://architecture`
- `agentkit://mcp-config`
- `agentkit://agents/{name}`
- `agentkit://skills/{name}`
- `agentkit://workflows/{name}`
- `agentkit://commands/{name}`
- `agentkit://rules/{name}`

Prompts:

- `use_agent`
- `run_workflow`

## Client config

Add this server to your MCP config:

```json
{
  "mcpServers": {
    "antigravity-agent-kit": {
      "command": "node",
      "args": [
        "C:/Users/Spores 06/OneDrive/Desktop/anti/.agent/mcp-server/index.js"
      ]
    }
  }
}
```

For Antigravity/Gemini, the existing note says to put MCP config in:

```text
~/.gemini/antigravity/mcp_config.json
```

## Smoke test

From this folder:

```powershell
'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' | node index.js
```
