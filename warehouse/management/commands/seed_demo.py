import os
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token

from warehouse.models import Occupancy, Pallet, Shuttle, User


class Command(BaseCommand):
    help = "Set up local or hosted demo accounts, shuttle and sample warehouse data."

    def handle(self, *args, **options):
        accounts = []
        for role in User.Role:
            prefix = f"EVAL_{role.upper()}"
            username = os.getenv(f"{prefix}_USERNAME", "")
            password = os.getenv(f"{prefix}_PASSWORD", "")
            if not username or len(username) > 150 or not password or len(password) > 128:
                raise CommandError(f"Supply valid {prefix}_USERNAME and {prefix}_PASSWORD values.")
            try:
                UnicodeUsernameValidator()(username)
            except ValidationError as error:
                raise CommandError(f"Invalid {prefix}_USERNAME.") from error
            accounts.append((role, username, password))
        if len({username for _, username, _ in accounts}) != len(accounts):
            raise CommandError("Demo usernames must be distinct.")

        with transaction.atomic():
            for role, username, password in accounts:
                user, created = User.objects.get_or_create(username=username, defaults={"role": role})
                changed = created or user.role != role or not user.is_active or not user.check_password(password)
                if changed:
                    user.role, user.is_active = role, True
                    user.set_password(password)
                    user.save()
                    Token.objects.filter(user=user).delete()

            _, created = Shuttle.objects.get_or_create(
                pk="SH-01", defaults={"status": "idle", "battery_percentage": 86},
            )
            if created:
                if not Pallet.objects.exists():
                    for index, (location, product, quantity) in enumerate([
                        ("B2", "Packing tape", 48), ("D3", "Shipping cartons", 24),
                        ("E5", "Label rolls", 36),
                    ], 1):
                        Pallet.objects.create(location=location, product=product, quantity=quantity,
                                              pallet_number=f"DEMO-{index}", barcode=f"9000000{index}")
                if not Occupancy.objects.exists():
                    today = timezone.localdate()
                    for days_ago, count in zip(range(6, 0, -1), (4, 6, 5, 7, 4, 3)):
                        day = today - timedelta(days=days_ago)
                        Occupancy.objects.create(
                            recorded_at=timezone.make_aware(datetime.combine(day, time(23, 59))),
                            occupied=count, sample=True,
                        )
                Occupancy.objects.create(recorded_at=timezone.now(), occupied=Pallet.objects.count())
        self.stdout.write(self.style.SUCCESS("Demo setup complete."))
