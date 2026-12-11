"""Regras que não dependem do banco."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

from apps.tickets.models import Level, Priority
from apps.tickets.priority import calculate_priority
from apps.tickets.transitions import can_reopen_at
from apps.tickets.validators import MAX_SIZE, validate_attachment

SAO_PAULO = ZoneInfo("America/Sao_Paulo")


@pytest.mark.parametrize(
    ("impact", "urgency", "expected"),
    [
        (Level.HIGH, Level.HIGH, Priority.P1),
        (Level.HIGH, Level.MEDIUM, Priority.P2),
        (Level.HIGH, Level.LOW, Priority.P3),
        (Level.MEDIUM, Level.HIGH, Priority.P2),
        (Level.MEDIUM, Level.MEDIUM, Priority.P3),
        (Level.MEDIUM, Level.LOW, Priority.P4),
        (Level.LOW, Level.HIGH, Priority.P3),
        (Level.LOW, Level.MEDIUM, Priority.P4),
        (Level.LOW, Level.LOW, Priority.P4),
    ],
)
def test_priority_matrix(impact, urgency, expected):
    assert calculate_priority(impact, urgency) == expected


@pytest.mark.parametrize(
    ("resolved", "now", "expected"),
    [
        # Sexta 11/12/2026: cinco dias úteis terminam na sexta seguinte.
        (datetime(2026, 12, 11, 9), datetime(2026, 12, 18, 23, 59), True),
        (datetime(2026, 12, 11, 9), datetime(2026, 12, 19, 0, 0), False),
        # Resolvido no sábado: a contagem começa na segunda.
        (datetime(2026, 12, 12, 9), datetime(2026, 12, 18, 12), True),
        (datetime(2026, 12, 12, 9), datetime(2026, 12, 21, 8), False),
    ],
)
def test_reopen_window_counts_business_days(resolved, now, expected):
    resolved, now = (moment.replace(tzinfo=SAO_PAULO) for moment in (resolved, now))
    assert can_reopen_at(resolved, now) is expected


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("tela.png", b"\x89PNG\r\n\x1a\nabc"),
        ("foto.JPG", b"\xff\xd8\xffabc"),
        ("nota.pdf", b"%PDF-1.7"),
        ("erro.log", b"linha 1"),
    ],
)
def test_valid_attachment(name, content):
    validate_attachment(ContentFile(content, name))


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("virus.exe", b"MZ", "Envie imagem"),
        ("sem-extensao", b"abc", "Envie imagem"),
        ("falsa.png", b"MZ", "não corresponde"),
        ("binario.txt", b"abc\x00", "não corresponde"),
        ("grande.txt", b"a" * (MAX_SIZE + 1), "5 MB"),
    ],
)
def test_invalid_attachment(name, content, message):
    with pytest.raises(ValidationError, match=message):
        validate_attachment(ContentFile(content, name))
