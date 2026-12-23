# MiroFish MCP server and CLI

Run a whole MiroFish prediction (ontology, graph, simulation, report) from an MCP client such as
Claude Code, Claude Desktop or Cursor, or from a shell script. It only talks to the existing backend
API and lives in its own environment, so the backend's dependencies are unchanged.

Supports macOS and Linux.

## Setup

1. Set up MiroFish as in the main README: fill in `.env` and run `npm run setup:backend`.
2. Install this package:

   ```bash
   cd integrations/mcp
   uv sync
   ```

3. Register the server, using the absolute path printed by `realpath .venv/bin/mirofish-mcp`:

   ```bash
   claude mcp add --scope user mirofish -- /absolute/path/to/mirofish-mcp
   ```

   For other MCP clients:

   ```json
   {"mcpServers": {"mirofish": {"command": "/absolute/path/to/mirofish-mcp"}}}
   ```

If the backend is not already running, it is started on `127.0.0.1` when a prediction starts.

## Tools

| Tool | Purpose |
| --- | --- |
| `start_prediction` | Start a run from text or PDF/MD/TXT files; returns a job id immediately |
| `prediction_status` | Current stage and progress |
| `get_prediction_report` | The finished report, in Markdown |
| `ask_report_agent` | Follow-up questions about a finished run |
| `list_predictions` | All runs, newest first |

Runs take minutes, so they happen in a separate process and continue if the client closes. If that
process is interrupted, the next `prediction_status` call resumes the run from its last stage.

Runs use LLM tokens and Zep quota, and send the seed material to both providers. Start with a low
`max_rounds`.

## CLI

```bash
.venv/bin/mirofish run "How will residents react?" --file news.md --rounds 5   # wait and print the report
.venv/bin/mirofish start "How will residents react?" --text "..." --rounds 5   # return a job id
.venv/bin/mirofish status <job_id>
.venv/bin/mirofish report <job_id>
```

## Options

| Variable | Default | Meaning |
| --- | --- | --- |
| `MIROFISH_ROOT` | this checkout | MiroFish checkout to start the backend from |
| `MIROFISH_URL` | `http://127.0.0.1:5001` | Backend address |
| `MIROFISH_DATA` | `~/.mirofish` | Job state, reports and logs |
| `MIROFISH_LANG` | `en` | Report language (`en` or `zh`) |
| `MIROFISH_STALL_MINUTES` | `20` | Fail a run that makes no progress for this long |

## Tests

```bash
uv run pytest
```
