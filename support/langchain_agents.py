
from django.conf import settings
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain.agents.middleware import wrap_tool_call
from langgraph.checkpoint.memory import InMemorySaver

from support.event_queue import publish, DONE

from .langchain_tools import (
    get_order_details,
    get_refund_history,
    check_delivery_status,
    search_knowledge_base,
    get_customer_risk_profile,
)

from .agents import (
    SUPPORT_SYSTEM_PROMPT,
    MANAGER_SYSTEM_PROMPT,
    RISK_SYSTEM_PROMPT,
)

from .models import Conversation, AgentLog


# --------------------------------------------------
# LLM CONFIGURATION
# --------------------------------------------------

llm = ChatGoogleGenerativeAI(
    model=settings.GEMINI_MODEL,
    api_key=settings.GEMINI_API_KEY,
)

SUPPORT_TOOLS = [
    get_order_details,
    get_refund_history,
    check_delivery_status,
    search_knowledge_base,
]

checkpointer = InMemorySaver()


# --------------------------------------------------
# HELPER: CONVERT LANGCHAIN CONTENT TO PLAIN TEXT
# --------------------------------------------------

def content_to_text(content):
    """Convert LangChain message content blocks into plain text."""

    if isinstance(content, str):
        return content

    if isinstance(content, list):
        text_parts = []

        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    text_parts.append(block.get("text", ""))

            elif hasattr(block, "text"):
                text_parts.append(block.text)

        return "".join(text_parts)

    return str(content)


# --------------------------------------------------
# SUPPORT AGENT
# --------------------------------------------------

def run_support_agent_langchain(
    user_message,
    conversation_id,
    order_id,
    user_id,
):

    conv = Conversation.objects.get(id=conversation_id)

    @tool
    def escalate_to_manager(case_summary: str) -> str:
        """Escalate a complex or unresolved customer case to the Manager Agent."""

        return run_manager_agent_langchain(
            case_summary,
            conversation_id,
        )

    config = {
        "configurable": {
            "thread_id": str(conversation_id)
        }
    }

    contextual_message = (
        f"Context: This conversation is about order {order_id}. "
        f"Customer ID: {user_id}. "
        f"Customer message: {user_message}"
    )

    @wrap_tool_call
    def log_tool_calls_middleware(request, handler):

        tool_name = request.tool_call["name"]
        tool_args = request.tool_call["args"]

        # Before tool execution
        event = {
            "type": "tool_call",
            "message": f"Calling {tool_name} with {tool_args}",
        }

        publish(conversation_id, event)

        AgentLog.objects.create(
            conversation=conv,
            event_type="tool_call",
            message=f"Calling {tool_name} with {tool_args}",
        )

        # Execute tool
        result = handler(request)

        # After tool execution
        result_text = content_to_text(result.content)

        event = {
            "type": "tool_call",
            "message": f"{tool_name} completed: {result_text}",
        }

        publish(conversation_id, event)

        AgentLog.objects.create(
            conversation=conv,
            event_type="tool_result",
            message=f"{tool_name} result: {result_text[:200]}",
        )

        return result

    support_agent = create_agent(
        model=llm,
        tools=SUPPORT_TOOLS + [escalate_to_manager],
        system_prompt=SUPPORT_SYSTEM_PROMPT,
        checkpointer=checkpointer,
        middleware=[log_tool_calls_middleware],
    )

    result = support_agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": contextual_message,
                }
            ]
        },
        config=config,
    )

    # Extract plain text from the final response
    final_replay = content_to_text(
        result["messages"][-1].content
    )

    event = {
        "type": "final",
        "message": final_replay,
    }

    publish(conversation_id, event)

    AgentLog.objects.create(
        conversation=conv,
        event_type="final",
        message=final_replay,
    )

    publish(conversation_id, DONE)

    return final_replay


# --------------------------------------------------
# MANAGER AGENT
# --------------------------------------------------

def run_manager_agent_langchain(case_summary, conversation_id):

    conv = Conversation.objects.get(id=conversation_id)

    @tool
    def assess_fraud_risk(user_id: int) -> str:
        """Request a customer risk assessment based on transaction and refund history."""

        return run_risk_agent_langchain(
            user_id,
            conversation_id,
        )

    event = {
        "type": "manager",
        "message": f"Case received for review: {case_summary[:200]}",
    }

    publish(conversation_id, event)

    AgentLog.objects.create(
        conversation=conv,
        event_type="manager",
        message=f"Case received for review: {case_summary[:200]}",
    )

    @wrap_tool_call
    def log_manager_tool_calls_middleware(request, handler):

        tool_name = request.tool_call["name"]

        event = {
            "type": "manager",
            "message": f"Consulting risk agent using {tool_name}",
        }

        publish(conversation_id, event)

        AgentLog.objects.create(
            conversation=conv,
            event_type="manager",
            message=f"Consulting risk agent using {tool_name}",
        )

        result = handler(request)

        return result

    manager_agent = create_agent(
        model=llm,
        system_prompt=MANAGER_SYSTEM_PROMPT,
        tools=[assess_fraud_risk],
        middleware=[log_manager_tool_calls_middleware],
    )

    result = manager_agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": case_summary,
                }
            ]
        }
    )

    decision = content_to_text(
        result["messages"][-1].content
    )

    event = {
        "type": "manager",
        "message": f"Decision: {decision[:200]}",
    }

    publish(conversation_id, event)

    AgentLog.objects.create(
        conversation=conv,
        event_type="manager",
        message=f"Decision: {decision[:200]}",
    )

    return decision


# --------------------------------------------------
# RISK AGENT
# --------------------------------------------------

def run_risk_agent_langchain(user_id, conversation_id):

    conv = Conversation.objects.get(id=conversation_id)

    event = {
        "type": "risk",
        "message": f"Starting risk assessment for customer {user_id}",
    }

    publish(conversation_id, event)

    AgentLog.objects.create(
        conversation=conv,
        event_type="risk",
        message=f"Starting risk assessment for customer {user_id}",
    )

    @wrap_tool_call
    def log_risk_tool_calls_middleware(request, handler):

        tool_name = request.tool_call["name"]

        event = {
            "type": "risk",
            "message": f"Calling {tool_name} to retrieve customer risk profile",
        }

        publish(conversation_id, event)

        AgentLog.objects.create(
            conversation=conv,
            event_type="risk",
            message=f"Calling {tool_name} to retrieve customer risk profile",
        )

        result = handler(request)

        return result

    risk_agent = create_agent(
        model=llm,
        system_prompt=RISK_SYSTEM_PROMPT,
        tools=[get_customer_risk_profile],
        middleware=[log_risk_tool_calls_middleware],
    )

    result = risk_agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": (
                        f"Perform a risk assessment for customer {user_id}."
                    ),
                }
            ]
        }
    )

    verdict = content_to_text(
        result["messages"][-1].content
    )

    event = {
        "type": "risk",
        "message": f"Risk assessment completed: {verdict[:200]}",
    }

    publish(conversation_id, event)

    AgentLog.objects.create(
        conversation=conv,
        event_type="risk",
        message=f"Risk assessment result: {verdict[:200]}",
    )

    return verdict
