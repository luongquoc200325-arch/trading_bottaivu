#!/usr/bin/env node
import fs from "node:fs/promises";
import https from "node:https";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const SERVER_DIR = path.dirname(__filename);
const AGENT_ROOT = path.resolve(SERVER_DIR, "..");

const CATEGORIES = {
  agents: { dir: "agents", ext: ".md", uri: "agentkit://agents/" },
  skills: { dir: "skills", ext: null, uri: "agentkit://skills/" },
  workflows: { dir: "workflows", ext: ".md", uri: "agentkit://workflows/" },
  commands: { dir: "commands", ext: ".md", uri: "agentkit://commands/" },
  rules: { dir: "rules", ext: ".md", uri: "agentkit://rules/" }
};

const TOOL_SCHEMAS = [
  {
    name: "list_agent_items",
    description: "List items from the local .agent kit by category: agents, skills, workflows, commands, or rules.",
    inputSchema: {
      type: "object",
      properties: {
        category: { type: "string", enum: Object.keys(CATEGORIES), description: "The .agent category to list." }
      },
      required: ["category"]
    }
  },
  {
    name: "read_agent_item",
    description: "Read one agent, skill, workflow, command, or rule from the local .agent kit.",
    inputSchema: {
      type: "object",
      properties: {
        category: { type: "string", enum: Object.keys(CATEGORIES), description: "The .agent category." },
        name: { type: "string", description: "Item name without extension, for example orchestrator or mcp-builder." }
      },
      required: ["category", "name"]
    }
  },
  {
    name: "search_agent_kit",
    description: "Search text across .agent agents, skills, workflows, commands, rules, and shared data.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Case-insensitive search text." },
        category: { type: "string", enum: [...Object.keys(CATEGORIES), "shared", "all"], description: "Optional category filter." },
        maxResults: { type: "number", description: "Maximum result count. Default 20, max 100." }
      },
      required: ["query"]
    }
  },
  {
    name: "get_agent_profile",
    description: "Get metadata and instructions for a named specialist agent.",
    inputSchema: {
      type: "object",
      properties: { name: { type: "string", description: "Agent name, for example backend-specialist." } },
      required: ["name"]
    }
  },
  {
    name: "get_skill",
    description: "Get metadata and instructions for a named skill. Reads SKILL.md when the skill is a folder.",
    inputSchema: {
      type: "object",
      properties: { name: { type: "string", description: "Skill name, for example frontend-design or mcp-builder." } },
      required: ["name"]
    }
  },
  {
    name: "get_workflow",
    description: "Get a slash workflow definition from .agent/workflows.",
    inputSchema: {
      type: "object",
      properties: { name: { type: "string", description: "Workflow name without .md, for example orchestrate." } },
      required: ["name"]
    }
  },
  {
    name: "scan_crypto_token",
    description: "Scan public market data for a crypto token by CoinGecko id. Defaults to Chainbase ($C).",
    inputSchema: {
      type: "object",
      properties: {
        id: { type: "string", description: "CoinGecko coin id. Default: chainbase." },
        vsCurrency: { type: "string", description: "Quote currency. Default: usd." }
      }
    }
  }
];

function send(message) {
  process.stdout.write(`${JSON.stringify(message)}\n`);
}

function textResult(text) {
  return { content: [{ type: "text", text }] };
}

function jsonText(value) {
  return JSON.stringify(value, null, 2);
}

function assertCategory(category) {
  if (!CATEGORIES[category]) throw new Error(`Unknown category: ${category}`);
}

function normalizeName(name) {
  if (!name || typeof name !== "string") throw new Error("name is required");
  const clean = name.replace(/\\/g, "/").replace(/\.md$/i, "").replace(/\/SKILL$/i, "");
  if (clean.includes("..") || clean.startsWith("/") || path.isAbsolute(clean)) {
    throw new Error("Invalid item name");
  }
  return clean;
}

async function safeRead(filePath) {
  const resolved = path.resolve(filePath);
  if (!resolved.startsWith(AGENT_ROOT + path.sep) && resolved !== AGENT_ROOT) {
    throw new Error("Path escapes .agent root");
  }
  return fs.readFile(resolved, "utf8");
}

async function exists(filePath) {
  try {
    await fs.access(filePath);
    return true;
  } catch {
    return false;
  }
}

