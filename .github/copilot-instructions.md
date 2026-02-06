# Route Optimization Agents - Copilot Instructions

## Project Overview
This is a multi-agent route optimization application using Microsoft Agent Framework with Group Chat pattern, deployed to Azure via Azure Developer CLI (azd). Designed for stateless invocation from M365 Copilot Agent.

## Key Technologies
- **Python 3.11** - Primary language
- **Azure Functions** - Serverless API hosting
- **Azure OpenAI** - GPT-4o for agent reasoning
- **Azure AI Foundry** - AI project management
- **Bicep** - Infrastructure as Code
- **azd** - Azure Developer CLI for deployment
- **MCP Tools** - Data retrieval via MCP server

## Architecture
- **Group Chat Pattern**: Orchestrator coordinates RouteAnalyzer, ScheduleOptimizer, and DriverAssigner agents
- **Managed Identity**: Keyless authentication to Azure OpenAI
- **Stateless HTTP API**: Accepts conversation history for follow-up reasoning
- **Re-iteration Support**: Orchestrator can request workflow re-iteration (max 2x)

## Agent Responsibilities
| Agent | Tools | Role |
|-------|-------|------|
| RouteAnalyzer | MCP: `get_impacted_deliveries`, `get_potential_replacement_drivers` | Fetches data from MCP server |
| ScheduleOptimizer | API: `get_optimized_route_assignments` | Gets optimized suggestions |
| DriverAssigner | None | Reasons over all outputs, produces final assignments |
| Orchestrator | None | Coordinates flow, decides ACCEPT or RE-ITERATE |

## Code Conventions
- Use `async` functions for HTTP triggers
- Use `DefaultAzureCredential` for Azure authentication
- Agent instructions should be clear, structured prompts with tool references
- Conversation history in OpenAI chat format: `[{"role": "user"|"assistant", "content": str}]`
- DriverAssigner is a pure reasoning agent (no tools)

## Deployment
- Use `azd up` for full deployment
- Use `azd deploy` for code-only deployment
- Use `azd provision` for infrastructure-only deployment

## Testing
- Health check: `GET /api/health`
- Trigger optimization: `POST /api/optimize-routes` with:
  ```json
  {
    "driver_name": "Jan de Vries",
    "reason": "called in sick",
    "conversation_history": []
  }
  ```

## M365 Copilot Integration
- Agent is stateless - all context must be passed in the request
- Conversation history enables iterative reasoning on follow-up requests
- Response includes structured JSON for parsing by M365 Copilot
- Orchestrator uses "OPTIMIZATION COMPLETE" signal to indicate workflow completion
