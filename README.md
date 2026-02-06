# Route Optimization Multi-Agent System

A multi-agent route optimization system using Microsoft Agent Framework with Group Chat pattern. Automatically redistributes delivery routes when a driver becomes unavailable.

**Designed for stateless invocation from M365 Copilot Agent** with conversation history support for iterative reasoning.

## Architecture

```
┌─────────────────────┐
│   M365 Copilot      │
│   (Conversation)    │
└─────────┬───────────┘
          │ driver_name, reason, conversation_history
          ▼
┌─────────────────────┐
│  Azure Functions    │  ◄── Stateless API
│  /api/optimize-routes│
└─────────┬───────────┘
          │
          ▼
    ┌──────────────┐
    │ Orchestrator │ ◄── Reviews & decides: ACCEPT or RE-ITERATE
    └──────┬───────┘
           │
   ┌───────┼───────┐
   ▼       ▼       ▼
┌───────┐ ┌────────┐ ┌────────┐
│ Route │ │Schedule│ │ Driver │
│Analyzer│ │Optimizer│ │Assigner│
│ (MCP) │ │ (API)  │ │(Reason)│
└───────┘ └────────┘ └────────┘
```

**Agent Responsibilities:**

| Agent | Tools | Responsibility |
|-------|-------|----------------|
| **RouteAnalyzer** | MCP: `get_impacted_deliveries`, `get_potential_replacement_drivers` | Fetches impacted deliveries and potential replacements from MCP server |
| **ScheduleOptimizer** | API: `get_optimized_route_assignments` | Calls optimization API to get optimal driver-delivery assignments |
| **DriverAssigner** | None (reasoning) | Reviews all outputs + conversation history, produces final assignments |
| **Orchestrator** | None (coordination) | Reviews final plan, decides to ACCEPT or request RE-ITERATION (max 2x) |

## Prerequisites

- [Azure Developer CLI (azd)](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd)
- [Python 3.11+](https://www.python.org/downloads/)
- Azure subscription with Azure OpenAI access
- MCP server for driver/route data (configured separately)

## Quick Start

```bash
azd auth login
azd env new dev
azd env set AZURE_LOCATION eastus2
azd up
```

## Frontend

A web-based UI is included at `src/frontend/index.html` for interacting with the optimization system.

![Frontend Screenshot](docs/screenshot.png)

**Features:**
- Visual agent workflow progress
- Real-time chat interface showing agent conversations
- Driver selection dropdown
- Markdown-rendered agent responses

**Running locally:** Open `src/frontend/index.html` in a browser after configuring `config.local.js` with your API endpoint.

**After deployment:** The `postprovision` hook generates `config.local.js` with your Azure Function URL.

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/health` | GET | Health check |
| `/api/optimize-routes` | POST | Trigger optimization (see below) |
| `/api/drivers` | GET | Deprecated - use MCP tools |
| `/api/routes/{driver_id}` | GET | Deprecated - use MCP tools |

### POST /api/optimize-routes

**Request Body (from M365 Copilot):**
```json
{
    "driver_name": "Jan de Vries",
    "reason": "called in sick",
    "conversation_history": [
        {"role": "user", "content": "Jan is sick, reassign his deliveries"},
        {"role": "assistant", "content": "I'll analyze Jan's route..."}
    ]
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `driver_name` | string | Yes | Name of the unavailable driver |
| `reason` | string | No | Reason for unavailability (default: "is unavailable") |
| `conversation_history` | array | No | Prior messages in OpenAI chat format for follow-up reasoning |

**Response:**
```json
{
    "status": "success",
    "driver_info": {"name": "Jan de Vries", "reason": "called in sick"},
    "is_follow_up": true,
    "affected_deliveries": 15,
    "reassignments": [{"driver": "Pieter van den Berg", "details": "DEL001, DEL002, DEL003"}],
    "reasoning": "RouteAnalyzer: Identified 15 deliveries... | ScheduleOptimizer: ...",
    "final_plan_summary": "FINAL PLAN: ...",
    "conversation": [{"agent": "RouteAnalyzer", "response": "..."}],
    "metadata": {
        "agent_turns": 4,
        "timestamp": "2026-02-06T10:30:00Z",
        "conversation_history_provided": true
    }
}
```

## Local Development

```bash
cd src/functions
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
# Update local.settings.json with AZURE_OPENAI_ENDPOINT
func start
```

## Project Structure

```
├── azure.yaml              # azd configuration
├── infra/                  # Bicep IaC (OpenAI, Functions, Monitoring)
├── src/
│   ├── functions/          # Python Azure Functions (API + Agents)
│   └── frontend/           # Web UI (HTML + Tailwind CSS)
└── hooks/                  # azd lifecycle hooks
```

## Azure Resources

Azure OpenAI (GPT-4o) • AI Foundry Hub & Project • Azure Functions • Application Insights • Storage Account

## Monitoring

Azure OpenAI usage is logged to Log Analytics. See [Azure OpenAI Monitoring Queries](docs/Azure_OpenAI_Monitoring_Queries.md) for KQL queries to track:

- **Token usage** - Prompt and completion tokens over time
- **API calls** - Total calls per model, streaming vs non-streaming
- **Latency** - Per request and per model (avg, max, P95)
- **Request details** - Individual request inspection, slow request detection

## Clean Up

```bash
azd down
```

## License

MIT
