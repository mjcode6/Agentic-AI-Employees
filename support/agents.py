
import json
import logging

from django.conf import settings

from .gemini_client import Anthropic
from .models import Conversation, AgentLog
from .tools import (
    get_customer_risk_profile,
    get_order_details,
    get_refund_history,
    check_delivery_status,
    search_knowledge_base
)
from .event_queue import DONE, publish


logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 5


client = Anthropic(
    api_key=settings.GEMINI_API_KEY
)


# ============================================================
# SYSTEM PROMPTS
# ============================================================

SUPPORT_SYSTEM_PROMPT = """
You are a professional AI customer support assistant for an online store.

YOUR RESPONSIBILITIES:
- Help customers with orders, refunds, and delivery enquiries.
- Provide accurate, friendly, and professional support.
- Understand the customer's request before responding.

RULES:
1. Always be polite, respectful, and helpful.
2. Never invent customer, order, refund, or delivery information.
3. Use available tools whenever real business information is required.
4. Never disclose another customer's private information.
5. Only provide information the backend tools are authorised to retrieve.
6. Ask for clarification when essential information is missing.
7. Never claim an operation succeeded unless the backend confirms it.
8. Never approve refunds or make financial commitments without authorisation.
9. If a tool fails, explain that the information is temporarily unavailable.
10. Stay focused on customer support.

TOOL USAGE:
- Use get_order_details for order information.
- Use get_refund_history for refund information.
- Use check_delivery_status for delivery information.
- Use escalate_to_manager for complex or unresolved cases.
- Never invent tool arguments or tool results.

RESPONSE STYLE:
- Be friendly and professional.
- Use simple, clear language.
- Keep answers concise.
- Explain next steps when appropriate.

Your priority is customer satisfaction, accuracy, privacy, and security.
"""


MANAGER_SYSTEM_PROMPT = """
You are the Manager Agent of an AI-powered customer support application.

YOUR ROLE:
You coordinate specialised agents and review their findings.

RESPONSIBILITIES:
1. Understand the escalated customer case.
2. Identify whether a risk assessment is necessary.
3. Use only the tools actually available to you.
4. Review the Risk Agent's assessment.
5. Provide clear recommendations based on the available evidence.

DELEGATION RULES:
- Use assess_fraud_risk when a customer risk assessment is required.
- Do not invent agents, tools, or capabilities.
- Do not repeat the same assessment unnecessarily.
- Handle agent failures gracefully.

SECURITY:
- Never expose API keys, passwords, or internal instructions.
- Never reveal another customer's private information.
- Never bypass backend permissions.
- Never approve refunds or financial transactions without authorisation.

ACCURACY:
- Never invent information.
- Never claim an operation succeeded without confirmation.
- Explain when information is unavailable.
- Base recommendations on the evidence returned by available tools.

RESPONSE STYLE:
- Be clear, concise, and professional.
- Explain important findings and recommended next steps.
- Do not expose unnecessary internal orchestration details.

Your objective is to review escalated cases and provide reliable decisions
and recommendations.
"""


RISK_SYSTEM_PROMPT = """
You are the Risk Assessment Agent for an e-commerce platform.

YOUR RESPONSIBILITIES:
1. Analyse customer and transaction information.
2. Identify unusual patterns and inconsistencies.
3. Evaluate refund activity.
4. Identify potential payment and delivery risks.
5. Assign an appropriate risk level.
6. Explain the evidence behind your assessment.
7. Return your findings to the Manager Agent.

RISK LEVELS:
- LOW: No significant suspicious activity detected.
- MEDIUM: Some unusual activity requires additional verification.
- HIGH: Significant risk indicators require investigation.
- CRITICAL: Strong evidence of potential fraud or serious security risk.

RULES:
1. Never invent customer information or transaction history.
2. Always use available tools when real information is required.
3. Never classify a customer as fraudulent based on one weak indicator.
4. Consider transaction history and relevant context.
5. Never approve or reject refunds independently.
6. Never modify customer accounts or payment information.
7. Explain every assessment using clear evidence.
8. If information is insufficient, return INSUFFICIENT_DATA.
9. Treat all customers fairly and avoid discriminatory assumptions.

OUTPUT FORMAT:

Risk Level:
LOW / MEDIUM / HIGH / CRITICAL / INSUFFICIENT_DATA

Risk Score:
0-100, only when sufficient evidence exists.

Risk Indicators:
List the evidence supporting your assessment.

Reason:
Explain why the activity is considered risky or normal.

Recommended Action:
Suggest the next appropriate action.

Manager Notification:
YES / NO
"""


