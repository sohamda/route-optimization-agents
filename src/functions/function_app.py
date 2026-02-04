"""
Route Optimization Multi-Agent System
Uses Microsoft Agent Framework with Group Chat pattern to optimize delivery routes
when a driver becomes unavailable (e.g., calls in sick).
"""

import azure.functions as func
import json
import logging
import os
from typing import Any, cast

from azure.identity import DefaultAzureCredential
from agent_framework.azure import AzureOpenAIChatClient
from agent_framework import (
    ChatAgent,
    GroupChatBuilder,
    GroupChatState,
    AgentRunUpdateEvent,
    WorkflowOutputEvent,
    ChatMessage,
    Role,
)

# Initialize the Function App
app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# =============================================================================
# Mock Data and Tools - South Holland (Zuid-Holland) Operations
# =============================================================================

# Sample driver data - Dutch drivers operating in South Holland regions
# Regions: Rotterdam, Den Haag (The Hague), Leiden, Delft, Dordrecht
DRIVERS = {
    "D001": {"name": "Jan de Vries", "capacity": 20, "region": "Rotterdam", "status": "sick", "skills": ["fragile", "heavy"], "license_plate": "NL-AB-123"},
    "D002": {"name": "Pieter van den Berg", "capacity": 18, "region": "Rotterdam", "status": "available", "skills": ["fragile"], "license_plate": "NL-CD-456"},
    "D003": {"name": "Willem Jansen", "capacity": 22, "region": "Den Haag", "status": "available", "skills": ["heavy", "oversized"], "license_plate": "NL-EF-789"},
    "D004": {"name": "Bram Bakker", "capacity": 15, "region": "Leiden", "status": "available", "skills": ["fragile", "express"], "license_plate": "NL-GH-012"},
    "D005": {"name": "Kees Visser", "capacity": 25, "region": "Rotterdam", "status": "on_route", "skills": ["heavy"], "license_plate": "NL-IJ-345"},
    "D006": {"name": "Hendrik Smit", "capacity": 20, "region": "Delft", "status": "available", "skills": ["fragile", "heavy"], "license_plate": "NL-KL-678"},
    "D007": {"name": "Thomas de Groot", "capacity": 18, "region": "Dordrecht", "status": "available", "skills": ["oversized", "heavy"], "license_plate": "NL-MN-901"},
}

# Sample route/delivery data - Deliveries across South Holland
ROUTES = {
    "D001": {
        "driver_id": "D001",
        "driver_name": "Jan de Vries",
        "total_deliveries": 15,
        "estimated_hours": 8,
        "regions": ["Rotterdam", "Den Haag"],
        "deliveries": [
            {"id": "DEL001", "address": "Coolsingel 42", "city": "Rotterdam", "postal_code": "3011 AD", "region": "Rotterdam", "priority": "high", "type": "fragile", "time_window": "09:00-12:00"},
            {"id": "DEL002", "address": "Witte de Withstraat 78", "city": "Rotterdam", "postal_code": "3012 BR", "region": "Rotterdam", "priority": "normal", "type": "standard", "time_window": "10:00-14:00"},
            {"id": "DEL003", "address": "Kralingse Plaslaan 15", "city": "Rotterdam", "postal_code": "3062 DA", "region": "Rotterdam", "priority": "high", "type": "heavy", "time_window": "08:00-11:00"},
            {"id": "DEL004", "address": "Binnenhof 8", "city": "Den Haag", "postal_code": "2513 AA", "region": "Den Haag", "priority": "normal", "type": "standard", "time_window": "12:00-16:00"},
            {"id": "DEL005", "address": "Laan van Meerdervoort 256", "city": "Den Haag", "postal_code": "2563 AL", "region": "Den Haag", "priority": "express", "type": "fragile", "time_window": "09:00-10:00"},
            {"id": "DEL006", "address": "Meent 112", "city": "Rotterdam", "postal_code": "3011 JR", "region": "Rotterdam", "priority": "normal", "type": "standard", "time_window": "11:00-15:00"},
            {"id": "DEL007", "address": "Noordeinde 68", "city": "Den Haag", "postal_code": "2514 GL", "region": "Den Haag", "priority": "high", "type": "heavy", "time_window": "13:00-17:00"},
            {"id": "DEL008", "address": "Mauritsweg 33", "city": "Rotterdam", "postal_code": "3012 JT", "region": "Rotterdam", "priority": "normal", "type": "standard", "time_window": "14:00-18:00"},
            {"id": "DEL009", "address": "Schiedamseweg 95", "city": "Rotterdam", "postal_code": "3026 AD", "region": "Rotterdam", "priority": "normal", "type": "fragile", "time_window": "10:00-14:00"},
            {"id": "DEL010", "address": "Spui 175", "city": "Den Haag", "postal_code": "2511 BM", "region": "Den Haag", "priority": "express", "type": "standard", "time_window": "08:00-09:00"},
            {"id": "DEL011", "address": "Nieuwe Binnenweg 45", "city": "Rotterdam", "postal_code": "3014 GD", "region": "Rotterdam", "priority": "normal", "type": "standard", "time_window": "15:00-18:00"},
            {"id": "DEL012", "address": "Hofweg 12", "city": "Den Haag", "postal_code": "2511 AH", "region": "Den Haag", "priority": "high", "type": "oversized", "time_window": "09:00-13:00"},
            {"id": "DEL013", "address": "Weena 455", "city": "Rotterdam", "postal_code": "3013 AL", "region": "Rotterdam", "priority": "normal", "type": "standard", "time_window": "11:00-15:00"},
            {"id": "DEL014", "address": "Bergweg 180", "city": "Rotterdam", "postal_code": "3037 GG", "region": "Rotterdam", "priority": "normal", "type": "fragile", "time_window": "12:00-16:00"},
            {"id": "DEL015", "address": "Stationsweg 28", "city": "Den Haag", "postal_code": "2515 BP", "region": "Den Haag", "priority": "high", "type": "heavy", "time_window": "10:00-14:00"},
        ]
    }
}


