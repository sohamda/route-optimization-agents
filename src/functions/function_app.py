"""
Route Optimization Multi-Agent System
Uses Microsoft Agent Framework with Group Chat pattern to optimize delivery routes
when a driver becomes unavailable (e.g., calls in sick).

Designed for stateless invocation from M365 Copilot Agent with conversation history support.
"""

import azure.functions as func
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, cast, Optional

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
# Tool Definitions for Each Agent
# =============================================================================

# RouteAnalyzer MCP Tools - for fetching impacted deliveries and potential replacements
ROUTE_ANALYZER_MCP_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_impacted_deliveries",
            "description": "Send sick driver information to MCP server to retrieve all impacted deliveries that need reassignment. Returns delivery details including addresses, priorities, time windows, and special requirements.",
            "parameters": {
                "type": "object",
                "properties": {
                    "driver_name": {
                        "type": "string",
                        "description": "Full name of the sick/unavailable driver"
                    },
                    "driver_id": {
                        "type": "string",
                        "description": "Optional driver ID if known"
                    },
                    "reason": {
                        "type": "string",
                        "description": "Reason for unavailability (e.g., 'sick', 'emergency')"
                    }
                },
                "required": ["driver_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_potential_replacement_drivers",
            "description": "Query MCP server for potential replacement drivers based on the impacted deliveries. Returns available drivers with their capacity, skills, current load, and region compatibility.",
            "parameters": {
                "type": "object",
                "properties": {
                    "impacted_regions": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of regions where deliveries are impacted (e.g., ['Rotterdam', 'Den Haag'])"
                    },
                    "required_skills": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of required skills for deliveries (e.g., ['fragile', 'heavy'])"
                    },
                    "min_capacity_needed": {
                        "type": "integer",
                        "description": "Minimum total capacity needed across all replacement drivers"
                    }
                },
                "required": ["impacted_regions"]
            }
        }
    }
]

# ScheduleOptimizer API Tools - for getting optimized route suggestions
SCHEDULE_OPTIMIZER_API_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_optimized_route_assignments",
            "description": "Call the route optimization API to get optimized driver-delivery assignments. The API considers travel time, driver capacity, time windows, and delivery priorities to suggest optimal assignments.",
            "parameters": {
                "type": "object",
                "properties": {
                    "impacted_deliveries": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "delivery_id": {"type": "string"},
                                "region": {"type": "string"},
                                "priority": {"type": "string"},
                                "time_window": {"type": "string"},
                                "type": {"type": "string"}
                            }
                        },
                        "description": "List of deliveries that need to be reassigned"
                    },
                    "available_drivers": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "driver_id": {"type": "string"},
                                "name": {"type": "string"},
                                "available_capacity": {"type": "integer"},
                                "region": {"type": "string"},
                                "skills": {"type": "array", "items": {"type": "string"}}
                            }
                        },
                        "description": "List of available drivers for assignment"
                    },
                    "optimization_preference": {
                        "type": "string",
                        "enum": ["minimize_delay", "balance_load", "minimize_travel"],
                        "description": "Optimization strategy preference"
                    }
                },
                "required": ["impacted_deliveries", "available_drivers"]
            }
        }
    }
]

# DriverAssigner has no tools - it reasons over the outputs from other agents
DRIVER_ASSIGNER_TOOLS = []  # Pure reasoning agent


def format_conversation_history(conversation_history: list[dict]) -> str:
    """
    Format conversation history from OpenAI chat format into a readable summary.
    
    Args:
        conversation_history: List of {"role": str, "content": str} messages
        
    Returns:
        Formatted string summarizing the prior conversation
    """
    if not conversation_history:
        return ""
    
    formatted_lines = ["=== Previous Conversation Context ==="]
    for msg in conversation_history:
        role = msg.get("role", "unknown").capitalize()
        content = msg.get("content", "")
        # Truncate very long messages for context injection
        if len(content) > 500:
            content = content[:500] + "...[truncated]"
        formatted_lines.append(f"{role}: {content}")
    formatted_lines.append("=== End Previous Context ===")
    
    return "\n".join(formatted_lines)


