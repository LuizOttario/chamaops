from django.contrib.auth.decorators import login_not_required
from django.core.cache import cache
from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from redis import RedisError


def home(request: HttpRequest) -> HttpResponse:
    return redirect("queue" if request.user.is_support else "my-tickets")


@login_not_required
def health(request: HttpRequest) -> JsonResponse:
    checks = {"database": "ok", "redis": "ok"}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        checks["database"] = "error"
    try:
        # O Redis é a fila do Celery e o cache dos limites da API.
        cache.set("health", "ok", timeout=5)
    except RedisError:
        checks["redis"] = "error"
    return JsonResponse(checks, status=503 if "error" in checks.values() else 200)
