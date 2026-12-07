import multiprocessing
import shutil
import subprocess
import tempfile

import pytest
from django.core.cache import cache
from django.http import HttpResponse

from umap.models import Map

from .base import (
    DataLayerFactory,
    LicenceFactory,
    MapFactory,
    TeamFactory,
    TileLayerFactory,
    UserFactory,
)

TMP_ROOT = tempfile.mkdtemp()


def pytest_addoption(parser):
    parser.addoption(
        "--update-screenshots",
        action="store_true",
        default=False,
        help="Write screenshot baselines instead of comparing against them.",
    )


def pytest_configure(config):
    # Ugly but make asgi_live_server work, otherwise Daphne will use a spawn process
    # (since python 3.14) and thus start a fresh Django without default settings
    multiprocessing.set_start_method("fork", force=True)
    from django.conf import settings

    settings.MEDIA_ROOT = TMP_ROOT


def pytest_runtest_teardown():
    shutil.rmtree(TMP_ROOT, ignore_errors=True)
    cache.clear()


@pytest.fixture(scope="session", autouse=True)
def run_global_setup():
    subprocess.run(["npm", "run", "build:prod"])
    yield


@pytest.fixture
def team():
    return TeamFactory()


@pytest.fixture
def user():
    return UserFactory(password="123123")


@pytest.fixture
def user2():
    return UserFactory(username="Averell", password="456456")


@pytest.fixture
def licence():
    return LicenceFactory()


@pytest.fixture
def map(licence, tilelayer):
    user = UserFactory(username="Gabriel", password="123123")
    return MapFactory(owner=user, licence=licence)


@pytest.fixture
def openmap(map):
    map.edit_status = Map.ANONYMOUS
    map.save()
    return map


@pytest.fixture
def anonymap(map):
    map.owner = None
    map.save()
    return map


@pytest.fixture
def cookieclient(client, map):
    key, value = map.signed_cookie_elements
    response = HttpResponse()
    response.set_signed_cookie(key, value)
    client.cookies[key] = response.cookies[key].value
    return client


@pytest.fixture
def allow_anonymous(settings):
    settings.UMAP_ALLOW_ANONYMOUS = True


@pytest.fixture
def datalayer(map):
    return DataLayerFactory(map=map)


@pytest.fixture
def tilelayer():
    return TileLayerFactory()


@pytest.fixture
def fake_request(rf):
    return rf.get("/")