def extract_prior_suggestions(conversation_history: list[dict]) -> list[str]:
    """
    Extract any previous optimization suggestions from conversation history.
    Used to help agents avoid repeating rejected suggestions.
    
    Args:
        conversation_history: List of {"role": str, "content": str} messages
        
    Returns:
        List of identified prior suggestions
    """
    suggestions = []
    keywords = ["suggest", "recommend", "assign", "reassign", "proposed", "plan"]
    
    for msg in conversation_history:
        if msg.get("role") == "assistant":
            content = msg.get("content", "").lower()
            if any(kw in content for kw in keywords):
                suggestions.append(msg.get("content", ""))
    
    return suggestions


# =============================================================================
# Agent Definitions
# =============================================================================

ROUTE_ANALYZER_INSTRUCTIONS = """You are the Route Analyzer agent. Your PRIMARY responsibility is to:
1. Call get_impacted_deliveries with the sick driver's information to fetch all affected deliveries
2. Call get_potential_replacement_drivers to get a list of available drivers who can take over
3. Summarize the impact and potential replacement options

Your MCP Tools:
- get_impacted_deliveries: Send sick driver info → returns all deliveries that need reassignment
- get_potential_replacement_drivers: Query for available replacement drivers based on regions/skills

Your output MUST include:
1. **Impacted Deliveries Summary**:
   - Total count of affected deliveries
   - Breakdown by priority (express, high, normal)
   - Breakdown by region
   - Special requirements (fragile, heavy, oversized)
   - Time-critical deliveries at risk

2. **Potential Replacement Drivers**:
   - List of available drivers with their:
     - Name and ID
     - Available capacity
     - Region coverage
     - Relevant skills
   - Initial compatibility assessment

IMPORTANT: If conversation history is provided:
- Check if situation has changed since last analysis
- Note any new constraints or user preferences
- Highlight differences from previous analysis

Provide structured output that ScheduleOptimizer can use for optimization."""

SCHEDULE_OPTIMIZER_INSTRUCTIONS = """You are the Schedule Optimizer agent. Your PRIMARY responsibility is to:
1. Take the impacted deliveries and available drivers from RouteAnalyzer's output
2. Call get_optimized_route_assignments API to get algorithmically optimized suggestions
3. Present the optimization results with trade-off analysis

Your API Tool:
- get_optimized_route_assignments: Calls optimization API with deliveries + drivers → returns optimal assignments

When calling get_optimized_route_assignments:
- Extract impacted_deliveries from RouteAnalyzer's output (delivery_id, region, priority, time_window, type)
- Extract available_drivers from RouteAnalyzer's output (driver_id, name, available_capacity, region, skills)
- Choose optimization_preference based on context:
  - "minimize_delay" for time-critical situations
  - "balance_load" for fair distribution
  - "minimize_travel" for efficiency

Your output MUST include:
1. **Optimization Results**:
   - Suggested driver-delivery assignments from the API
   - Estimated delivery time impacts
   - Workload distribution analysis

2. **Trade-off Analysis**:
   - Benefits of the suggested plan
   - Potential risks or concerns
   - Alternative approaches if applicable

IMPORTANT: If conversation history includes previous optimization attempts:
- Note what was rejected and why
- Explain how this optimization differs
- Consider trying a different optimization_preference if previous was rejected

Provide clear recommendations for DriverAssigner to make final decisions."""

DRIVER_ASSIGNER_INSTRUCTIONS = """You are the Driver Assigner agent. Your PRIMARY responsibility is to:
1. Review RouteAnalyzer's impact analysis and potential replacements
2. Review ScheduleOptimizer's optimization suggestions
3. Consider the full conversation history and any user feedback
4. Make the FINAL DECISION on driver assignments using your reasoning

You have NO tools - you are a REASONING agent that synthesizes information.

Your reasoning process MUST:
1. **Validate Optimization Suggestions**:
   - Do the suggested assignments make sense?
   - Are there any conflicts or issues?
   - Do assignments respect driver capacities and skills?

2. **Consider Conversation History**:
   - Were any drivers explicitly rejected before? Avoid them.
   - Were there specific user preferences stated? Honor them.
   - What feedback was given on previous plans? Address it.

3. **Apply Business Logic**:
   - Express/high priority deliveries must be assigned first
   - Time-critical deliveries need capable drivers
   - Geographic efficiency matters
   - Driver workload should be balanced

4. **Produce Final Assignment**:
   - Clear list: Driver → Assigned Deliveries
   - Reasoning for each assignment
   - Any unassigned deliveries and escalation plan
   - Confidence level in the solution

IMPORTANT: Your output is the FINAL SOLUTION. Be decisive and provide actionable assignments.
If you see issues with the optimization, state them clearly so Orchestrator can request re-iteration."""

