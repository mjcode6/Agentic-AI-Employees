import queue

subscribers = {}

DONE = {
    "type": "done",
    "message": "No more events."
}


def subscribe(conversation_id):
    q = queue.Queue()

    if conversation_id not in subscribers:
        subscribers[conversation_id] = []

    subscribers[conversation_id].append(q)

    return q


def unsubscribe(conversation_id, q):
    if conversation_id in subscribers:
        if q in subscribers[conversation_id]:
            subscribers[conversation_id].remove(q)

        if not subscribers[conversation_id]:
            del subscribers[conversation_id]


def publish(conversation_id, event):
    if conversation_id in subscribers:
        for q in list(subscribers[conversation_id]):
            q.put(event)