def get_route_details(driver_id: str) -> dict:
    """Get current route details for a driver."""
    if driver_id in ROUTES:
        return ROUTES[driver_id]
    return {"error": f"No route found for driver {driver_id}"}


def get_available_drivers(region: str = None) -> list[dict]:
    """Get list of available drivers, optionally filtered by region."""
    available = []
    for driver_id, driver in DRIVERS.items():
        if driver["status"] == "available":
            if region is None or driver["region"] == region:
                available.append({
                    "id": driver_id,
                    "name": driver["name"],
                    "capacity": driver["capacity"],
                    "region": driver["region"],
                    "skills": driver["skills"]
                })
    return available


def get_driver_current_load(driver_id: str) -> dict:
    """Get the current delivery load for a driver."""
    if driver_id in ROUTES:
        route = ROUTES[driver_id]
        return {
            "driver_id": driver_id,
            "current_deliveries": route["total_deliveries"],
            "capacity": DRIVERS[driver_id]["capacity"],
            "available_capacity": DRIVERS[driver_id]["capacity"] - route["total_deliveries"]
        }
    return {
        "driver_id": driver_id,
        "current_deliveries": 0,
        "capacity": DRIVERS.get(driver_id, {}).get("capacity", 0),
        "available_capacity": DRIVERS.get(driver_id, {}).get("capacity", 0)
    }


def calculate_route_optimization(deliveries: list, available_drivers: list) -> dict:
    """Mock route optimization calculation."""
    # Simple distribution algorithm (in real scenario, would use actual route optimization)
    assignments = []
    deliveries_per_driver = len(deliveries) // len(available_drivers) if available_drivers else 0
    
    for i, driver in enumerate(available_drivers):
        start_idx = i * deliveries_per_driver
        end_idx = start_idx + deliveries_per_driver if i < len(available_drivers) - 1 else len(deliveries)
        assigned_deliveries = deliveries[start_idx:end_idx]
        
        assignments.append({
            "driver_id": driver["id"],
            "driver_name": driver["name"],
            "assigned_deliveries": [d["id"] for d in assigned_deliveries],
            "delivery_count": len(assigned_deliveries),
            "estimated_additional_hours": len(assigned_deliveries) * 0.5
        })
    
    return {
        "optimization_result": "success",
        "total_deliveries_reassigned": len(deliveries),
        "drivers_assigned": len(assignments),
        "assignments": assignments
    }


# =============================================================================
# Agent Definitions
# =============================================================================

