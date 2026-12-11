from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.tickets.exceptions import InvalidTransitionError, TicketError


def handle_error(error: Exception, context: dict) -> Response | None:
    """Traduz os erros de regra de negócio para HTTP."""
    if isinstance(error, TicketError):
        is_conflict = isinstance(error, InvalidTransitionError)
        error = APIException(str(error))
        error.status_code = status.HTTP_409_CONFLICT if is_conflict else status.HTTP_400_BAD_REQUEST
    return exception_handler(error, context)
