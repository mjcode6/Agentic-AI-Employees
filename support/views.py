
import json

from django.http import JsonResponse, StreamingHttpResponse
from django.shortcuts import render, get_object_or_404
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST

from orders.models import Order
from support.models import Conversation, Message
from support.langchain_agents import run_support_agent_langchain
from .event_queue import publish, subscribe, unsubscribe


@login_required
@require_POST
def chat(request, order_id):

    # Validate incoming JSON
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Invalid JSON data."},
            status=400
        )

    user_message = data.get("message", "").strip()

    if not user_message:
        return JsonResponse(
            {"error": "Message cannot be empty."},
            status=400
        )

    # Retrieve the customer's order
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user
    )

    # Get or create conversation
    conversation, created = Conversation.objects.get_or_create(
        user=request.user,
        order=order
    )

    # Save customer message
    Message.objects.create(
        conversation=conversation,
        role="user",
        content=user_message
    )

    # Notify dashboard
    publish(conversation.id, {
        "type": "user_message",
        "message": user_message,
        "name": request.user.first_name
    })

    # Execute AI Support Agent
    try:
        reply = run_support_agent_langchain(
            user_message,
            conversation.id,
            order.id,
            request.user.id
        )

        if not reply:
            reply = (
                "I couldn't generate a response. "
                "Please try again."
            )

    except Exception as error:

        print("SUPPORT AGENT ERROR:", str(error))

        reply = (
            "Sorry, something went wrong while processing "
            "your request. Please try again."
        )

    # Save AI response
    Message.objects.create(
        conversation=conversation,
        role="assistant",
        content=reply
    )

    # Notify dashboard
    publish(conversation.id, {
        "type": "final",
        "message": reply
    })

    publish(conversation.id, {
        "type": "done"
    })

    return JsonResponse({
        "reply": reply,
        "conversation_id": conversation.id
    })


@staff_member_required
def dashboard(request):

    conversations = (
        Conversation.objects
        .select_related("user", "order")
        .all()
        .order_by("-created_at")
    )

    context = {
        "conversations": conversations
    }

    return render(
        request,
        "support/dashboard.html",
        context
    )


@staff_member_required
def conversation_detail(request, conversation_id):

    conversation = get_object_or_404(
        Conversation.objects.select_related("user", "order"),
        id=conversation_id
    )

    # Retrieve conversation messages
    messages = (
        conversation.messages
        .all()
        .order_by("created_at")
    )

    # IMPORTANT: Correct related name
    agent_logs = (
        conversation.agentlogs
        .all()
        .order_by("created_at")
    )

    context = {
        "conversation": conversation,
        "messages": messages,
        "agent_logs": agent_logs
    }

    return render(
        request,
        "support/conversation_detail.html",
        context
    )


@staff_member_required
def conversation_stream(request, conversation_id):

    conversation = get_object_or_404(
        Conversation,
        id=conversation_id
    )

    def event_stream():

        q = subscribe(conversation.id)

        try:
            while True:

                event = q.get()

                yield f"data: {json.dumps(event)}\n\n"

                if event.get("type") == "done":
                    break

        finally:
            unsubscribe(conversation.id, q)

    response = StreamingHttpResponse(
        event_stream(),
        content_type="text/event-stream"
    )

    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"

    return response
