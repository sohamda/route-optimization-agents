# Route Optimization Agents - Copilot Instructions

## Project Overview
This is a multi-agent route optimization application using Microsoft Agent Framework with Group Chat pattern, deployed to Azure via Azure Developer CLI (azd).

## Key Technologies
- **Python 3.11** - Primary language
- **Azure Functions** - Serverless API hosting
- **Azure OpenAI** - GPT-4o for agent reasoning
- **Azure AI Foundry** - AI project management
- **Bicep** - Infrastructure as Code
- **azd** - Azure Developer CLI for deployment

## Architecture
- **Group Chat Pattern**: Orchestrator coordinates RouteAnalyzer, ScheduleOptimizer, and DriverAssigner agents
- **Managed Identity**: Keyless authentication to Azure OpenAI
- **HTTP API**: RESTful endpoints for triggering optimization

## Code Conventions
- Use `async` functions for HTTP triggers
- Use `DefaultAzureCredential` for Azure authentication
- Agent instructions should be clear, structured prompts
- Mock data defined as module-level constants

## Deployment
- Use `azd up` for full deployment
- Use `azd deploy` for code-only deployment
- Use `azd provision` for infrastructure-only deployment

## Testing
- Health check: `GET /api/health`
- Trigger optimization: `POST /api/optimize-routes` with `{"driver_id": "D001", "reason": "..."}`
