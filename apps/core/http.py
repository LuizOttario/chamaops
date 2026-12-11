from django.http import HttpRequest


def is_htmx(request: HttpRequest) -> bool:
    # Ao voltar no histórico, o HTMX pede a página inteira.
    headers = request.headers
    return "HX-Request" in headers and "HX-History-Restore-Request" not in headers