ROUTE_ANALYZER_INSTRUCTIONS = """You are the Route Analyzer agent. Your role is to:
1. Analyze the affected routes when a driver becomes unavailable
2. Identify all deliveries that need to be reassigned
3. Categorize deliveries by priority (express, high, normal)
4. Identify any time-sensitive deliveries at risk
5. Provide a clear summary of the impact

When analyzing routes, consider:
- Total number of affected deliveries
- Priority levels of deliveries
- Time windows that may be missed
- Special handling requirements (fragile, heavy, oversized)
- Geographic regions affected

Always provide structured analysis with clear recommendations."""

SCHEDULE_OPTIMIZER_INSTRUCTIONS = """You are the Schedule Optimizer agent. Your role is to:
1. Review the route analysis and available drivers
2. Create an optimal redistribution plan for deliveries
3. Consider time windows and delivery priorities
4. Minimize delays and maximize efficiency
5. Balance workload across available drivers

When optimizing schedules, consider:
- Driver capacity and current load
- Geographic proximity (prefer drivers in same region)
- Time window constraints
- Priority deliveries should be assigned first
- Driver skills matching delivery requirements

Provide a detailed redistribution plan with estimated impact on delivery times."""

DRIVER_ASSIGNER_INSTRUCTIONS = """You are the Driver Assigner agent. Your role is to:
1. Match available drivers to the optimized delivery assignments
2. Verify driver capacity and skills match requirements
3. Confirm final driver assignments
4. Identify any unassigned deliveries that need escalation
5. Provide the final assignment plan

When assigning drivers, verify:
- Driver has sufficient remaining capacity
- Driver skills match delivery requirements (fragile, heavy, oversized)
- Driver region aligns with delivery locations
- Driver is currently available (not on_route or sick)

Produce a final, actionable assignment list ready for dispatch."""

ORCHESTRATOR_INSTRUCTIONS = """You are the Orchestrator coordinating a route optimization workflow.
A driver has become unavailable and deliveries need to be reassigned.

Coordinate the conversation in this order:
1. First, ask RouteAnalyzer to analyze the affected routes and deliveries
2. Then, ask ScheduleOptimizer to create a redistribution plan
3. Finally, ask DriverAssigner to confirm final driver assignments
4. Once all agents have contributed, synthesize a final optimization plan

After receiving input from all three agents, provide a FINAL PLAN summary that includes:
- Summary of affected deliveries
- Optimized redistribution strategy  
- Final driver assignments
- Any deliveries that couldn't be reassigned

End your final summary with "OPTIMIZATION COMPLETE" to signal the workflow is done."""


def create_chat_client() -> AzureOpenAIChatClient:
    """Create Azure OpenAI chat client with managed identity authentication."""
    credential = DefaultAzureCredential()
    
    return AzureOpenAIChatClient(
        credential=credential,
        endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
        deployment_name=os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o"),
        api_version="2024-08-01-preview"
    )


def create_agents(chat_client: AzureOpenAIChatClient, tools_context: str) -> tuple:
    """Create all agents for the group chat."""
    
    # Create Route Analyzer agent
    route_analyzer = ChatAgent(
        name="RouteAnalyzer",
        description="Analyzes affected routes and identifies deliveries that need reassignment.",
        instructions=f"{ROUTE_ANALYZER_INSTRUCTIONS}\n\nAvailable Data:\n{tools_context}",
        chat_client=chat_client,
    )
    
    # Create Schedule Optimizer agent
    schedule_optimizer = ChatAgent(
        name="ScheduleOptimizer",
        description="Creates optimal redistribution plans for deliveries.",
        instructions=f"{SCHEDULE_OPTIMIZER_INSTRUCTIONS}\n\nAvailable Data:\n{tools_context}",
        chat_client=chat_client,
    )
    
    # Create Driver Assigner agent
    driver_assigner = ChatAgent(
        name="DriverAssigner",
        description="Matches available drivers to delivery assignments and confirms final plan.",
        instructions=f"{DRIVER_ASSIGNER_INSTRUCTIONS}\n\nAvailable Data:\n{tools_context}",
        chat_client=chat_client,
    )
    
    # Create Orchestrator agent for intelligent speaker selection
    orchestrator = ChatAgent(
        name="Orchestrator",
        description="Coordinates multi-agent collaboration for route optimization",
        instructions=f"""{ORCHESTRATOR_INSTRUCTIONS}

Available Data:
{tools_context}

Guidelines for speaker selection:
- Start with RouteAnalyzer to analyze the affected deliveries
- Then have ScheduleOptimizer create a redistribution plan
- Then have DriverAssigner confirm final assignments
- Allow agents to refine their contributions if needed
- End the conversation when you have a complete, actionable plan
""",
        chat_client=chat_client,
    )
    
    return route_analyzer, schedule_optimizer, driver_assigner, orchestrator


