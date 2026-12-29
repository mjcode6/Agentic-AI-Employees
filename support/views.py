from multiprocessing import context

from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404
import json
from django.http import JsonResponse, StreamingHttpResponse
import time

from orders.models import Order
from support.agents import run_support_agent
from support.langchain_agents import run_support_agent_langchain
from .event_queue import publish, subscribe, unsubscribe
from support.models import Conversation, Message
from django.contrib.admin.views.decorators import staff_member_required




# Create your views here.

def chat(request, order_id):
    if request.method == 'POST':
        data = json.loads(request.body)
        user_message = data.get('message')
        
        if not user_message:
            return JsonResponse({'error': 'No message provided'}, status=400)
        
        order = get_object_or_404(Order, id=order_id, user=request.user)
        
        conversation, created = Conversation.objects.get_or_create(user=request.user, order=order)
        
        Message.objects.create(conversation=conversation, role='user', content=user_message)
        
        event = {"type": "user_message", "message": "user_message" , "name": request.user.first_name}
        publish(conversation.id, event)
        
        # send user message and conversation to LLM
       # replay = run_support_agent(user_message, conversation.id, order.id, request.user.id)
        
        replay = run_support_agent_langchain(user_message,conversation.id,order.id,request.user.id)
        
        # store the LLM replay
        Message.objects.create(conversation=conversation, role='assistant', content=replay)

        
       # time.sleep(2)  # Simulate delay
        return JsonResponse({"reply": replay})
@staff_member_required    
def dashboard(request):
    conversations = Conversation.objects.all().order_by('-created_at')
    context = {
        'conversations': conversations,
        
    }
    return render(request, 'support/dashboard.html', context)

@staff_member_required
def conversation_detail(request, conversation_id):
    conversation = get_object_or_404(Conversation, id=conversation_id)
    messages = conversation.messages.all().order_by('created_at')
    agent_logs = conversation.agent_logs.all().order_by('created_at')
    
    context = {
        'conversation': conversation,
        'messages': messages,
        'agent_logs': agent_logs,
    }
    
    return render(request, 'support/conversation_detail.html', context)

@staff_member_required
def conversation_stream(request, conversation_id):

    def event_stream():
        q = subscribe(conversation_id)

        try:
            while True:
                event = q.get()

                yield f"data: {json.dumps(event)}\n\n"

                if event.get("type") == "done":
                    break

        finally:
            unsubscribe(conversation_id, q)

    response = StreamingHttpResponse(
        event_stream(),
        content_type="text/event-stream"
    )

    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"

    return response