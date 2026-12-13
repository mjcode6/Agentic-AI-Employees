from .gemini_client import Anthropic
from django.conf import settings
from .tools import get_order_details, get_refund_history, check_delivery_status
from .models import Conversation, Message, AgentLog

client = Anthropic(
    api_key=settings.GEMINI_API_KEY
)

# support system prompt for the AI agent
SUPPORT_SYSTEM_PROMPT = """ 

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
def run_support_agent(user_message, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)
    
    conversation_messages = []
    for msg in conv.messages.order_by("created_at"):
        conversation_messages.append({"role": msg.role, "content": msg.content})
        
    # send this conversation to LLM
    
    response = client.messages.create(
    model=settings.GEMINI_MODEL,
    max_tokens=1024,
    system=SUPPORT_SYSTEM_PROMPT,
    tools=SUPPORT_TOOLS,
    messages=conversation_messages
)
    
    final_text = response.content[0].text
    
    return final_text
    