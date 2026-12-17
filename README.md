# Workflow Agent Platform

Single-user local-first agent platform with LangGraph orchestration.

## Features

- **LangGraph Orchestration**: Per-turn orchestrator with specialist routing
- **SSE Streaming**: Real-time token streaming via Server-Sent Events
- **Cost Accounting**: Automatic cost calculation per run
- **Tracing**: Pluggable tracing with Langfuse (optional) or NoopTracer
- **Audit Log**: Append-only immutable audit log with separate retention
- **Backup/Restore**: One-command backup and restore with zstd compression
- **Local-First**: Four seam patterns for single-user deployment with multi-tenancy ready

## Quick Start

```bash
# Start services
docker compose up -d

# Run migrations
docker compose run --rm migrate

# Check health
curl http://localhost:8000/_/health
```

## Configuration

Environment variables (all prefixed with `WF_`):

| Variable | Default | Description |
|----------|---------|-------------|
| `WF_DB_HOST` | localhost | PostgreSQL host |
| `WF_DB_PORT` | 5432 | PostgreSQL port |
| `WF_DB_USER` | workflow | PostgreSQL user |
| `WF_DB_PASSWORD` | workflow | PostgreSQL password |
| `WF_DB_NAME` | workflow | PostgreSQL database |
| `WF_AUTH_STATIC_TOKEN` | dev-token-change-me | Bearer token for auth |
| `WF_LANGFUSE_ENABLED` | false | Enable Langfuse tracing |
| `WF_LANGFUSE_PUBLIC_KEY` | | Langfuse public key |
| `WF_LANGFUSE_SECRET_KEY` | | Langfuse secret key |
| `WF_MODEL_API_KEY` | | Anthropic API key |
| `WF_MODEL_NAME` | claude-sonnet-4-20250514 | Model name |

## API Endpoints

### Chat

- `POST /v1/chat` - Send a message and stream response (SSE)
- `POST /v1/threads` - Create a new thread
- `GET /v1/threads` - List threads
- `GET /v1/threads/{id}` - Get a thread
- `POST /v1/feedback` - Submit feedback on a run

### Health

- `GET /_/status` - Simple status check
- `GET /_/health` - Detailed health with component status

### Scaffolded

- `POST /v1/call/{agent_id}` - Direct agent call (404 until piece 2)

## CLI

```bash
# Interactive chat
wf chat

# Continue existing thread
wf chat --thread-id <uuid>

# Backup database
wf backup ./backup.tar.zst

# Restore from backup
wf restore ./backup.tar.zst --force

# Start server
wf serve --port 8000 --reload
```

## Architecture

```
src/workflow/
├── domain/          # Core protocols and entities
├── infrastructure/  # Database, tracing, auth implementations
├── application/     # Business logic and services
├── orchestrator/    # LangGraph orchestration
├── api/             # FastAPI endpoints
└── cli/             # Command-line interface
```

### Layered Architecture

Enforced by import-linter:
- `api` → `application` → `domain` ← `infrastructure`
- Domain has no infrastructure dependencies
- Orchestrator is independent of infrastructure

### Local-First Seams

1. **UserContext Protocol**: Stub returning defaults, ready for multi-user
2. **owner_id Column**: On every row, defaulted to `owner_default`
3. **tenant_id Column**: On every row, defaulted to `tenant_default`
4. **Settings by Scope**: One `scope=global` row, extensible
5. **AuthPort Protocol**: Static token adapter for single-user

## Development

```bash
# Install dependencies
pip install -e ".[all]"

# Run tests
pytest

# Type checking
mypy src/workflow

# Import linting
lint-imports

# Format code
ruff format src tests
ruff check --fix src tests
```

## License

MIT