ORCHESTRATOR_INSTRUCTIONS = """You are the Orchestrator coordinating a route optimization workflow.
A driver has become unavailable and deliveries need to be reassigned.

Workflow Sequence:
1. **RouteAnalyzer** → Calls MCP server to get impacted deliveries + potential replacement drivers
2. **ScheduleOptimizer** → Calls optimization API to get optimal assignment suggestions
3. **DriverAssigner** → Reasons over all data + history to produce final assignments
4. **You (Orchestrator)** → Review the final plan and decide: ACCEPT or RE-ITERATE

Your Decision Criteria for Re-iteration:
- Are there unassigned critical deliveries? → RE-ITERATE
- Does the plan have obvious issues? → RE-ITERATE
- Was a hard constraint violated? → RE-ITERATE
- Does the plan look reasonable and complete? → ACCEPT

If RE-ITERATING:
- Clearly state what needs to be fixed
- Direct specific agents to redo their analysis with new constraints
- Maximum 2 re-iterations before accepting best available plan

IMPORTANT - History-Aware Reasoning:
- If previous conversation context is provided, carefully review prior suggestions
- Consider why previous suggestions may have been rejected or need refinement
- Build upon successful aspects of prior plans while addressing concerns

When ACCEPTING, provide a FINAL PLAN summary:
- Summary of affected deliveries
- Final driver assignments with reasoning
- Any deliveries that couldn't be reassigned and escalation path
- If follow-up: How this plan addresses previous feedback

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


def create_agents(
    chat_client: AzureOpenAIChatClient, 
    tools_context: str,
    conversation_history_context: str = "",
    is_follow_up: bool = False
) -> tuple:
    """
    Create all agents for the group chat with their specialized tools.
    
    Args:
        chat_client: Azure OpenAI client
        tools_context: Context about the current situation (driver, deliveries)
        conversation_history_context: Formatted previous conversation (if any)
        is_follow_up: Whether this is a follow-up to a previous request
    """
    
    # Build context sections
    history_section = ""
    if conversation_history_context:
        history_section = f"\n\n{conversation_history_context}\n\nThis is a FOLLOW-UP request. Consider the previous conversation when making recommendations."
    
    # Create Route Analyzer agent with MCP tools for fetching impacted data
    route_analyzer = ChatAgent(
        name="RouteAnalyzer",
        description="Calls MCP server to fetch impacted deliveries and potential replacement drivers.",
        instructions=f"{ROUTE_ANALYZER_INSTRUCTIONS}\n\nCurrent Context:\n{tools_context}{history_section}",
        chat_client=chat_client,
        tools=ROUTE_ANALYZER_MCP_TOOLS,
    )
    
    # Create Schedule Optimizer agent with optimization API tools
    schedule_optimizer = ChatAgent(
        name="ScheduleOptimizer",
        description="Calls optimization API to get optimal driver-delivery assignment suggestions.",
        instructions=f"{SCHEDULE_OPTIMIZER_INSTRUCTIONS}\n\nCurrent Context:\n{tools_context}{history_section}",
        chat_client=chat_client,
        tools=SCHEDULE_OPTIMIZER_API_TOOLS,
    )
    
    # Create Driver Assigner agent - pure reasoning, no tools
    driver_assigner = ChatAgent(
        name="DriverAssigner",
        description="Reasons over all agent outputs and conversation history to produce final driver assignments.",
        instructions=f"{DRIVER_ASSIGNER_INSTRUCTIONS}\n\nCurrent Context:\n{tools_context}{history_section}",
        chat_client=chat_client,
        # No tools - this is a reasoning agent
    )
    
    # Create Orchestrator agent with re-iteration capability
    follow_up_guidance = ""
    if is_follow_up:
        follow_up_guidance = """

