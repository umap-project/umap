import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from umap.models import TileLayer

from ..base import TileLayerFactory
from .helpers import TILE_HEADERS, colored_tile

pytestmark = pytest.mark.django_db

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def tilelayers():
    # Create one more TileLayer than what we display in the switcher (11 vs 10)
    TileLayerFactory(
        rank=1,
        name="OpenStreetMap",
        url_template="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    )
    TileLayerFactory(
        rank=2,
        name="Forte",
        url_template="https://{s}.forte.tiles.quaidorsay.fr/fr{r}/{z}/{x}/{y}.png",
    )
    TileLayerFactory(
        rank=3,
        name="Positron",
        url_template="https://cartodb-basemaps-{s}.global.ssl.fastly.net/light_all/{z}/{x}/{y}.png",
    )
    TileLayerFactory(
        rank=4,
        name="Humanitarian",
        url_template="//{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png",
    )
    TileLayerFactory(
        rank=5,
        name="Dark Matter",
        url_template="https://cartodb-basemaps-{s}.global.ssl.fastly.net/dark_all/{z}/{x}/{y}.png",
    )
    TileLayerFactory(
        rank=6,
        name="OSM OpenCycleMap",
        url_template="https://{s}.tile.thunderforest.com/cycle/{z}/{x}/{y}.png?apikey=e6b144cfc47a48fd928dad578eb026a6",
    )
    TileLayerFactory(
        rank=7,
        name="CyclOSM",
        url_template="//{s}.tile-cyclosm.openstreetmap.fr/cyclosm/{z}/{x}/{y}.png",
    )
    TileLayerFactory(
        rank=8,
        name="Piano",
        url_template="https://{s}.piano.tiles.quaidorsay.fr/fr{r}/{z}/{x}/{y}.png",
    )
    TileLayerFactory(
        rank=9,
        name="IGN Image aérienne (France)",
        url_template="https://wxs.ign.fr/pratique/wmts/?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image%2Fjpeg",
    )
    TileLayerFactory(
        rank=10,
        name="OSM OpenRiverboatMap",
        url_template="//{s}.tile.openstreetmap.fr/openriverboatmap/{z}/{x}/{y}.png",
    )
    TileLayerFactory(
        rank=11,
        name="OSM OpenTopoMap",
        url_template="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    )


def test_map_should_display_first_tilelayer_by_default(
    map, live_server, tilelayers, page
):
    url_pattern = re.compile(r"https://tile.openstreetmap.org/\d+/\d+/\d+.png")
    with page.expect_request(url_pattern):
        page.goto(f"{live_server.url}/map/new")


def test_map_should_display_selected_tilelayer(map, live_server, tilelayers, page):
    piano = TileLayer.objects.get(name="Piano")
    url_pattern = re.compile(
        r"https://[abc]{1}.piano.tiles.quaidorsay.fr/fr/\d+/\d+/\d+.png"
    )
    map.settings["properties"]["tilelayer"]["url_template"] = piano.url_template
    map.settings["properties"]["tilelayersControl"] = True
    map.save()
    with page.expect_request(url_pattern):
        page.goto(f"{live_server.url}{map.get_absolute_url()}")


def test_map_should_display_custom_tilelayer(map, live_server, tilelayers, page):
    # Add one not on the list
    url_pattern = re.compile(
        r"https://[abc]{1}.basemaps.cartocdn.com/rastertiles/voyager/\d+/\d+/\d+.png"
    )
    map.settings["properties"]["tilelayer"]["url_template"] = (
        "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png"
    )
    map.settings["properties"]["tilelayersControl"] = True
    map.save()
    with page.expect_request(url_pattern):
        page.goto(f"{live_server.url}{map.get_absolute_url()}")


def test_can_have_smart_text_in_attribution(tilelayer, map, live_server, page):
    map.settings["properties"]["tilelayer"]["attribution"] = (
        "&copy; [[http://www.openstreetmap.org/copyright|OpenStreetMap]] contributors"
    )
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page.get_by_text("© OpenStreetMap contributors")).to_be_visible()
    expect(page.get_by_role("link", name="OpenStreetMap")).to_be_visible()


def test_custom_tilelayer_maxzoom_is_respected(
    map, live_server, tilelayers, page, wait_for_loaded
):
    map.settings["properties"]["tilelayer"]["maxZoom"] = 10
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}#9/48.55/14.68")
    wait_for_loaded(page)
    zoom_in = page.locator(".umap-control-zoom-in")
    expect(zoom_in).to_have_attribute("aria-disabled", "false")
    zoom_in.click()
    expect(zoom_in).to_have_attribute("aria-disabled", "true")


def test_overlay_default_maxzoom_does_not_widen_base(
    map, live_server, tilelayers, page, wait_for_loaded
):
    map.settings["properties"]["tilelayer"]["maxZoom"] = 10
    map.settings["properties"]["overlay"] = {
        "url_template": "https://a.tile.openstreetmap.fr/osmfr/{z}/{x}/{y}.png",
        "attribution": "overlay",
    }
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}#9/48.55/14.68")
    wait_for_loaded(page)
    zoom_in = page.locator(".umap-control-zoom-in")
    expect(zoom_in).to_have_attribute("aria-disabled", "false")
    zoom_in.click()
    expect(zoom_in).to_have_attribute("aria-disabled", "true")


def test_overlay_stays_above_base_layer_when_switching(
    openmap, live_server, tilelayers, page, assert_screenshot
):
    openmap.settings["properties"]["overlay"] = {
        "url_template": "https://overlay.example.org/{z}/{x}/{y}.png",
        "attribution": "overlay",
    }
    openmap.save()
    page.route(
        re.compile(r"https://overlay.example.org/.*"),
        lambda route: route.fulfill(path=FIXTURES / "grid_tile.png", **TILE_HEADERS),
    )
    page.route(
        re.compile(r"https://[abc].tile.openstreetmap.fr/osmfr/.*"),
        lambda route: route.fulfill(body=colored_tile("purple"), **TILE_HEADERS),
    )
    page.route(
        re.compile(r"https://cartodb-basemaps-[abc].global.ssl.fastly.net/.*"),
        lambda route: route.fulfill(body=colored_tile("orange"), **TILE_HEADERS),
    )
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    page.get_by_role("button", name="Change tilelayers").click()
    page.locator("li").filter(has_text="Positron").get_by_text("Positron").click()
    assert_screenshot(page, ui=False)


def test_overlay_higher_maxzoom_is_clamped_to_base(
    map, live_server, tilelayers, page, wait_for_loaded
):
    map.settings["properties"]["tilelayer"]["maxZoom"] = 10
    map.settings["properties"]["overlay"] = {
        "url_template": "https://a.tile.openstreetmap.fr/osmfr/{z}/{x}/{y}.png",
        "attribution": "overlay",
        "maxZoom": 20,
    }
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}#9/48.55/14.68")
    wait_for_loaded(page)
    zoom_in = page.locator(".umap-control-zoom-in")
    expect(zoom_in).to_have_attribute("aria-disabled", "false")
    zoom_in.click()
    expect(zoom_in).to_have_attribute("aria-disabled", "true")
