
from django.db import models
from django.contrib.auth.models import User
from orders.models import Order


class Conversation(models.Model):

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="conversations"
    )

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="conversations"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Conversation"
        verbose_name_plural = "Conversations"

    def __str__(self):
        return (
            f"Conversation #{self.id} - "
            f"{self.user.username} / Order #{self.order.id}"
        )

    @property
    def manager_involved(self):
        return self.agentlogs.filter(
            event_type="manager"
        ).exists()

    @property
    def risk_assessed(self):
        return self.agentlogs.filter(
            event_type="risk"
        ).exists()

    @property
    def total_messages(self):
        return self.messages.count()

    @property
    def total_agent_logs(self):
        return self.agentlogs.count()


class Message(models.Model):

    ROLE_CHOICES = [
        ("user", "User"),
        ("assistant", "Assistant"),
    ]

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages"
    )

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES
    )

    content = models.TextField()

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Message"
        verbose_name_plural = "Messages"

    def __str__(self):
        return f"{self.role}: {self.content[:50]}"


class AgentLog(models.Model):

    EVENT_CHOICES = [
        ("support", "Support Agent"),
        ("tool_call", "Tool Call"),
        ("tool_result", "Tool Result"),
        ("manager", "Manager Agent"),
        ("risk", "Risk Agent"),
        ("final", "Final Reply"),
    ]

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="agentlogs"
    )

    event_type = models.CharField(
        max_length=20,
        choices=EVENT_CHOICES
    )

    message = models.TextField()

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Agent Log"
        verbose_name_plural = "Agent Logs"

    def __str__(self):
        return (
            f"[{self.event_type}] - "
            f"{self.message[:40]}"
        )