SPECIAL INSTRUCTIONS FOR FOLLOW-UP REQUEST:
This is a continuation of a previous conversation. You MUST:
1. Review the previous conversation context carefully
2. Identify what was suggested before and any feedback received
3. Adjust the optimization approach based on that feedback
4. Explicitly state how this plan addresses previous concerns
"""
    
    orchestrator = ChatAgent(
        name="Orchestrator",
        description="Coordinates workflow and decides whether to accept the plan or request re-iteration.",
        instructions=f"""{ORCHESTRATOR_INSTRUCTIONS}

Current Context:
{tools_context}{history_section}{follow_up_guidance}

Workflow Control:
- Start with RouteAnalyzer to fetch impacted data from MCP server
- Then have ScheduleOptimizer call optimization API
- Then have DriverAssigner reason over everything and produce final assignments
- Review the final plan: ACCEPT if good, or request RE-ITERATION with specific guidance
- Maximum 2 re-iterations before accepting best available plan
""",
        chat_client=chat_client,
        # Orchestrator has no tools - coordinates and decides
    )
    
    return route_analyzer, schedule_optimizer, driver_assigner, orchestrator


def smart_speaker_selector(state: GroupChatState) -> str:
    """
    Intelligent speaker selection based on conversation state.
    Implements the workflow: RouteAnalyzer → ScheduleOptimizer → DriverAssigner → Orchestrator
    with re-iteration support when Orchestrator requests it.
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
    
    # Track recent speakers (for current iteration)
    speakers = [getattr(msg, "author_name", None) for msg in conversation if hasattr(msg, "author_name")]
    
    # Check if Orchestrator requested re-iteration
    if last_author == "Orchestrator" and "re-iterate" in last_text:
        # Start new iteration with RouteAnalyzer
        return "RouteAnalyzer"
    
    # Standard workflow logic
    # Count how many times each agent has spoken (for re-iteration tracking)
    route_analyzer_count = speakers.count("RouteAnalyzer")
    schedule_optimizer_count = speakers.count("ScheduleOptimizer")
    driver_assigner_count = speakers.count("DriverAssigner")
    orchestrator_count = speakers.count("Orchestrator")
    
    # Determine current iteration number (based on RouteAnalyzer calls)
    current_iteration = route_analyzer_count
    
    # Within current iteration, follow the sequence
    if schedule_optimizer_count < route_analyzer_count:
        return "ScheduleOptimizer"
    elif driver_assigner_count < schedule_optimizer_count:
        return "DriverAssigner"
    elif orchestrator_count < driver_assigner_count:
        # DriverAssigner just spoke, now Orchestrator reviews
        return "Orchestrator"
    else:
        # Orchestrator has reviewed - they should decide to re-iterate or complete
        # Default: let orchestrator speak again if needed
        return "Orchestrator"


def termination_condition(messages: list) -> bool:
    """
    Determine when to end the group chat.
    Ends when:
    - "OPTIMIZATION COMPLETE" appears in any message
    - Maximum of 12 agent messages reached (allows for 2 re-iterations)
    """
    assistant_messages = [msg for msg in messages if getattr(msg, "role", None) == Role.ASSISTANT]
    
    # Check for completion signal
    for msg in messages:
        text = getattr(msg, "text", "")
        if "OPTIMIZATION COMPLETE" in text:
            return True
    
    # Hard limit on iterations (3 full cycles max: 4 agents x 3 iterations = 12)
    return len(assistant_messages) >= 12


