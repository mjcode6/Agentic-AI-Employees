from langchain.tools import tool
from .tools import (
    get_order_details as _get_order_details,
    get_refund_history as _get_refund_history,
    check_delivery_status as _check_delivery_status,
    get_customer_risk_profile as _get_customer_risk_profile,
    search_knowledge_base as _search_knowledge_base
    )



@tool
def get_order_details(order_id: int) -> dict:
    """ Get order information using an order ID. 
                Returns product name, amount, status, carrier, 
                tracking number, delivery address, and order date."""
    return _get_order_details(order_id)
                
                
@tool              
def get_refund_history(user_id: int) -> dict:
    """  Get refund history for a customer using their user ID."""
    
    return _get_refund_history(user_id)

@tool
def check_delivery_status(tracking_number: str, carrier: str) -> dict:
    """ Check delivery information using a tracking number 
        and carrier."""
    return _check_delivery_status(tracking_number,carrier )

@tool
def search_knowledge_base(query: str) -> dict:
    """  Search the company knowledge base for relevant information 
        about products, services, delivery, refunds, returns, 
        policies, troubleshooting and frequently asked questions. 
        Use this tool when you need information from company 
        documentation to answer the customer's question."""
    return  _search_knowledge_base(query)


@tool
def get_customer_risk_profile(user_id: int) -> dict:
    """ Retrieve a customer's risk profile, including 
        orders, refunds, recent refunds, and refund ratio."""
        
    return _get_customer_risk_profile(user_id)


