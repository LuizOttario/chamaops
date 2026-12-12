# Carrega o Celery junto com o Django, para que `.delay()` use a configuração do projeto.
from .celery import app as celery_app

__all__ = ["celery_app"]
