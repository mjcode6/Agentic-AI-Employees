from django.http import JsonResponse
from django.shortcuts import render
import json
from django.http import JsonResponse
import time

# Create your views here.
def chat(request, order_id):
    if request.method == 'POST':
        data = json.loads(request.body)
        user_message = data.get('message')
        
        if not user_message:
            return JsonResponse({'error': 'No message provided'}, status=400)
        
        time.sleep(2)  # Simulate delay
        return JsonResponse({"reply": "Hello! I can help you with your order."})