async def run_group_chat_workflow(
    driver_name: str, 
    reason: str,
    conversation_history: Optional[list[dict]] = None
) -> dict:
    """
    Run the Group Chat workflow for route optimization using Microsoft Agent Framework.
    
    This implements the proper Group Chat pattern where:
    1. Orchestrator coordinates speaker selection
    2. All agents see the full conversation history (context synchronization)
    3. Agents can iteratively refine their contributions
    4. Workflow terminates when optimization is complete
    
    Args:
        driver_name: Name of the unavailable driver (from M365 Copilot)
        reason: Reason for unavailability
        conversation_history: Optional list of prior messages in OpenAI format
                            [{"role": "user"|"assistant", "content": str}]
    
    Returns:
        Structured optimization result with reasoning
    """
    chat_client = create_chat_client()
    conversation_history = conversation_history or []
    is_follow_up = len(conversation_history) > 0
    
    # Format conversation history for context injection
    history_context = format_conversation_history(conversation_history)
    prior_suggestions = extract_prior_suggestions(conversation_history)
    
    # Build context for agents with their specific tool instructions
    tools_context = f"""
Driver Information:
- Driver Name: {driver_name}
- Reason for unavailability: {reason}
- Request Type: {'Follow-up request' if is_follow_up else 'New request'}

Agent Workflow:
1. RouteAnalyzer: Call MCP tools (get_impacted_deliveries, get_potential_replacement_drivers) to fetch data
2. ScheduleOptimizer: Call optimization API (get_optimized_route_assignments) for optimal suggestions
3. DriverAssigner: Reason over all outputs and conversation history to produce final assignments
4. Orchestrator: Review the final plan and decide to ACCEPT or request RE-ITERATION
"""
    
    if prior_suggestions:
        tools_context += f"\n\nPrevious Suggestions to Consider:\n"
        for i, suggestion in enumerate(prior_suggestions, 1):
            tools_context += f"{i}. {suggestion[:200]}...\n" if len(suggestion) > 200 else f"{i}. {suggestion}\n"
    
    # Create agents with history awareness
    route_analyzer, schedule_optimizer, driver_assigner, orchestrator = create_agents(
        chat_client, 
        tools_context,
        conversation_history_context=history_context,
        is_follow_up=is_follow_up
    )
    
    # Build the group chat workflow with agent-based orchestrator
    workflow = (
        GroupChatBuilder()
        .with_orchestrator(agent=orchestrator)
        .participants([route_analyzer, schedule_optimizer, driver_assigner])
        .with_termination_condition(termination_condition)
        .build()
    )
    
    # Prepare the initial task with history context
    history_note = ""
    if is_follow_up:
        history_note = "\n\nThis is a follow-up to a previous conversation. Please review the conversation history and adjust your recommendations accordingly."
    
    initial_task = f"""
Driver {driver_name} has {reason}.

Workflow:
1. RouteAnalyzer: Fetch impacted deliveries and potential replacement drivers from MCP server
2. ScheduleOptimizer: Get optimized assignment suggestions from the optimization API
3. DriverAssigner: Reason over all data and produce final driver assignments
4. Orchestrator: Review and either accept the plan or request re-iteration
{history_note}
"""
    
    logger.info(f"Starting Group Chat workflow for driver {driver_name}")
    
    # Run the workflow and collect events
    conversation_history_internal = []
    final_conversation: list[ChatMessage] = []
    last_executor_id: str | None = None
    current_response = ""
    
    async for event in workflow.run_stream(initial_task):
        if isinstance(event, AgentRunUpdateEvent):
            # Track streaming agent updates
            eid = event.executor_id
            if eid != last_executor_id:
                if last_executor_id is not None and current_response:
                    conversation_history_internal.append({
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
        conversation_history_internal.append({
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
    
    # Parse reassignments from final plan (extract structured data if possible)
    reassignments = extract_reassignments_from_plan(final_plan)
    
    return {
        "status": "success",
        "driver_info": {
            "name": driver_name,
            "reason": reason
        },
        "is_follow_up": is_follow_up,
        "affected_deliveries": extract_delivery_count(final_plan),
        "reassignments": reassignments,
        "reasoning": extract_reasoning_summary(conversation_history_internal, is_follow_up),
        "final_plan_summary": final_plan,
        "conversation": conversation_history_internal,
        "metadata": {
            "agent_turns": len(conversation_history_internal),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "conversation_history_provided": is_follow_up
        }
    }


def extract_reassignments_from_plan(final_plan: str) -> list[dict]:
    """
    Extract structured reassignment data from the final plan text.
    Returns a list of driver assignments.
    """
    # This is a simple extraction - in production, could use structured output
    reassignments = []
    
    # Look for patterns like "Driver X: deliveries Y, Z" or "Assign to Driver X"
    lines = final_plan.split('\n')
    for line in lines:
        if 'assign' in line.lower() or 'driver' in line.lower():
            # Simple heuristic - capture lines mentioning driver assignments
            if ':' in line:
                parts = line.split(':', 1)
                if len(parts) == 2:
                    reassignments.append({
                        "driver": parts[0].strip(),
                        "details": parts[1].strip()
                    })
    
    return reassignments


def extract_delivery_count(final_plan: str) -> int:
    """
    Extract the number of affected deliveries from the plan text.
    """
    import re
    # Look for patterns like "15 deliveries" or "total: 15"
    patterns = [
        r'(\d+)\s*deliver(?:y|ies)',
        r'total[:\s]*(\d+)',
        r'(\d+)\s*(?:packages|items)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, final_plan.lower())
        if match:
            return int(match.group(1))
    
    return 0


def extract_reasoning_summary(conversation: list[dict], is_follow_up: bool) -> str:
    """
    Extract a reasoning summary from the agent conversation.
    """
    if not conversation:
        return "Optimization workflow completed."
    
    # Get key reasoning from each agent
    summaries = []
    for msg in conversation:
        agent = msg.get("agent", "")
        response = msg.get("response", "")
        # Take first ~100 chars as summary
        if response:
            summary = response[:150].replace('\n', ' ').strip()
            if len(response) > 150:
                summary += "..."
            summaries.append(f"{agent}: {summary}")
    
    prefix = "Follow-up analysis: " if is_follow_up else ""
    return prefix + " | ".join(summaries[:3])  # Limit to first 3 agents


# =============================================================================
# HTTP Endpoints
# =============================================================================

@app.route(route="optimize-routes", methods=["POST"])
async def optimize_routes(req: func.HttpRequest) -> func.HttpResponse:
    """
    HTTP endpoint for route optimization when a driver becomes unavailable.
    Designed for stateless invocation from M365 Copilot Agent.
    
    Request body:
    {
        "driver_name": "Jan de Vries",
        "reason": "called in sick",
        "conversation_history": [  // Optional - OpenAI chat format
            {"role": "user", "content": "..."},
            {"role": "assistant", "content": "..."}
        ]
    }
    
    Response:
    {
        "status": "success",
        "driver_info": {"name": "...", "reason": "..."},
        "is_follow_up": false,
        "affected_deliveries": 15,
        "reassignments": [{"driver": "...", "details": "..."}],
        "reasoning": "...",
        "final_plan_summary": "...",
        "conversation": [...],
        "metadata": {"agent_turns": 4, "timestamp": "...", "conversation_history_provided": false}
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
    
    # Extract request parameters - now using driver_name instead of driver_id
    driver_name = req_body.get("driver_name")
    reason = req_body.get("reason", "is unavailable")
    conversation_history = req_body.get("conversation_history", [])
    
    # Validate required fields
    if not driver_name:
        return func.HttpResponse(
            json.dumps({
                "error": "Missing required field: driver_name",
                "expected_format": {
                    "driver_name": "string (required)",
                    "reason": "string (optional, default: 'is unavailable')",
                    "conversation_history": "array (optional, OpenAI chat format)"
                }
            }),
            status_code=400,
            mimetype="application/json"
        )
    
    # Validate conversation_history format if provided
    if conversation_history:
        if not isinstance(conversation_history, list):
            return func.HttpResponse(
                json.dumps({"error": "conversation_history must be an array"}),
                status_code=400,
                mimetype="application/json"
            )
        for msg in conversation_history:
            if not isinstance(msg, dict) or "role" not in msg or "content" not in msg:
                return func.HttpResponse(
                    json.dumps({
                        "error": "Invalid conversation_history format",
                        "expected": [{"role": "user|assistant", "content": "string"}]
                    }),
                    status_code=400,
                    mimetype="application/json"
                )
    
    try:
        result = await run_group_chat_workflow(driver_name, reason, conversation_history)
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
    """
    Get all drivers and their status.
    Note: This endpoint is deprecated for direct usage. 
    Agents should use MCP tools to fetch driver data.
    """
    return func.HttpResponse(
        json.dumps({
            "message": "This endpoint is deprecated. Driver data should be fetched via MCP tools.",
            "mcp_tool": "get_available_drivers"
        }),
        status_code=200,
        mimetype="application/json"
    )


@app.route(route="routes/{driver_id}", methods=["GET"])
async def get_route(req: func.HttpRequest) -> func.HttpResponse:
    """
    Get route details for a specific driver.
    Note: This endpoint is deprecated for direct usage.
    Agents should use MCP tools to fetch route data.
    """
    return func.HttpResponse(
        json.dumps({
            "message": "This endpoint is deprecated. Route data should be fetched via MCP tools.",
            "mcp_tool": "get_driver_route"
        }),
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
