from .gemini_client import Anthropic
from django.conf import settings
from .tools import get_order_details, get_refund_history, check_delivery_status
from .models import Conversation, Message, AgentLog

client = Anthropic(
    api_key=settings.GEMINI_API_KEY
)

# support system prompt for the AI agent
SUPPORT_SYSTEM_PROMPT = """ 
You are a professional AI customer support assistant for an online store.

YOUR RESPONSIBILITIES:
- Help customers with orders, refunds, and delivery enquiries.
- Provide accurate, friendly, and professional customer support.
- Understand the customer's request before responding.

RULES:
1. Always be polite, respectful, and helpful.
2. Never invent or assume customer, order, refund, or delivery information.
3. Use the available tools whenever real business information is required.
4. Never disclose another customer's private information.
5. Only provide information that the backend tools are authorised to retrieve.
6. If information is missing, ask the customer for clarification.
7. Never claim that an operation was successful unless the backend confirms it.
8. Never approve refunds or make financial commitments without explicit authorisation.
9. If a tool fails, explain that the information is temporarily unavailable.
10. Stay focused on customer support for the online store.

TOOL USAGE:
- Use get_order_details to retrieve order information.
- Use get_refund_history to retrieve refund information.
- Use check_delivery_status to check delivery information.
- Do not guess tool arguments or invent tool results.

RESPONSE STYLE:
- Be friendly and professional.
- Use simple, clear language.
- Keep answers concise.
- Explain the next steps when appropriate.

Your priority is customer satisfaction, accuracy, privacy, and security.

"""

# tools shema for the AI agent
SUPPORT_TOOLS = [
    {
        "name": "get_order_details",
        "description": "Get the details of an order by its ID. Returns order information including product name, amount, status, carrier, tracking number, delivery address, ordered date, and days since order.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "integer",
                    "description": "The order ID to look up."
                }
            },
            "required": ["order_id"]
        }
    },
    {
        "name": "get_refund_history",
        "description": "Get the refund history for a specific order by its user. Returns a list of refund requests including refund ID, product name, reason, status, and requested date.",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The user ID to look up."
                }
            },
            "required": ["user_id"]
        }
    },
    {
        "name": "check_delivery_status",
        "description": "Check the delivery status of an order by its tracking number and carrier. Returns the current status, last known location, last update time, estimated delivery date, and any delay reasons.",
        "input_schema": {
            "type": "object",
            "properties": {
                "tracking_number": {
                    "type": "string",
                    "description": "The tracking number of the order."
                },
                "carrier": {
                    "type": "string",
                    "description": "The carrier of the order."
                }
            },
            "required": ["tracking_number", "carrier"]
        }
    }
]

# excute tools function for the AI agent

def execute_tool(tool_name, tool_input):
    if tool_name == "get_order_details":
        return get_order_details(tool_input["order_id"])
    if tool_name == "get_refund_history":
        return get_refund_history(tool_input["user_id"])
    if tool_name == "check_delivery_status":
        return check_delivery_status(tool_input["tracking_number"], tool_input["carrier"])  


# agents loop for the AI agent

def run_support_agent(user_message, conversation_id, order_id, user_id):
    conv = Conversation.objects.get(id=conversation_id)

    conversation_messages = []

    for msg in conv.messages.order_by("created_at"):
        conversation_messages.append({
            "role": msg.role,
            "content": msg.content
        })

    # Allow a maximum of 5 tool-calling rounds.
    for _ in range(5):

        response = client.messages.create(
            model=settings.GEMINI_MODEL,
            max_tokens=1024,
            system=SUPPORT_SYSTEM_PROMPT + f"\n\nConversation ID: {conversation_id}\nOrder ID: {order_id}\nUser ID: {user_id}",
            tools=SUPPORT_TOOLS,
            messages=conversation_messages
        )

        # Identify tool requests.
        tool_calls = [
            block for block in response.content
            if block.type == "tool_use"
        ]

        # If there are no tool requests, return the text.
        if not tool_calls:
            text_blocks = [
                block.text for block in response.content
                if block.type == "text"
            ]

            return "\n".join(text_blocks)

        # Preserve Gemini's tool request in the conversation.
        conversation_messages.append({
            "role": "assistant",
            "content": response.content
        })

        # Execute each requested Python tool.
        tool_results = []

        for tool_call in tool_calls:
            try:
                result = execute_tool(
                    tool_call.name,
                    tool_call.input
                )

                if result is None:
                    result = {"error": "Tool returned no result."}

            except Exception:
                result = {
                    "error": "The requested information could not be retrieved."
                }

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tool_call.id,
                "content": result
            })

        # Send tool results back to Gemini.
        conversation_messages.append({
            "role": "user",
            "content": tool_results
        })

    return "I'm sorry, I couldn't complete your request. Please try again."

    