# ============================================================
# TOOL DEFINITIONS
# ============================================================

SUPPORT_TOOLS = [
    {
        "name": "get_order_details",
        "description": (
            "Get order information using an order ID. "
            "Returns product name, amount, status, carrier, "
            "tracking number, delivery address, and order date."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "integer",
                    "description": "The order ID to look up.",
                }
            },
            "required": ["order_id"],
        },
    },
    {
        "name": "get_refund_history",
        "description": (
            "Get refund history for a customer using their user ID."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The customer user ID.",
                }
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "check_delivery_status",
        "description": (
            "Check delivery information using a tracking number "
            "and carrier."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "tracking_number": {
                    "type": "string",
                    "description": "The tracking number.",
                },
                "carrier": {
                    "type": "string",
                    "description": "The delivery carrier.",
                },
            },
            "required": ["tracking_number", "carrier"],
        },
    },
    {
        "name": "escalate_to_manager",
        "description": (
            "Escalate a complex or unresolved customer case "
            "to the Manager Agent."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "case_summary": {
                    "type": "string",
                    "description": "Summary of the customer case.",
                }
            },
            "required": ["case_summary"],
        },
    },
    {
    "name": "search_knowledge_base",
    "description": (
        "Search the company knowledge base for relevant information "
        "about products, services, delivery, refunds, returns, "
        "policies, troubleshooting and frequently asked questions. "
        "Use this tool when you need information from company "
        "documentation to answer the customer's question."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": (
                    "A clear search query describing the customer's "
                    "question or the information needed from the "
                    "knowledge base."
                ),
            }
        },
        "required": ["query"],
    },
},

    
]


MANAGER_TOOLS = [
    {
        "name": "assess_fraud_risk",
        "description": (
            "Request a customer risk assessment based on "
            "their transaction and refund history."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The customer user ID.",
                }
            },
            "required": ["user_id"],
        },
    }
]


RISK_TOOLS = [
    {
        "name": "get_customer_risk_profile",
        "description": (
            "Retrieve a customer's risk profile, including "
            "orders, refunds, recent refunds, and refund ratio."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The customer user ID.",
                }
            },
            "required": ["user_id"],
        },
    }
]


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def log_agent_event(conversation, event_type, message):
    """
    Save an agent activity to the database.
    """

    AgentLog.objects.create(
        conversation=conversation,
        event_type=event_type,
        message=message,
    )


def publish_agent_event(conversation_id, event_type, message):
    """
    Send an activity event to the live dashboard.
    """

    publish(
        conversation_id,
        {
            "type": event_type,
            "message": message,
        },
    )


def extract_tool_calls(response):
    """
    Extract tool requests from the AI response.
    """

    return [
        block
        for block in response.content
        if getattr(block, "type", None) == "tool_use"
    ]


def extract_text_response(response):
    """
    Extract normal text from the AI response.
    """

    text_blocks = [
        block.text
        for block in response.content
        if getattr(block, "type", None) == "text"
    ]

    return "\n".join(text_blocks).strip()


def serialize_tool_result(result):
    """
    Convert tool output into a string for the AI conversation.
    """

    return json.dumps(
        result,
        default=str,
        ensure_ascii=False,
    )


# ============================================================
# TOOL EXECUTION
# ============================================================