function parseFrontmatter(content) {
  if (!content.startsWith("---\n")) return { metadata: {}, body: content };
  const end = content.indexOf("\n---", 4);
  if (end === -1) return { metadata: {}, body: content };
  const raw = content.slice(4, end).trim();
  const body = content.slice(end + 5).replace(/^\s+/, "");
  const metadata = {};
  for (const line of raw.split(/\r?\n/)) {
    const match = line.match(/^([A-Za-z0-9_-]+):\s*(.*)$/);
    if (match) metadata[match[1]] = match[2];
  }
  return { metadata, body };
}

async function itemPath(category, name) {
  assertCategory(category);
  const clean = normalizeName(name);
  const config = CATEGORIES[category];
  const base = path.join(AGENT_ROOT, config.dir);

  if (category === "skills") {
    const skillDir = path.join(base, clean);
    const skillMd = path.join(skillDir, "SKILL.md");
    if (await exists(skillMd)) return skillMd;
    const directMd = path.join(base, `${clean}.md`);
    if (await exists(directMd)) return directMd;
    throw new Error(`Skill not found: ${clean}`);
  }

  const file = path.join(base, config.ext ? `${clean}${config.ext}` : clean);
  if (!(await exists(file))) throw new Error(`Item not found: ${category}/${clean}`);
  return file;
}

async function readItem(category, name) {
  const file = await itemPath(category, name);
  const content = await safeRead(file);
  const parsed = parseFrontmatter(content);
  return { category, name: normalizeName(name), path: file, ...parsed, content };
}

async function listItems(category) {
  assertCategory(category);
  const config = CATEGORIES[category];
  const dir = path.join(AGENT_ROOT, config.dir);
  const entries = await fs.readdir(dir, { withFileTypes: true });
  const items = [];

  for (const entry of entries) {
    if (entry.name.startsWith(".")) continue;
    if (category === "skills") {
      if (entry.isDirectory()) {
        const skillMd = path.join(dir, entry.name, "SKILL.md");
        const hasSkill = await exists(skillMd);
        let metadata = {};
        if (hasSkill) metadata = parseFrontmatter(await safeRead(skillMd)).metadata;
        items.push({ name: entry.name, type: hasSkill ? "skill" : "folder", metadata });
      } else if (entry.name.endsWith(".md")) {
        const name = entry.name.replace(/\.md$/i, "");
        const metadata = parseFrontmatter(await safeRead(path.join(dir, entry.name))).metadata;
        items.push({ name, type: "file", metadata });
      }
      continue;
    }

    if (entry.isFile() && entry.name.endsWith(config.ext)) {
      const name = entry.name.slice(0, -config.ext.length);
      const metadata = parseFrontmatter(await safeRead(path.join(dir, entry.name))).metadata;
      items.push({ name, type: "file", metadata });
    }
  }

  return items.sort((a, b) => a.name.localeCompare(b.name));
}

async function walk(dir, files = []) {
  const entries = await fs.readdir(dir, { withFileTypes: true });
  for (const entry of entries) {
    if (entry.name === "node_modules" || entry.name === ".git" || entry.name === "__pycache__" || entry.name === ".DS_Store") continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) await walk(full, files);
    else if (/\.(md|txt|json|csv|py|js|ts)$/i.test(entry.name)) files.push(full);
  }
  return files;
}

function httpGetJson(url) {
  return new Promise((resolve, reject) => {
    const request = https.get(url, { headers: { "User-Agent": "antigravity-agent-kit-mcp/1.0" } }, (response) => {
      let body = "";
      response.setEncoding("utf8");
      response.on("data", (chunk) => { body += chunk; });
      response.on("end", () => {
        if (response.statusCode < 200 || response.statusCode >= 300) {
          reject(new Error(`HTTP ${response.statusCode}: ${body.slice(0, 200)}`));
          return;
        }
        try {
          resolve(JSON.parse(body));
        } catch (error) {
          reject(new Error(`Invalid JSON response: ${error.message}`));
        }
      });
    });
    request.setTimeout(15000, () => request.destroy(new Error("Request timed out")));
    request.on("error", reject);
  });
}