def smart_speaker_selector(state: GroupChatState) -> str:
    """
    Intelligent speaker selection based on conversation state.
    Implements the workflow: RouteAnalyzer → ScheduleOptimizer → DriverAssigner
    with optional refinement rounds.
    """
    conversation = state.conversation
    participant_names = list(state.participants.keys())
    
    # If no messages yet, start with RouteAnalyzer
    if not conversation:
        return "RouteAnalyzer"
    
    # Get the last message
    last_message = conversation[-1]
    last_author = getattr(last_message, "author_name", None)
    last_text = getattr(last_message, "text", "").lower()
    
    # Track who has spoken
    speakers = [getattr(msg, "author_name", None) for msg in conversation if hasattr(msg, "author_name")]
    
    # Workflow logic
    if "RouteAnalyzer" not in speakers:
        return "RouteAnalyzer"
    elif "ScheduleOptimizer" not in speakers:
        return "ScheduleOptimizer"
    elif "DriverAssigner" not in speakers:
        return "DriverAssigner"
    else:
        # All agents have spoken - check if refinement is needed
        if "clarification" in last_text or "need more" in last_text or "revise" in last_text:
            # Allow refinement based on who requested it
            if last_author == "ScheduleOptimizer":
                return "RouteAnalyzer"
            elif last_author == "DriverAssigner":
                return "ScheduleOptimizer"
        
        # Default: cycle through for final refinement or end
        return participant_names[state.current_round % len(participant_names)]


def termination_condition(messages: list) -> bool:
    """
    Determine when to end the group chat.
    Ends when:
    - "OPTIMIZATION COMPLETE" appears in any message
    - Maximum of 8 agent messages reached
    """
    assistant_messages = [msg for msg in messages if getattr(msg, "role", None) == Role.ASSISTANT]
    
    # Check for completion signal
    for msg in messages:
        text = getattr(msg, "text", "")
        if "OPTIMIZATION COMPLETE" in text:
            return True
    
    # Hard limit on iterations
    return len(assistant_messages) >= 8


async def run_group_chat_workflow(sick_driver_id: str, reason: str) -> dict:
    """
    Run the Group Chat workflow for route optimization using Microsoft Agent Framework.
    
    This implements the proper Group Chat pattern where:
    1. Orchestrator coordinates speaker selection
    2. All agents see the full conversation history (context synchronization)
    3. Agents can iteratively refine their contributions
    4. Workflow terminates when optimization is complete
    """
    chat_client = create_chat_client()
    
    # Gather context data
    route_details = get_route_details(sick_driver_id)
    available_drivers = get_available_drivers()
    driver_loads = {d["id"]: get_driver_current_load(d["id"]) for d in available_drivers}
    
    tools_context = f"""
Route Details for Sick Driver:
{json.dumps(route_details, indent=2)}

Available Drivers:
{json.dumps(available_drivers, indent=2)}

Driver Current Loads:
{json.dumps(driver_loads, indent=2)}
"""
    
    # Create agents
    route_analyzer, schedule_optimizer, driver_assigner, orchestrator = create_agents(
        chat_client, tools_context
    )
    
    # Build the group chat workflow with agent-based orchestrator
    workflow = (
        GroupChatBuilder()
        .with_orchestrator(agent=orchestrator)
        .participants([route_analyzer, schedule_optimizer, driver_assigner])
        .with_termination_condition(termination_condition)
        .build()
    )
    
    # Prepare the initial task
    initial_task = f"""
Driver {DRIVERS.get(sick_driver_id, {}).get('name', sick_driver_id)} (ID: {sick_driver_id}) has {reason}.
They have {route_details.get('total_deliveries', 0)} scheduled deliveries that need to be reassigned.
Please coordinate with the team to optimize the route redistribution.
"""
    
    logger.info(f"Starting Group Chat workflow for driver {sick_driver_id}")
    
    # Run the workflow and collect events
    conversation_history = []
    final_conversation: list[ChatMessage] = []
    last_executor_id: str | None = None
    current_response = ""
    
    async for event in workflow.run_stream(initial_task):
        if isinstance(event, AgentRunUpdateEvent):
            # Track streaming agent updates
            eid = event.executor_id
            if eid != last_executor_id:
                if last_executor_id is not None and current_response:
                    conversation_history.append({
                        "agent": last_executor_id,
                        "response": current_response
                    })
                current_response = ""
                last_executor_id = eid
                logger.info(f"Agent speaking: {eid}")
            current_response += str(event.data) if event.data else ""
        elif isinstance(event, WorkflowOutputEvent):
            # Workflow completed
            final_conversation = cast(list[ChatMessage], event.data)
    
    # Add the last response
    if last_executor_id and current_response:
        conversation_history.append({
            "agent": last_executor_id,
            "response": current_response
        })
    
    # Extract final plan from conversation
    final_plan = ""
    for msg in reversed(final_conversation):
        text = getattr(msg, "text", "")
        if "OPTIMIZATION COMPLETE" in text:
            final_plan = text
            break
    
    if not final_plan and final_conversation:
        final_plan = getattr(final_conversation[-1], "text", "")
    
    logger.info("Group Chat workflow completed")
    
    return {
        "status": "success",
        "sick_driver": {
            "id": sick_driver_id,
            "name": DRIVERS.get(sick_driver_id, {}).get("name", "Unknown"),
            "reason": reason
        },
        "affected_deliveries": route_details.get("total_deliveries", 0),
        "conversation": conversation_history,
        "final_plan": final_plan,
        "total_agent_turns": len(conversation_history)
    }