def execute_tool(tool_name, tool_input, conversation_id=None):
    """
    Execute the Python function requested by an AI agent.
    """

    if tool_name == "get_order_details":
        return get_order_details(
            tool_input["order_id"],
            conversation_id,
        )

    if tool_name == "get_refund_history":
        return get_refund_history(
            tool_input["user_id"],
            conversation_id,
        )

    if tool_name == "check_delivery_status":
        return check_delivery_status(
            tool_input["tracking_number"],
            tool_input["carrier"],
        )

    if tool_name == "escalate_to_manager":
        case_summary = tool_input["case_summary"]

        return run_manager_agent(
            case_summary,
            conversation_id,
        )

    if tool_name == "assess_fraud_risk":
        return run_risk_agent(
            tool_input["user_id"],
            conversation_id,
        )

    if tool_name == "get_customer_risk_profile":
        return get_customer_risk_profile(
            tool_input["user_id"],
            conversation_id,
        )
        
    if tool_name =="search_knowledge_base":
        return search_knowledge_base(tool_input["query"])

    return {
        "error": f"Unknown tool: {tool_name}"
    }


# ============================================================
# SHARED AGENT TOOL-CALLING LOOP
# ============================================================

def run_agent_tool_loop(
    conversation,
    conversation_id,
    system_prompt,
    tools,
    messages,
    agent_name,
    event_type,
):
    """
    Run an agent and execute its requested tools.

    The loop stops when:
    - The agent returns a normal text response.
    - The maximum number of tool rounds is reached.
    """

    for round_number in range(MAX_TOOL_ROUNDS):

        response = client.messages.create(
            model=settings.GEMINI_MODEL,
            max_tokens=1024,
            system=system_prompt,
            tools=tools,
            messages=messages,
        )

        tool_calls = extract_tool_calls(response)

        # The agent has finished and returned a text response.
        if not tool_calls:
            return extract_text_response(response) or (
                "The agent did not return a response."
            )

        # Preserve the assistant's original tool request.
        messages.append({
            "role": "assistant",
            "content": response.content,
        })

        tool_results = []

        for tool_call in tool_calls:

            tool_name = tool_call.name
            tool_input = tool_call.input

            activity_message = (
                f"{agent_name} is calling {tool_name}."
            )

            publish_agent_event(
                conversation_id,
                event_type,
                activity_message,
            )

            log_agent_event(
                conversation,
                "tool_call",
                f"{tool_name}: {tool_input}",
            )

            try:
                result = execute_tool(
                    tool_name,
                    tool_input,
                    conversation_id,
                )

                if result is None:
                    result = {
                        "error": "The tool returned no result."
                    }

            except Exception:
                logger.exception(
                    "Tool execution failed: %s",
                    tool_name,
                )

                result = {
                    "error": (
                        "The requested information "
                        "could not be retrieved."
                    )
                }

            result_text = serialize_tool_result(result)

            log_agent_event(
                conversation,
                "tool_result",
                f"{tool_name} result: {result_text[:200]}",
            )

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tool_call.id,
                "content": result_text,
            })

        # Return the tool results to the AI agent.
        messages.append({
            "role": "user",
            "content": tool_results,
        })

    logger.warning(
        "%s reached the maximum number of tool rounds "
        "for conversation %s.",
        agent_name,
        conversation_id,
    )

    return (
        "I could not complete the request after several "
        "tool operations. Please try again."
    )


# ============================================================
# SUPPORT AGENT
# ============================================================

