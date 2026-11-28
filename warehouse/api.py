from datetime import timedelta

from django.contrib.auth import authenticate, password_validation
from django.core.exceptions import ValidationError
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.db import IntegrityError, connection, transaction
from django.urls import path
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from .models import CAPACITY, GRID, STORAGE, Occupancy, Pallet, Shuttle, User

ADMIN = User.Role.ADMIN
AUDITOR = User.Role.AUDITOR
TECHNICIAN = User.Role.TECHNICIAN
PALLET_FIELDS = ("id", "location", "pallet_number", "barcode", "product", "quantity")


def require_role(request, *roles):
    if request.user.role not in roles:
        raise PermissionDenied()


def account_data(user):
    return {"id": user.pk, "username": user.username, "role": user.role, "is_active": user.is_active}


def conflict(message):
    return Response({"detail": message}, status=409)


class LoginInput(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class LoadInput(serializers.Serializer):
    location = serializers.ChoiceField(choices=STORAGE)
    pallet_number = serializers.CharField(max_length=64)
    barcode = serializers.CharField(max_length=64)
    product = serializers.CharField(max_length=120)
    quantity = serializers.IntegerField(min_value=1, max_value=2147483647)


class UnloadInput(serializers.Serializer):
    location = serializers.ChoiceField(choices=STORAGE)
    pallet_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)


class CreateAccountInput(serializers.Serializer):
    username = serializers.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    role = serializers.ChoiceField(choices=[AUDITOR, TECHNICIAN])
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class UpdateAccountInput(serializers.Serializer):
    role = serializers.ChoiceField(choices=[AUDITOR, TECHNICIAN], required=False)
    password = serializers.CharField(max_length=128, trim_whitespace=False, required=False)
    is_active = serializers.BooleanField(required=False)


def check_password(password, user):
    try:
        password_validation.validate_password(password, user)
    except ValidationError as error:
        raise serializers.ValidationError({"password": error.messages}) from error


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return Response({"status": "ok"})


class LoginThrottle(ScopedRateThrottle):
    scope_attr = "throttle_scope"

    def allow_request(self, request, view):
        view.throttle_scope = "login"
        return super().allow_request(request, view)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login(request):
    form = LoginInput(data=request.data)
    form.is_valid(raise_exception=True)
    with transaction.atomic():
        user = User.objects.select_for_update().filter(username=form.validated_data["username"]).first()
        authenticated = authenticate(request._request, **form.validated_data)
        if user is None or authenticated is None:
            return Response({"detail": "Invalid username or password."}, status=401)
        token, _ = Token.objects.get_or_create(user=authenticated)
    return Response({"token": token.key, "user": account_data(authenticated)})


@api_view(["POST"])
def logout(request):
    request.auth.delete()
    return Response(status=204)


@api_view(["GET"])
def me(request):
    return Response(account_data(request.user))


@never_cache
@api_view(["GET"])
def warehouse_map(request):
    stock = {row["location"]: row for row in Pallet.objects.values(*PALLET_FIELDS)}
    return Response({"locations": [
        {"location": location, "state": "transfer" if location == "A1" else
         "occupied" if location in stock else "free", "pallet": stock.get(location)}
        for location in GRID
    ]})


def lock_stock():
    # Both stock workflows acquire the same row before touching stock.
    if not Shuttle.objects.select_for_update().filter(pk="SH-01").first():
        raise NotFound("Seed the warehouse before operating stock.")


def record_occupancy():
    Occupancy.objects.create(recorded_at=timezone.now(), occupied=Pallet.objects.count())


@api_view(["POST"])
def load(request):
    require_role(request, ADMIN, TECHNICIAN)
    form = LoadInput(data=request.data)
    form.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            lock_stock()
            pallet = Pallet.objects.create(**form.validated_data)
            record_occupancy()
    except IntegrityError:
        return conflict("Location, pallet number or barcode is already in use.")
    return Response({field: getattr(pallet, field) for field in PALLET_FIELDS}, status=201)


@api_view(["POST"])
def unload(request):
    require_role(request, ADMIN, TECHNICIAN)
    form = UnloadInput(data=request.data)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    with transaction.atomic():
        lock_stock()
        pallet = Pallet.objects.filter(pk=data["pallet_id"], location=data["location"]).first()
        if pallet is None:
            return conflict("That pallet is no longer at this location. Refresh the warehouse map.")
        pallet.delete()
        record_occupancy()
    return Response(status=204)


@api_view(["GET"])
def shuttle(request):
    row = Shuttle.objects.filter(pk="SH-01").values("identifier", "status", "battery_percentage").first()
    if row is None:
        raise NotFound("Shuttle has not been seeded.")
    return Response(row)


@api_view(["GET"])
def dashboard(request):
    require_role(request, ADMIN, AUDITOR)
    today = timezone.localdate()
    pallets = list(Pallet.objects.order_by("location").values(*PALLET_FIELDS))
    history = []
    for days_ago in range(6, 0, -1):
        day = today - timedelta(days=days_ago)
        closing = Occupancy.objects.filter(recorded_at__date__lte=day).order_by("-recorded_at", "-pk").first()
        count = closing.occupied if closing else 0
        history.append({"date": day, "occupied": count, "free": CAPACITY - count,
                        "source": "sample" if closing and closing.sample else "recorded" if closing else "no_data"})
    occupied = len(pallets)
    history.append({"date": today, "occupied": occupied, "free": CAPACITY - occupied, "source": "live"})
    return Response({"capacity": CAPACITY, "occupied": occupied, "free": CAPACITY - occupied,
                     "history": history, "pallets": pallets})


@api_view(["GET", "POST"])
def users(request):
    require_role(request, ADMIN)
    if request.method == "GET":
        return Response([account_data(user) for user in User.objects.order_by("username")])
    form = CreateAccountInput(data=request.data)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    check_password(data["password"], User(username=data["username"]))
    try:
        with transaction.atomic():
            user = User.objects.create_user(**data)
    except IntegrityError:
        return conflict("Username already exists.")
    return Response(account_data(user), status=201)


@api_view(["PATCH"])
def user_detail(request, user_id):
    require_role(request, ADMIN)
    form = UpdateAccountInput(data=request.data)
    form.is_valid(raise_exception=True)
    changes = form.validated_data
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=user_id).first()
        if user is None:
            raise NotFound()
        if user.role == ADMIN and ({"role", "is_active"} & changes.keys()):
            raise PermissionDenied("Administrator roles and access are managed outside this endpoint.")
        if "password" in changes:
            check_password(changes["password"], user)
            user.set_password(changes["password"])
        for field in ("role", "is_active"):
            if field in changes:
                setattr(user, field, changes[field])
        user.save()
        if changes:
            Token.objects.filter(user=user).delete()
    return Response(account_data(user))


urlpatterns = [
    path("health/", health),
    path("api/auth/login/", login),
    path("api/auth/logout/", logout),
    path("api/auth/me/", me),
    path("api/map/", warehouse_map),
    path("api/stock/load/", load),
    path("api/stock/unload/", unload),
    path("api/shuttle/", shuttle),
    path("api/dashboard/", dashboard),
    path("api/users/", users),
    path("api/users/<int:user_id>/", user_detail),
]