# =============================================================================
# HTTP Endpoints
# =============================================================================

@app.route(route="optimize-routes", methods=["POST"])
async def optimize_routes(req: func.HttpRequest) -> func.HttpResponse:
    """
    HTTP endpoint for route optimization when a driver becomes unavailable.
    
    Request body:
    {
        "driver_id": "D001",
        "reason": "called in sick"
    }
    
    Response:
    {
        "status": "success",
        "sick_driver": {...},
        "affected_deliveries": 15,
        "conversation": [...],
        "final_plan": "...",
        "total_agent_turns": 4
    }
    """
    logger.info("Route optimization request received")
    
    try:
        req_body = req.get_json()
    except ValueError:
        return func.HttpResponse(
            json.dumps({"error": "Invalid JSON in request body"}),
            status_code=400,
            mimetype="application/json"
        )
    
    driver_id = req_body.get("driver_id", "D001")
    reason = req_body.get("reason", "called in sick")
    
    # Validate driver exists
    if driver_id not in DRIVERS:
        return func.HttpResponse(
            json.dumps({"error": f"Driver {driver_id} not found"}),
            status_code=404,
            mimetype="application/json"
        )
    
    try:
        result = await run_group_chat_workflow(driver_id, reason)
        return func.HttpResponse(
            json.dumps(result, indent=2),
            status_code=200,
            mimetype="application/json"
        )
    except Exception as e:
        logger.error(f"Error in route optimization: {str(e)}")
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json"
        )


@app.route(route="drivers", methods=["GET"])
async def get_drivers(req: func.HttpRequest) -> func.HttpResponse:
    """Get all drivers and their status."""
    region = req.params.get("region")
    
    if region:
        drivers = {k: v for k, v in DRIVERS.items() if v["region"] == region}
    else:
        drivers = DRIVERS
    
    return func.HttpResponse(
        json.dumps(drivers, indent=2),
        status_code=200,
        mimetype="application/json"
    )


@app.route(route="routes/{driver_id}", methods=["GET"])
async def get_route(req: func.HttpRequest) -> func.HttpResponse:
    """Get route details for a specific driver."""
    driver_id = req.route_params.get("driver_id")
    
    route = get_route_details(driver_id)
    
    if "error" in route:
        return func.HttpResponse(
            json.dumps(route),
            status_code=404,
            mimetype="application/json"
        )
    
    return func.HttpResponse(
        json.dumps(route, indent=2),
        status_code=200,
        mimetype="application/json"
    )


@app.route(route="health", methods=["GET"])
async def health_check(req: func.HttpRequest) -> func.HttpResponse:
    """Health check endpoint."""
    return func.HttpResponse(
        json.dumps({"status": "healthy", "service": "route-optimization-agents"}),
        status_code=200,
        mimetype="application/json"
    )
