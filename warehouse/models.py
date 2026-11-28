from django.contrib.auth.models import AbstractUser
from django.db import models

GRID = tuple(f"{column}{row}" for row in range(1, 6) for column in "ABCDE")
STORAGE = GRID[1:]
CAPACITY = len(STORAGE)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        AUDITOR = "auditor", "Auditor"
        TECHNICIAN = "technician", "Technician"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.AUDITOR)


class Pallet(models.Model):
    location = models.CharField(max_length=2, unique=True)
    pallet_number = models.CharField(max_length=64, unique=True)
    barcode = models.CharField(max_length=64, unique=True)
    product = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(location__in=STORAGE), name="storage_location_only"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="positive_pallet_quantity"),
        ]


class Shuttle(models.Model):
    identifier = models.CharField(max_length=32, primary_key=True)
    status = models.CharField(max_length=32)
    battery_percentage = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(battery_percentage__lte=100), name="battery_at_most_100"),
        ]


class Occupancy(models.Model):
    recorded_at = models.DateTimeField(db_index=True)
    occupied = models.PositiveSmallIntegerField()
    sample = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(occupied__lte=CAPACITY), name="occupancy_within_capacity"),
        ]