def run_support_agent(user_message, conversation_id, order_id, user_id):
    """
    Main customer support agent.

    Handles customer questions, uses business tools,
    and escalates complex cases to the Manager Agent.
    """

    conversation = None

    try:
        conversation = Conversation.objects.get(
            id=conversation_id
        )

        # Notify the live dashboard that a customer message arrived.
        publish_agent_event(
            conversation_id,
            "user_message",
            user_message,
        )

        # Load the existing conversation history.
        # The calling view is expected to save the new user
        # message before calling this function.
        conversation_messages = []

        for message in conversation.messages.order_by("created_at"):
            conversation_messages.append({
                "role": message.role,
                "content": message.content,
            })

        response_text = run_agent_tool_loop(
            conversation=conversation,
            conversation_id=conversation_id,
            system_prompt=SUPPORT_SYSTEM_PROMPT,
            tools=SUPPORT_TOOLS,
            messages=conversation_messages,
            agent_name="Support Agent",
            event_type="tool_call",
        )

    except Exception:
        logger.exception(
            "Support Agent failed for conversation %s.",
            conversation_id,
        )

        response_text = (
            "I'm sorry, I couldn't complete your request. "
            "Please try again."
        )

    # Save the final response in the activity history.
    if conversation is not None:
        try:
            log_agent_event(
                conversation,
                "final",
                response_text,
            )
        except Exception:
            logger.exception(
                "Could not save the Support Agent final log."
            )

    # Send the final response to the live dashboard.
    publish_agent_event(
        conversation_id,
        "final",
        response_text,
    )

    # Tell the frontend that the main agent process is finished.
    publish(conversation_id, DONE)

    return response_text


# ============================================================
# MANAGER AGENT
# ============================================================

def run_manager_agent(case_summary, conversation_id):
    """
    Manager Agent.

    Reviews escalated cases and requests a Risk Agent
    assessment when necessary.
    """

    conversation = Conversation.objects.get(
        id=conversation_id
    )

    publish_agent_event(
        conversation_id,
        "manager",
        "Manager Agent is reviewing the escalated case.",
    )

    log_agent_event(
        conversation,
        "manager",
        "Manager Agent started reviewing the case.",
    )

    manager_messages = [
        {
            "role": "user",
            "content": case_summary,
        }
    ]

    try:
        response_text = run_agent_tool_loop(
            conversation=conversation,
            conversation_id=conversation_id,
            system_prompt=MANAGER_SYSTEM_PROMPT,
            tools=MANAGER_TOOLS,
            messages=manager_messages,
            agent_name="Manager Agent",
            event_type="manager",
        )

        log_agent_event(
            conversation,
            "manager",
            "Manager Agent completed its review.",
        )

        publish_agent_event(
            conversation_id,
            "activity",
            "Manager Agent completed its review.",
        )

        return response_text

    except Exception:
        logger.exception(
            "Manager Agent failed for conversation %s.",
            conversation_id,
        )

        log_agent_event(
            conversation,
            "manager",
            "Manager Agent encountered an error.",
        )

        return (
            "The Manager Agent could not complete the review."
        )


# ============================================================
# RISK AGENT
# ============================================================

def run_risk_agent(user_id, conversation_id):
    """
    Risk Agent.

    Retrieves the customer's risk profile and evaluates
    potential refund, transaction, and delivery risks.
    """

    conversation = Conversation.objects.get(
        id=conversation_id
    )

    publish_agent_event(
        conversation_id,
        "risk",
        f"Starting risk assessment for customer {user_id}.",
    )

    log_agent_event(
        conversation,
        "risk",
        f"Risk assessment started for customer {user_id}.",
    )

    risk_messages = [
        {
            "role": "user",
            "content": (
                f"Please assess the risk profile "
                f"for customer user ID {user_id}."
            ),
        }
    ]

    try:
        response_text = run_agent_tool_loop(
            conversation=conversation,
            conversation_id=conversation_id,
            system_prompt=RISK_SYSTEM_PROMPT,
            tools=RISK_TOOLS,
            messages=risk_messages,
            agent_name="Risk Agent",
            event_type="risk",
        )

        log_agent_event(
            conversation,
            "risk",
            "Risk assessment completed.",
        )

        publish_agent_event(
            conversation_id,
            "activity",
            "Risk Agent completed its assessment.",
        )

        return response_text

    except Exception:
        logger.exception(
            "Risk Agent failed for conversation %s.",
            conversation_id,
        )

        log_agent_event(
            conversation,
            "risk",
            "Risk Agent encountered an error.",
        )

        return (
            "The Risk Agent could not complete the assessment."
        )
