
from langchain_core.tools import tool

from .tools import (
    get_order_details as _get_order_details,
    get_refund_history as _get_refund_history,
    check_delivery_status as _check_delivery_status,
    get_customer_risk_profile as _get_customer_risk_profile,
    search_knowledge_base as _search_knowledge_base,
)


# --------------------------------------------------
# 1. GET ORDER DETAILS
# --------------------------------------------------

@tool
def get_order_details(order_id: int) -> dict:
    """
    Get order information using an order ID.

    Returns product name, amount, status, carrier,
    tracking number, delivery address, and order date.
    """

    return _get_order_details(order_id)


# --------------------------------------------------
# 2. GET REFUND HISTORY
# --------------------------------------------------

@tool
def get_refund_history(order_id: int) -> dict:
    """
    Get refund history for a specific order using its order ID.
    """

    return _get_refund_history(order_id)


# --------------------------------------------------
# 3. CHECK DELIVERY STATUS
# --------------------------------------------------

@tool
def check_delivery_status(
    tracking_number: str,
    carrier: str,
) -> dict:
    """
    Check delivery information using a tracking number
    and carrier.
    """

    return _check_delivery_status(
        tracking_number,
        carrier,
    )


# --------------------------------------------------
# 4. SEARCH KNOWLEDGE BASE
# --------------------------------------------------

@tool
def search_knowledge_base(query: str) -> dict:
    """
    Search the company knowledge base for relevant information
    about products, services, delivery, refunds, returns,
    policies, troubleshooting, and frequently asked questions.
    """

    return _search_knowledge_base(query)


# --------------------------------------------------
# 5. GET CUSTOMER RISK PROFILE
# --------------------------------------------------

@tool
def get_customer_risk_profile(user_id: int) -> dict:
    """
    Retrieve a customer's risk profile, including orders,
    refunds, recent refunds, and refund ratio.
    """

    return _get_customer_risk_profile(user_id)
