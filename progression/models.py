from django.conf import settings
from django.db import models


class RiderSkill(models.Model):
    class Status(models.TextChoices):
        WORKING = "working", "В работе"
        MASTERED = "mastered", "Освоен"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rider_skills")
    slug = models.SlugField(max_length=56)
    status = models.CharField(max_length=8, choices=Status.choices)
    mastered_at = models.DateTimeField(null=True, blank=True)
    ride = models.ForeignKey("journal.Ride", on_delete=models.SET_NULL, null=True, blank=True, related_name="rider_skills")
    shared_with_trip = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("user", "slug"), name="progression_unique_user_skill")]


class SkillWitness(models.Model):
    skill = models.ForeignKey(RiderSkill, on_delete=models.CASCADE, related_name="witnesses")
    witness = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="skill_witnesses")
    requested = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("skill", "witness"), name="progression_unique_skill_witness")]
