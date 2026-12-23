from django.shortcuts import get_object_or_404, render

from support.models import Conversation
from .models import Order, RefundRequest
from django.contrib.auth.decorators import login_required

# Create your views here.
@login_required
def orders_list(request):
    orders = Order.objects.filter(user=request.user)  # Filter orders by the logged-in user
    context = {
        'orders': orders
    }
    return render(request, 'orders_list.html', context)

def order_detail(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)  # Ensure the order belongs to the logged-in user
    # get refund history for the order
    refunds = RefundRequest.objects.filter(order=order)  # Get refund requests for the order, ordered by creation date
    
    try:
        conversation = Conversation.objects.get(user=request.user, order=order)
        previous_messages = conversation.messages.order_by('created_at')
    except Conversation.DoesNotExist:
            conversation = None
            previous_messages = []
    context = {
        'order': order,
        'refunds': refunds,
        'conversation': conversation,
        'previous_messages': previous_messages  
    }
    return render(request, 'order_detail.html', context)