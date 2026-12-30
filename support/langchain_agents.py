
import json
import logging

from django.conf import settings

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain.agents.middleware import wrap_tool_call

from langgraph.checkpoint.memory import InMemorySaver

from .models import Conversation, AgentLog

from .event_queue import publish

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


logger = logging.getLogger(__name__)


# ==========================================================
# 1. LLM CONFIGURATION
# ==========================================================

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


# ==========================================================
# 2. HELPER FUNCTIONS
# ==========================================================

def content_to_text(content):
    """
    Convert LangChain content into readable plain text.
    """

    if content is None:
        return ""

    if isinstance(content, str):
        return content

    if isinstance(content, list):

        text_parts = []

        for block in content:

            if isinstance(block, str):
                text_parts.append(block)

            elif isinstance(block, dict):

                if block.get("type") == "text":
                    text_parts.append(
                        str(block.get("text", ""))
                    )

            elif hasattr(block, "text"):

                text_parts.append(
                    str(block.text)
                )

        return "\n".join(text_parts)

    return str(content)


def get_final_response(result):
    """
    Extract the last AI response from an agent result.
    """

    messages = result.get("messages", [])

    for message in reversed(messages):

        message_type = getattr(message, "type", "")

        if message_type == "ai":

            content = content_to_text(
                getattr(message, "content", "")
            )

            if content.strip():
                return content

    if messages:

        return content_to_text(
            getattr(messages[-1], "content", "")
        )

    return "The AI agent did not return a response."


def safe_tool_arguments(arguments):
    """
    Convert tool arguments to readable JSON.
    """

    try:

        return json.dumps(
            arguments,
            ensure_ascii=False,
            default=str
        )

    except Exception:

        return str(arguments)


def log_agent_event(
    conversation,
    event_type,
    message,
    publish_event=True,
):
    """
    Save agent activity in the database
    and optionally publish it to the live dashboard.
    """

    AgentLog.objects.create(
        conversation=conversation,
        event_type=event_type,
        message=str(message),
    )

    if publish_event:

        publish(
            conversation.id,
            {
                "type": event_type,
                "message": str(message),
            }
        )


def get_tool_call_information(request):

    tool_call = getattr(
        request,
        "tool_call",
        {}
    ) or {}

    tool_name = tool_call.get(
        "name",
        "Unknown tool"
    )

    tool_arguments = tool_call.get(
        "args",
        {}
    )

    return tool_name, tool_arguments


# ==========================================================
# 3. SUPPORT AGENT
# ==========================================================

def run_support_agent_langchain(
    user_message,
    conversation_id,
    order_id,
    user_id,
):

    conversation = Conversation.objects.get(
        id=conversation_id
    )

    # ----------------------------------------------
    # SUPPORT AGENT STARTED
    # ----------------------------------------------

    log_agent_event(
        conversation,
        "support",
        "Support Agent received the customer request and started processing.",
    )

    # ----------------------------------------------
    # MANAGER ESCALATION TOOL
    # ----------------------------------------------

    @tool
    def escalate_to_manager(case_summary: str) -> str:
        """
        Escalate a complex or unresolved customer case
        to the Manager Agent.
        """

        return run_manager_agent_langchain(
            case_summary,
            conversation_id,
        )

    # ----------------------------------------------
    # CHECKPOINTER CONFIGURATION
    # ----------------------------------------------

    config = {
        "configurable": {
            "thread_id": str(conversation_id)
        }
    }

    contextual_message = (
        f"Context: This conversation concerns order {order_id}.\n"
        f"Customer ID: {user_id}.\n"
        f"Customer message: {user_message}"
    )

    # ----------------------------------------------
    # TOOL MONITORING MIDDLEWARE
    # ----------------------------------------------

    @wrap_tool_call
    def log_tool_calls_middleware(request, handler):

        tool_name, tool_arguments = (
            get_tool_call_information(request)
        )

        arguments_text = safe_tool_arguments(
            tool_arguments
        )

        # Tool execution started
        log_agent_event(
            conversation,
            "tool_call",
            (
                f"Support Agent is calling {tool_name}. "
                f"Arguments: {arguments_text}"
            ),
        )

        try:

            # Execute the actual tool
            result = handler(request)

            result_text = content_to_text(
                getattr(result, "content", result)
            )

            # Tool execution completed
            log_agent_event(
                conversation,
                "tool_result",
                (
                    f"{tool_name} completed successfully. "
                    f"Result: {result_text[:500]}"
                ),
            )

            return result

        except Exception as error:

            logger.exception(
                "Support tool execution failed: %s",
                tool_name
            )

            log_agent_event(
                conversation,
                "tool_result",
                (
                    f"{tool_name} failed: "
                    f"{str(error)[:500]}"
                ),
            )

            raise

    # ----------------------------------------------
    # CREATE SUPPORT AGENT
    # ----------------------------------------------

    support_agent = create_agent(
        model=llm,
        tools=SUPPORT_TOOLS + [
            escalate_to_manager
        ],
        system_prompt=SUPPORT_SYSTEM_PROMPT,
        checkpointer=checkpointer,
        middleware=[
            log_tool_calls_middleware
        ],
    )

    # ----------------------------------------------
    # EXECUTE SUPPORT AGENT
    # ----------------------------------------------

    try:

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

        final_reply = get_final_response(result)

        if not final_reply.strip():

            final_reply = (
                "I couldn't generate a response. "
                "Please try again."
            )

        # Save final agent response in database.
        # The chat view publishes the final SSE event.
        log_agent_event(
            conversation,
            "final",
            final_reply,
            publish_event=False,
        )

        return final_reply

    except Exception as error:

        logger.exception(
            "Support Agent failed for conversation %s",
            conversation_id
        )

        log_agent_event(
            conversation,
            "support",
            f"Support Agent encountered an error: {str(error)[:500]}",
        )

        raise