async function scanCryptoToken({ id = "chainbase", vsCurrency = "usd" } = {}) {
  const cleanId = String(id || "chainbase").toLowerCase().replace(/[^a-z0-9-]/g, "");
  const cleanVs = String(vsCurrency || "usd").toLowerCase().replace(/[^a-z]/g, "");
  if (!cleanId) throw new Error("id is required");
  if (!cleanVs) throw new Error("vsCurrency is required");

  const url = new URL(`https://api.coingecko.com/api/v3/coins/${cleanId}`);
  url.searchParams.set("localization", "false");
  url.searchParams.set("tickers", "false");
  url.searchParams.set("market_data", "true");
  url.searchParams.set("community_data", "false");
  url.searchParams.set("developer_data", "false");
  url.searchParams.set("sparkline", "false");

  const data = await httpGetJson(url);
  const market = data.market_data || {};
  return {
    id: data.id,
    symbol: data.symbol?.toUpperCase(),
    name: data.name,
    asset_platform_id: data.asset_platform_id || null,
    contract_address: data.contract_address || null,
    price: market.current_price?.[cleanVs] ?? null,
    market_cap: market.market_cap?.[cleanVs] ?? null,
    fully_diluted_valuation: market.fully_diluted_valuation?.[cleanVs] ?? null,
    total_volume_24h: market.total_volume?.[cleanVs] ?? null,
    price_change_24h_percent: market.price_change_percentage_24h ?? null,
    market_cap_rank: data.market_cap_rank ?? null,
    circulating_supply: market.circulating_supply ?? null,
    total_supply: market.total_supply ?? null,
    max_supply: market.max_supply ?? null,
    source: "CoinGecko public API",
    fetched_at: new Date().toISOString()
  };
}

async function searchAgentKit({ query, category = "all", maxResults = 20 }) {
  if (!query || typeof query !== "string") throw new Error("query is required");
  const limit = Math.max(1, Math.min(Number(maxResults) || 20, 100));
  const roots = [];

  if (category === "all") {
    roots.push(...Object.values(CATEGORIES).map((c) => path.join(AGENT_ROOT, c.dir)), path.join(AGENT_ROOT, ".shared"));
  } else if (category === "shared") {
    roots.push(path.join(AGENT_ROOT, ".shared"));
  } else {
    assertCategory(category);
    roots.push(path.join(AGENT_ROOT, CATEGORIES[category].dir));
  }

  const needle = query.toLowerCase();
  const results = [];
  for (const root of roots) {
    if (!(await exists(root))) continue;
    for (const file of await walk(root)) {
      if (results.length >= limit) break;
      const content = await safeRead(file);
      const lines = content.split(/\r?\n/);
      for (let index = 0; index < lines.length; index += 1) {
        if (lines[index].toLowerCase().includes(needle)) {
          results.push({
            file: path.relative(AGENT_ROOT, file).replace(/\\/g, "/"),
            line: index + 1,
            text: lines[index].trim().slice(0, 300)
          });
          break;
        }
      }
      if (results.length >= limit) break;
    }
  }
  return results;
}

async function resourcesList() {
  const resources = [
    { uri: "agentkit://architecture", name: "Antigravity Kit Architecture", mimeType: "text/markdown" },
    { uri: "agentkit://mcp-config", name: "Existing MCP Config", mimeType: "application/json" }
  ];
  for (const category of Object.keys(CATEGORIES)) {
    for (const item of await listItems(category)) {
      resources.push({ uri: `${CATEGORIES[category].uri}${item.name}`, name: `${category}/${item.name}`, mimeType: "text/markdown" });
    }
  }
  return resources;
}

async function resourcesRead(uri) {
  if (uri === "agentkit://architecture") return safeRead(path.join(AGENT_ROOT, "ARCHITECTURE.md"));
  if (uri === "agentkit://mcp-config") return safeRead(path.join(AGENT_ROOT, "mcp_config.json"));

  for (const [category, config] of Object.entries(CATEGORIES)) {
    if (uri.startsWith(config.uri)) {
      const name = uri.slice(config.uri.length);
      return (await readItem(category, name)).content;
    }
  }
  throw new Error(`Unknown resource URI: ${uri}`);
}

async function callTool(name, args = {}) {
  switch (name) {
    case "list_agent_items":
      return textResult(jsonText(await listItems(args.category)));
    case "read_agent_item":
      return textResult(jsonText(await readItem(args.category, args.name)));
    case "search_agent_kit":
      return textResult(jsonText(await searchAgentKit(args)));
    case "get_agent_profile":
      return textResult(jsonText(await readItem("agents", args.name)));
    case "get_skill":
      return textResult(jsonText(await readItem("skills", args.name)));
    case "get_workflow":
      return textResult(jsonText(await readItem("workflows", args.name)));
    case "scan_crypto_token":
      return textResult(jsonText(await scanCryptoToken(args)));
    default:
      throw new Error(`Unknown tool: ${name}`);
  }
}

