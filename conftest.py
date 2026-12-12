import pytest
from django.core.cache import cache
from django.urls import get_resolver


@pytest.fixture(autouse=True)
def _temporary_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture(autouse=True)
def _clear_throttling():
    cache.clear()


@pytest.fixture(autouse=True, scope="session")
def _load_urls():
    # O DRF guarda time.time ao ser importado; se isso ocorrer num freeze_time, os limites
    # da API passam a usar o relógio falso. Carregar as URLs aqui importa tudo antes.
    get_resolver().resolve("/health/")
