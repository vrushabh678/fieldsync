from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone

# 1. CUSTOM USER MODEL
# We extend AbstractUser instead of using a Profile model because 
# it keeps everything in one table. We add a "role" field to separate 
# managers from field agents (v1 had no auth at all).
class User(AbstractUser):
    ROLE_CHOICES = (
        ('manager', 'Manager'),
        ('field_agent', 'Field Agent'),
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='field_agent')

    def __str__(self):
        return f"{self.username} ({self.role})"

# 2. OUTLET MODEL
# Replaces v1's hardcoded OUTLET_COORDS dictionary. 
# We store lat/lng so the server can calculate distance for geofencing.
class Outlet(models.Model):
    name = models.CharField(max_length=255)
    latitude = models.FloatField()
    longitude = models.FloatField()
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

# 3. DEPOT MODEL
# The route start point. Kept separate from Outlet because a rep 
# never "checks in" at a depot, but the route planner needs it.
class Depot(models.Model):
    name = models.CharField(max_length=255)
    latitude = models.FloatField()
    longitude = models.FloatField()

    def __str__(self):
        return self.name

# 4. VISIT MODEL
class Visit(models.Model):
    STATUS_CHOICES = (
        ('planned', 'Planned'),
        ('completed', 'Completed'),
        ('missed', 'Missed'),
        ('skipped', 'Skipped'),
    )
    agent = models.ForeignKey(User, on_delete=models.CASCADE, related_name='visits')
    outlet = models.ForeignKey(Outlet, on_delete=models.CASCADE, related_name='visits')
    planned_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='planned')
    review_status = models.CharField(max_length=20, default="none")
    fraud_risk = models.PositiveSmallIntegerField(null=True, blank=True)
    fraud_reason = models.TextField(blank=True, default="")
    reviewed_by = models.CharField(max_length=100, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    
    # --- NEW AUTOMATION FIELDS ---
    review_status = models.CharField(
        max_length=20,
        choices=[("none", "None"), ("pending_review", "Pending Review"), ("approved", "Approved"), ("rejected", "Rejected")],
        default="none",
    )
    fraud_risk = models.PositiveSmallIntegerField(null=True, blank=True)
    fraud_reason = models.TextField(blank=True, default="")
    reviewed_by = models.CharField(max_length=100, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('agent', 'outlet', 'planned_date')
        indexes = [models.Index(fields=['planned_date', 'agent'])]

    def __str__(self):
        return f"{self.agent.username} -> {self.outlet.name} on {self.planned_date}"

# 5. CHECKIN MODEL
# The actual GPS event. distance_m is computed at save time to fix 
# v1 bug #2 (no check-in validation). Storing it makes the geofence 
# decision auditable later.
class CheckIn(models.Model):
    STATUS_CHOICES = (
        ('accepted', 'Accepted'),
        ('flagged', 'Flagged'),
        ('rejected', 'Rejected'),
    )
    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name='checkins', null=True, blank=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    accuracy_m = models.FloatField(null=True, blank=True)
    distance_m = models.FloatField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='accepted')
    checked_in_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)

    class Meta:
        indexes = [models.Index(fields=['status'])]

    def __str__(self):
        return f"CheckIn by {self.visit.agent.username if self.visit else 'Unknown'} at {self.checked_in_at}"