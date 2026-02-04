# Route Optimization Multi-Agent System

A multi-agent route optimization application using Microsoft Agent Framework with Group Chat pattern. This system automatically redistributes delivery routes when a driver becomes unavailable (e.g., calls in sick).

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         Azure Cloud                                  │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │                    Azure Functions (API)                        │ │
│  │  ┌─────────────────────────────────────────────────────────┐   │ │
│  │  │              Group Chat Workflow                         │   │ │
│  │  │                                                          │   │ │
│  │  │  ┌──────────────┐                                       │   │ │
│  │  │  │ Orchestrator │ ◄─── Azure OpenAI (GPT-4o)            │   │ │
│  │  │  └──────┬───────┘                                       │   │ │
│  │  │         │                                               │   │ │
│  │  │    ┌────┴────┬────────────┐                            │   │ │
│  │  │    ▼         ▼            ▼                            │   │ │
│  │  │  ┌─────┐  ┌───────┐  ┌─────────┐                      │   │ │
│  │  │  │Route│  │Schedule│  │ Driver  │                      │   │ │
│  │  │  │Agent│  │ Agent │  │  Agent  │                      │   │ │
│  │  │  └─────┘  └───────┘  └─────────┘                      │   │ │
│  │  └─────────────────────────────────────────────────────────┘   │ │
│  └────────────────────────────────────────────────────────────────┘ │
│                                                                      │
│  ┌──────────────┐  ┌─────────────────┐  ┌──────────────────────┐   │
│  │ Azure OpenAI │  │ AI Foundry Hub  │  │ Application Insights │   │
│  └──────────────┘  └─────────────────┘  └──────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
```

## Agents

| Agent | Role |
|-------|------|
| **Orchestrator** | Coordinates the conversation flow and synthesizes final plan |
| **RouteAnalyzer** | Analyzes affected routes and identifies at-risk deliveries |
| **ScheduleOptimizer** | Creates optimal redistribution plans considering time windows |
| **DriverAssigner** | Matches available drivers to routes based on capacity and skills |

## Prerequisites

- [Azure CLI](https://docs.microsoft.com/cli/azure/install-azure-cli)
- [Azure Developer CLI (azd)](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd)
- [Python 3.11+](https://www.python.org/downloads/)
- [Azure Functions Core Tools](https://docs.microsoft.com/azure/azure-functions/functions-run-local)
- An Azure subscription with access to Azure OpenAI

## Quick Start

### 1. Clone and Initialize

```bash
cd route-optimization-agents
azd auth login
```

### 2. Deploy to Azure

```bash
# Create a new environment
azd env new dev

# Set the location (choose a region that supports Azure OpenAI)
azd env set AZURE_LOCATION eastus2
azd env set AZURE_OPENAI_LOCATION eastus2

# Provision infrastructure and deploy code
azd up
```

### 3. Test the API

```bash
# Get the function URL
FUNCTION_URL=$(azd env get-values | grep AZURE_FUNCTION_URI | cut -d'=' -f2 | tr -d '"')

# Health check
curl $FUNCTION_URL/api/health

# Trigger route optimization
curl -X POST $FUNCTION_URL/api/optimize-routes \
  -H "Content-Type: application/json" \
  -d '{"driver_id": "D001", "reason": "called in sick"}'
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/health` | GET | Health check |
| `/api/optimize-routes` | POST | Trigger route optimization for a sick driver |
| `/api/drivers` | GET | Get all drivers and their status |
| `/api/routes/{driver_id}` | GET | Get route details for a specific driver |

### Optimize Routes Request

```json
{
  "driver_id": "D001",
  "reason": "called in sick"
}
```

### Optimize Routes Response

```json
{
  "status": "success",
  "sick_driver": {
    "id": "D001",
    "name": "John Smith",
    "reason": "called in sick"
  },
  "affected_deliveries": 15,
  "conversation": [
    {"agent": "RouteAnalyzer", "response": "..."},
    {"agent": "ScheduleOptimizer", "response": "..."},
    {"agent": "DriverAssigner", "response": "..."},
    {"agent": "Orchestrator", "response": "..."}
  ],
  "final_plan": "..."
}
```

## Local Development

### 1. Set up Python environment

```bash
cd src/functions
python -m venv .venv
.venv\Scripts\activate  # Windows
# source .venv/bin/activate  # Linux/Mac

pip install -r requirements.txt
```

### 2. Configure local settings

Update `src/functions/local.settings.json` with your Azure OpenAI endpoint:

```json
{
  "Values": {
    "AZURE_OPENAI_ENDPOINT": "https://your-resource.openai.azure.com/",
    "AZURE_OPENAI_DEPLOYMENT": "gpt-4o"
  }
}
```

### 3. Run locally

```bash
func start
```

## Project Structure

```
route-optimization-agents/
├── azure.yaml                    # azd configuration
├── infra/                        # Bicep infrastructure
│   ├── main.bicep                # Main orchestration
│   ├── main.parameters.json      # Parameter bindings
│   └── core/                     # Reusable modules
│       ├── ai/                   # AI services (OpenAI, AI Hub)
│       ├── host/                 # Azure Functions
│       ├── monitor/              # App Insights, Log Analytics
│       ├── security/             # RBAC role assignments
│       └── storage/              # Storage account
├── src/functions/                # Python Azure Functions
│   ├── function_app.py           # Main application code
│   ├── requirements.txt          # Python dependencies
│   ├── host.json                 # Functions host config
│   └── local.settings.json       # Local dev settings
└── hooks/                        # azd lifecycle hooks
    ├── postprovision.sh
    └── postprovision.ps1
```

## Azure Resources Provisioned

| Resource | Description |
|----------|-------------|
| Azure OpenAI | GPT-4o model deployment |
| AI Foundry Hub | AI project management hub |
| AI Foundry Project | Project for agent development |
| Azure Functions | Serverless API hosting (Consumption plan) |
| Application Insights | Monitoring and observability |
| Log Analytics | Log aggregation |
| Storage Account | Functions runtime storage |

## Clean Up

```bash
azd down
```

This will delete all Azure resources created by this project.

## Extending the Application

### Adding Real Data Sources

Replace the mock data in `function_app.py` with actual integrations:

```python
# Example: Connect to a database or API
def get_available_drivers(region: str = None) -> list[dict]:
    # Replace with actual database query or API call
    response = requests.get(f"{DRIVER_SERVICE_URL}/drivers?region={region}")
    return response.json()
```

### Adding More Agents

Add new agents by defining their instructions and including them in the workflow:

```python
CONSTRAINT_CHECKER_INSTRUCTIONS = """You are the Constraint Checker agent..."""

# Add to the workflow
constraint_check = run_agent(client, "ConstraintChecker", ...)
```

### Custom Termination Conditions

Modify the orchestrator to use custom termination logic based on your requirements.

## License

MIT
