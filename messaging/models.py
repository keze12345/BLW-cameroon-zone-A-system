from django.conf import settings
from django.db import models


class Message(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    title = models.CharField(max_length=120)
    audience = models.CharField(max_length=150)
    body = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.title


class Recipient(models.Model):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="recipients")
    person = models.ForeignKey("people.Person", on_delete=models.CASCADE, related_name="+")
    phone = models.CharField(max_length=24)
    text = models.TextField()
    sent_at = models.DateTimeField("WhatsApp opened", null=True, blank=True)

    class Meta:
        ordering = ["person__first_name", "person__last_name"]
