from json import tool
from unittest import result

from django.conf import settings
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent

from support.event_queue import publish
from .langchain_tools import get_order_details,get_refund_history,check_delivery_status,search_knowledge_base, get_customer_risk_profile
from .agents import SUPPORT_SYSTEM_PROMPT, MANAGER_SYSTEM_PROMPT, RISK_SYSTEM_PROMPT
from langgraph.checkpoint.memory import InMemorySaver
from .models import Conversation, AgentLog
from langchain.agents.middleware import wrap_tool_call
from .event_queue import publish, DONE



# initialize anthropic client
llm = ChatGoogleGenerativeAI(
    model=settings.GEMINI_MODEL,
    api_key=settings.GEMINI_API_KEY,
)

SUPPORT_TOOLS = [get_order_details,get_refund_history,check_delivery_status,search_knowledge_base]

checkpointer = InMemorySaver



def run_support_agent_langchain(user_message,conversation_id,order_id,user_id):
    
    conv = Conversation.objects.get(id=conversation_id)
    @tool
    def escalate_to_manager(case_summary: str) -> dict:
        """Escalate a complex or unresolved customer case 
                to the Manager Agent."""
        return run_manager_agent_langchain(case_summary, conversation_id)
    
    
    config = {"configurable": {"thread_id": str(conversation_id)}}
    
    contextual_message = f"context: this conversation about order {order_id}, user: {user_id}. {user_message}"
    @wrap_tool_call
    def log_tool_calls_middleware(request,handler):
        print("tool call about happening")
        AgentLog.objects.create(Conversation=conv,event_type="tool_result", message=f"calling {tool_name} with {tool_args}")
        
        tool_name = request.tool_call["name"]
        tool_args = request.tool_call["args"]
        
        event = {"type":"tool_call", "message": f"calling toll {tool_name} with {tool_args}"}
        publish(conversation_id,event)
        result = handler(request) # this is where tools are get excuteed
        print("tool call finished")
        
        event = {"type":"tool_call", "message": f"calling toll {tool_name} with {str(result.content)}"}
        publish(conversation_id,event)
        AgentLog.objects.create(Conversation=conv,event_type="tool_call", message=f"calling {tool_name} with {str(result.content)[:200]}")

        return result
    support_agent = create_agent(
    model=llm,
    tools=SUPPORT_TOOLS + [escalate_to_manager],
    system_prompt=SUPPORT_SYSTEM_PROMPT,
    checkpointer=checkpointer,
    middleware= [log_tool_calls_middleware]
)
    result = support_agent.invoke(
    {"messages": [{"role": "user", "content": user_message}]},
    
    
    config=config,
)

    
    final_replay = result["messages"][-1].content
    
    event = {"type":"final", "message": final_replay}
    publish(conversation_id,event)
    
    # save final replay agent log
    AgentLog.objects.create(Conversation=conv, event_type="final",message=final_replay)
    publish(conversation_id,DONE)
    return final_replay


def run_manager_agent_langchain(case_summary, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)
    @tool
    def asses_fraud_risk(user_id: int)-> dict:
        """ Request a customer risk assessment based on 
                    their transaction and refund history."""
                    
        return run_risk_agent_langchain(user_id,conversation_id)
    
        
    
    event = {"type": "manager", "message": f"case received for review: {case_summary[:200]}"}
    publish(conversation_id, event)
    
    AgentLog.objects.create(conversation=conv, event_type="manager", message=f"case recived for review : {case_summary[:200]}")
   
    # middleware
    @wrap_tool_call
    def log_manager_tool_calls_middleware(request, handler):
        
        event = {"type": "manager", "message": "Consulting risk agent for fraud asssements"}
        publish(conversation_id, event)
            
        AgentLog.objects.create(conversation=conv, event_type="manager", message="consulting risk agent for fraud assements")
           
        # before excuting the tool
        result =  handler(request)
        
        # after exuting the tool*
        return result
        
   
    manager_agent = create_agent(
        model = llm,
        system_prompt=MANAGER_SYSTEM_PROMPT,
        tools=[asses_fraud_risk],
        middleware=[log_manager_tool_calls_middleware]
        
        
    )
    
    result = manager_agent.invoke({
        "messages": [{"role":"user", "content": case_summary}]
    })
     
    decision = result["messages"][-1].content
    event = {"type": "manager", "message": f"decision: {decision[:200]}"}
    publish(conversation_id, event)
    AgentLog.objects.create(conversation=conv, event_type="manager", message=f"decision : {decision[:200]}")
    return decision



def  run_risk_agent_langchain(user_id, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)
    
    event = {"type": "risk", "message": f"starting fraud assement{user_id}"}
    publish(conversation_id, event)
    
    @wrap_tool_call
    def log_risk_tool_calls_middleware(request, handler):
        tool_name = request.tool_call["name"]
        event = {"type": "risk", "message": f"calling {tool_name} to get customer risk profil"}
        publish(conversation_id, event)
                    
        AgentLog.objects.create(conversation=conv, event_type="risk", message=f"calling {tool_name}tool name to get customer risk profile")
                   
        result = handler(request)
        
        return result
    risk_agent = create_agent(
        model=llm,
        system_prompt=RISK_SYSTEM_PROMPT,
        tools= [get_customer_risk_profile],
    
    )
    
    result = risk_agent.invoke({
        "messages": [{"role":"user", "content": f"Risk assessment started for customer {user_id}."}]
    })
    verdict = result["messages"][-1].content
    event = {"type": "risk", "message": f"starting fraud assement{user_id}"}
    publish(conversation_id, event)
    
    AgentLog.objects.create(vonversation=conv, event_type="risk", messages=f"verdict: {verdict[:200]}")
        
   
    return verdict