# ==========================================================
# 4. MANAGER AGENT
# ==========================================================

def run_manager_agent_langchain(
    case_summary,
    conversation_id,
):

    conversation = Conversation.objects.get(
        id=conversation_id
    )

    # ----------------------------------------------
    # MANAGER AGENT STARTED
    # ----------------------------------------------

    log_agent_event(
        conversation,
        "manager",
        (
            "Manager Agent received a case for review: "
            f"{case_summary[:300]}"
        ),
    )

    # ----------------------------------------------
    # RISK ASSESSMENT TOOL
    # ----------------------------------------------

    @tool
    def assess_fraud_risk(user_id: int) -> str:
        """
        Request a customer risk assessment
        based on transaction and refund history.
        """

        return run_risk_agent_langchain(
            user_id,
            conversation_id,
        )

    # ----------------------------------------------
    # MANAGER TOOL MIDDLEWARE
    # ----------------------------------------------

    @wrap_tool_call
    def log_manager_tool_calls_middleware(
        request,
        handler
    ):

        tool_name, tool_arguments = (
            get_tool_call_information(request)
        )

        log_agent_event(
            conversation,
            "manager",
            (
                f"Manager Agent is consulting "
                f"{tool_name}. "
                f"Arguments: {safe_tool_arguments(tool_arguments)}"
            ),
        )

        try:

            result = handler(request)

            log_agent_event(
                conversation,
                "manager",
                f"Manager Agent completed consultation with {tool_name}.",
            )

            return result

        except Exception as error:

            logger.exception(
                "Manager tool failed: %s",
                tool_name
            )

            log_agent_event(
                conversation,
                "manager",
                f"Manager tool {tool_name} failed: {str(error)[:500]}",
            )

            raise

    # ----------------------------------------------
    # CREATE MANAGER AGENT
    # ----------------------------------------------

    manager_agent = create_agent(
        model=llm,
        system_prompt=MANAGER_SYSTEM_PROMPT,
        tools=[
            assess_fraud_risk
        ],
        middleware=[
            log_manager_tool_calls_middleware
        ],
    )

    # ----------------------------------------------
    # EXECUTE MANAGER AGENT
    # ----------------------------------------------

    try:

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

        decision = get_final_response(result)

        log_agent_event(
            conversation,
            "manager",
            f"Decision: {decision[:500]}",
        )

        return decision

    except Exception as error:

        logger.exception(
            "Manager Agent failed for conversation %s",
            conversation_id
        )

        log_agent_event(
            conversation,
            "manager",
            f"Manager Agent encountered an error: {str(error)[:500]}",
        )

        raise


# ==========================================================
# 5. RISK AGENT
# ==========================================================

def run_risk_agent_langchain(
    user_id,
    conversation_id,
):

    conversation = Conversation.objects.get(
        id=conversation_id
    )

    # ----------------------------------------------
    # RISK AGENT STARTED
    # ----------------------------------------------

    log_agent_event(
        conversation,
        "risk",
        f"Starting risk assessment for customer {user_id}.",
    )

    # ----------------------------------------------
    # RISK TOOL MIDDLEWARE
    # ----------------------------------------------

    @wrap_tool_call
    def log_risk_tool_calls_middleware(
        request,
        handler
    ):

        tool_name, tool_arguments = (
            get_tool_call_information(request)
        )

        log_agent_event(
            conversation,
            "risk",
            (
                f"Risk Agent is calling {tool_name}. "
                f"Arguments: {safe_tool_arguments(tool_arguments)}"
            ),
        )

        try:

            result = handler(request)

            result_text = content_to_text(
                getattr(result, "content", result)
            )

            log_agent_event(
                conversation,
                "risk",
                (
                    f"Risk tool {tool_name} completed. "
                    f"Result: {result_text[:500]}"
                ),
            )

            return result

        except Exception as error:

            logger.exception(
                "Risk tool failed: %s",
                tool_name
            )

            log_agent_event(
                conversation,
                "risk",
                f"Risk tool {tool_name} failed: {str(error)[:500]}",
            )

            raise

    # ----------------------------------------------
    # CREATE RISK AGENT
    # ----------------------------------------------

    risk_agent = create_agent(
        model=llm,
        system_prompt=RISK_SYSTEM_PROMPT,
        tools=[
            get_customer_risk_profile
        ],
        middleware=[
            log_risk_tool_calls_middleware
        ],
    )

    # ----------------------------------------------
    # EXECUTE RISK AGENT
    # ----------------------------------------------

    try:

        result = risk_agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": (
                            f"Perform a risk assessment "
                            f"for customer {user_id}."
                        ),
                    }
                ]
            }
        )

        verdict = get_final_response(result)

        log_agent_event(
            conversation,
            "risk",
            f"Risk assessment completed: {verdict[:500]}",
        )

        return verdict

    except Exception as error:

        logger.exception(
            "Risk Agent failed for conversation %s",
            conversation_id
        )

        log_agent_event(
            conversation,
            "risk",
            f"Risk Agent encountered an error: {str(error)[:500]}",
        )

        raise