async function handle(request) {
  const { id, method, params = {} } = request;
  try {
    let result;
    if (method === "initialize") {
      result = {
        protocolVersion: params.protocolVersion || "2024-11-05",
        capabilities: { tools: {}, resources: {}, prompts: {} },
        serverInfo: { name: "antigravity-agent-kit-mcp", version: "1.0.0" }
      };
    } else if (method === "notifications/initialized") {
      return;
    } else if (method === "tools/list") {
      result = { tools: TOOL_SCHEMAS };
    } else if (method === "tools/call") {
      result = await callTool(params.name, params.arguments || {});
    } else if (method === "resources/list") {
      result = { resources: await resourcesList() };
    } else if (method === "resources/read") {
      result = { contents: [{ uri: params.uri, mimeType: params.uri === "agentkit://mcp-config" ? "application/json" : "text/markdown", text: await resourcesRead(params.uri) }] };
    } else if (method === "prompts/list") {
      result = {
        prompts: [
          {
            name: "use_agent",
            description: "Load a specialist agent profile and apply it to a task.",
            arguments: [
              { name: "agent", description: "Agent name", required: true },
              { name: "task", description: "Task to perform", required: true }
            ]
          },
          {
            name: "run_workflow",
            description: "Load a workflow and apply it to a task.",
            arguments: [
              { name: "workflow", description: "Workflow name", required: true },
              { name: "task", description: "Task arguments", required: true }
            ]
          }
        ]
      };
    } else if (method === "prompts/get") {
      if (params.name === "use_agent") {
        const agent = await readItem("agents", params.arguments?.agent);
        result = { messages: [{ role: "user", content: { type: "text", text: `${agent.content}\n\nTask:\n${params.arguments?.task || ""}` } }] };
      } else if (params.name === "run_workflow") {
        const workflow = await readItem("workflows", params.arguments?.workflow);
        result = { messages: [{ role: "user", content: { type: "text", text: `${workflow.content}\n\nArguments:\n${params.arguments?.task || ""}` } }] };
      } else {
        throw new Error(`Unknown prompt: ${params.name}`);
      }
    } else {
      throw new Error(`Unsupported method: ${method}`);
    }
    if (id !== undefined) send({ jsonrpc: "2.0", id, result });
  } catch (error) {
    if (id !== undefined) send({ jsonrpc: "2.0", id, error: { code: -32000, message: error.message } });
  }
}

let buffer = "";

async function dispatchJson(raw) {
  const trimmed = raw.trim();
  if (!trimmed) return;
  try {
    await handle(JSON.parse(trimmed));
  } catch (error) {
    send({ jsonrpc: "2.0", error: { code: -32700, message: `Parse error: ${error.message}` } });
  }
}

function contentLengthFrame() {
  const headerEnd = buffer.indexOf("\r\n\r\n");
  if (headerEnd === -1) return null;
  const header = buffer.slice(0, headerEnd);
  const match = header.match(/Content-Length:\s*(\d+)/i);
  if (!match) return null;
  const length = Number(match[1]);
  const bodyStart = headerEnd + 4;
  const bodyEnd = bodyStart + length;
  if (buffer.length < bodyEnd) return undefined;
  const body = buffer.slice(bodyStart, bodyEnd);
  buffer = buffer.slice(bodyEnd);
  return body;
}

process.stdin.setEncoding("utf8");
process.stdin.on("data", async (chunk) => {
  buffer += chunk;

  while (buffer.length > 0) {
    if (buffer.startsWith("Content-Length:")) {
      const frame = contentLengthFrame();
      if (frame === undefined) break;
      if (frame === null) {
        const lineEnd = buffer.indexOf("\n");
        if (lineEnd === -1) break;
        const line = buffer.slice(0, lineEnd);
        buffer = buffer.slice(lineEnd + 1);
        await dispatchJson(line);
      } else {
        await dispatchJson(frame);
      }
      continue;
    }

    const lineEnd = buffer.indexOf("\n");
    if (lineEnd === -1) break;
    const line = buffer.slice(0, lineEnd);
    buffer = buffer.slice(lineEnd + 1);
    await dispatchJson(line);
  }
});


