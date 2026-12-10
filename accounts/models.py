import uuid

from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class Rider(models.Model):
    LEVELS = (
        (1, "Новичок"),
        (2, "Первые повороты"),
        (3, "Уверенное катание"),
        (4, "Продвинутый райдер"),
        (5, "Эксперт"),
    )

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rider")
    level = models.PositiveSmallIntegerField(choices=LEVELS, default=1)
    onboarded = models.BooleanField(default=False)
    assessment = models.JSONField(default=dict, blank=True)
    passkey_handle = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(level__range=(1, 5)), name="rider_level_range")]


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_rider(sender, instance, created, raw, using, **kwargs):
    if created and not raw:
        Rider.objects.using(using).get_or_create(user=instance)


class Passkey(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="passkeys")
    credential_id = models.CharField(max_length=1364, unique=True)
    public_key = models.BinaryField()
    sign_count = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class PasskeyChallenge(models.Model):
    class Purpose(models.TextChoices):
        LOGIN = "login"
        REGISTER = "register"

    challenge = models.CharField(max_length=86, primary_key=True)
    session_fingerprint = models.CharField(max_length=64)
    purpose = models.CharField(max_length=8, choices=Purpose)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True)
    expires_at = models.DateTimeField(db_index=True)
