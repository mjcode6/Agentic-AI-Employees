
import queue
import threading


# Stores active subscribers for each conversation.
# Example:
# {
#     5: [queue_1, queue_2],
#     24: [queue_3]
# }

subscribers = {}

# Protect shared subscriber data from concurrent access.
subscribers_lock = threading.RLock()


# Sentinel event used to indicate that a conversation request is finished.
DONE = {"type": "done"}


def subscribe(conversation_id):
    """
    Register a new browser connection for a conversation.
    """

    subscriber_queue = queue.Queue()

    with subscribers_lock:

        if conversation_id not in subscribers:
            subscribers[conversation_id] = []

        subscribers[conversation_id].append(subscriber_queue)

    return subscriber_queue


def unsubscribe(conversation_id, subscriber_queue):
    """
    Remove a browser connection from a conversation.
    """

    with subscribers_lock:

        conversation_subscribers = subscribers.get(conversation_id)

        if not conversation_subscribers:
            return

        if subscriber_queue in conversation_subscribers:
            conversation_subscribers.remove(subscriber_queue)

        if not conversation_subscribers:
            del subscribers[conversation_id]


def publish(conversation_id, event):
    """
    Send an event to all active browser connections
    subscribed to the specified conversation.
    """

    with subscribers_lock:

        conversation_subscribers = list(
            subscribers.get(conversation_id, [])
        )

    for subscriber_queue in conversation_subscribers:

        subscriber_queue.put(event)
