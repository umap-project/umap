import re

import pytest
from django.utils import translation
from playwright.sync_api import expect

from ..base import DataLayerFactory

pytestmark = pytest.mark.django_db


@pytest.mark.screenshot
def test_map_shows(live_server, page, tilelayer, map, assert_screenshot):
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    assert_screenshot(page.locator("#map"))


def test_preconnect_for_tilelayer(map, page, live_server, tilelayer):
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    meta = page.locator('link[rel="preconnect"]')
    expect(meta).to_have_count(1)
    expect(meta).to_have_attribute("href", "//a.tile.openstreetmap.fr")
    # Add custom tilelayer
    map.settings["properties"]["tilelayer"] = {
        "name": "OSM Piano FR",
        "maxZoom": 20,
        "minZoom": 0,
        "attribution": "test",
        "url_template": "https://a.piano.tiles.quaidorsay.fr/fr{r}/{z}/{x}/{y}.png",
    }
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(meta).to_have_attribute("href", "//a.piano.tiles.quaidorsay.fr")
    # Add custom tilelayer with variable in domain, should create a preconnect
    map.settings["properties"]["tilelayer"] = {
        "name": "OSM Piano FR",
        "maxZoom": 20,
        "minZoom": 0,
        "attribution": "test",
        "url_template": "https://{s}.piano.tiles.quaidorsay.fr/fr{r}/{z}/{x}/{y}.png",
    }
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(meta).to_have_count(0)


def test_default_view_without_datalayer_should_use_default_center(
    map, live_server, datalayer, page
):
    datalayer.settings["displayOnLoad"] = False
    datalayer.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?onLoadPanel=datalayers")
    # Hash is defined, so map is initialized
    expect(page).to_have_url(re.compile(r".*#7/48\..+/13\..+"))
    layers = page.locator(".umap-browser .datalayer summary")
    expect(layers).to_have_count(1)


def test_default_view_latest_without_datalayer_should_use_default_center(
    map, live_server, datalayer, page
):
    datalayer.settings["displayOnLoad"] = False
    datalayer.save()
    map.settings["properties"]["defaultView"] = "latest"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?onLoadPanel=datalayers")
    # Hash is defined, so map is initialized
    expect(page).to_have_url(re.compile(r".*#7/48\..+/13\..+"))
    layers = page.locator(".umap-browser .datalayer summary")
    expect(layers).to_have_count(1)


def test_default_view_data_without_datalayer_should_use_default_center(
    map, live_server, datalayer, page
):
    datalayer.settings["displayOnLoad"] = False
    datalayer.save()
    map.settings["properties"]["defaultView"] = "data"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?onLoadPanel=datalayers")
    # Hash is defined, so map is initialized
    expect(page).to_have_url(re.compile(r".*#7/48\..+/13\..+"))
    layers = page.locator(".umap-browser .datalayer summary")
    expect(layers).to_have_count(1)


def test_default_view_latest_with_marker(map, live_server, datalayer, page):
    map.settings["properties"]["defaultView"] = "latest"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?onLoadPanel=datalayers")
    # Hash is defined, so map is initialized
    expect(page).to_have_url(re.compile(r".*#7/48\..+/14\..+"))
    layers = page.locator(".umap-browser .datalayer summary")
    expect(layers).to_have_count(1)
    expect(page.locator(".umap-popup")).to_be_visible()


def test_default_view_latest_with_line(map, live_server, page):
    data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "a line"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [2.12, 49.57],
                        [3.19, 48.77],
                        [2.51, 47.55],
                        [1.08, 49.02],
                    ],
                },
            }
        ],
    }
    DataLayerFactory(map=map, data=data)
    map.settings["properties"]["defaultView"] = "latest"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?onLoadPanel=datalayers")
    expect(page).to_have_url(re.compile(r".*#8.16/48\..+/2\..+"))
    layers = page.locator(".umap-browser .datalayer summary")
    expect(layers).to_have_count(1)


def test_default_view_latest_with_polygon(map, live_server, page):
    data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "a polygon"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [2.12, 49.57],
                            [1.08, 49.02],
                            [2.51, 47.55],
                            [3.19, 48.77],
                            [2.12, 49.57],
                        ]
                    ],
                },
            }
        ],
    }
    DataLayerFactory(map=map, data=data)
    map.settings["properties"]["defaultView"] = "latest"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?onLoadPanel=datalayers")
    expect(page).to_have_url(re.compile(r".*#8.16/48\..+/2\..+"))
    layers = page.locator(".umap-browser .datalayer summary")
    expect(layers).to_have_count(1)


def test_default_view_locate(new_context, live_server, map, new_page):
    context = new_context(
        geolocation={"longitude": 8.52967, "latitude": 39.16267},
        permissions=["geolocation"],
    )
    map.settings["properties"]["defaultView"] = "locate"
    map.save()
    page = new_page(custom_context=context)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page).to_have_url(re.compile(r".*#18/39\.162670/8\.529670"))


@pytest.mark.parametrize(
    "locale,browser_button,draw_marker,panel_title",
    [
        ("en", "Open browser", "Draw a marker", "Feature properties"),
        ("fr", "Explorateur", "Ajouter un marqueur", "Propriétés de l'élément"),
    ],
)
@pytest.mark.screenshot
def test_remote_layer_should_not_be_used_as_datalayer_for_created_features(
    openmap,
    live_server,
    datalayer,
    page,
    assert_screenshot,
    locale,
    browser_button,
    draw_marker,
    panel_title,
):
    translation.activate(locale)
    datalayer.settings["remoteData"] = {
        "url": "https://example.com/",
        "format": "osm",
    }
    # Prevent the layer to be really loaded
    datalayer.settings["fromZoom"] = 10
    datalayer.save()
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit#7/51/2")
    toggle = page.get_by_role("button", name=browser_button)
    expect(toggle).to_be_visible()
    toggle.click()
    layers = page.locator(".umap-browser .datalayer summary")
    expect(layers).to_have_count(1)
    map_el = page.locator("#map canvas")
    add_marker = page.get_by_title(draw_marker)
    expect(add_marker).to_be_visible()
    add_marker.click()
    # startDrawing loads the Draw interaction asynchronously; wait for it to be in
    # place, else the map click races the import and gets dropped.
    page.wait_for_function("() => U.MAP.mapProxy.editor.activeDrawing")
    map_el.click(position={"x": 500, "y": 100})
    # The drawn feature enters edit mode; its properties panel opening is the
    # signal that creation completed.
    expect(page.locator(".panel").get_by_text(panel_title)).to_be_visible()
    assert_screenshot(page.locator("#map"), "second", ui=False)
    # A new datalayer has been created to host this created feature
    # given the remote one cannot accept new features
    page.get_by_title(browser_button).click()
    expect(layers).to_have_count(2)
    translation.activate("en")


def test_minimap_on_load(map, live_server, datalayer, page):
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page.locator(".ol-overviewmap")).to_be_hidden()
    map.settings["properties"]["miniMap"] = True
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page.locator(".ol-overviewmap")).to_be_visible()


def test_zoom_control_on_load(map, live_server, page):
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page.locator(".umap-control-zoom")).to_be_visible()
    map.settings["properties"]["zoomControl"] = False
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page.locator(".umap-control-zoom")).to_be_hidden()


def test_wheel_zooms_the_map(map, live_server, page):
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page).to_have_url(re.compile(r".*#7/.+"))
    page.mouse.move(640, 360)
    page.mouse.wheel(0, 120)
    expect(page).not_to_have_url(re.compile(r".*#7/.+"))


def test_feature_in_query_string_has_precedence_over_onloadpanel(
    map, live_server, page
):
    map.settings["properties"]["onLoadPanel"] = "caption"
    map.name = "This is my map"
    map.save()
    data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "FooBar"},
                "geometry": {
                    "type": "Point",
                    "coordinates": [2.12, 49.57],
                },
            }
        ],
        "properties": {"popupShape": "Panel"},
    }
    DataLayerFactory(map=map, data=data)
    page.goto(f"{live_server.url}{map.get_absolute_url()}?feature=FooBar")
    expect(page.get_by_role("heading", name="FooBar")).to_be_visible()
    expect(page.get_by_role("heading", name="This is my map")).to_be_hidden()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page.get_by_role("heading", name="FooBar")).to_be_hidden()
    expect(page.get_by_role("heading", name="This is my map")).to_be_visible()


def test_limitbounds(map, live_server, new_page, tilelayer):
    map.settings["properties"]["limitBounds"] = {
        "east": 2.848,
        "west": 0.650,
        "north": 43.116,
        "south": 42.391,
    }
    map.settings["properties"]["zoom"] = 6
    map.settings["geometry"] = {
        "type": "Point",
        "coordinates": [5, 12],
    }
    map.save()

    # Load the map default view
    page = new_page()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")

    # We should be in the limitBounds center
    expect(page).to_have_url(re.compile(r".*#10/42\..+/1\..+"))

    # Force a hash (on a new page, to workaround playwright hallucinations)
    page = new_page()
    page.goto(f"{live_server.url}{map.get_absolute_url()}#6/51.0/2.0")

    # We should still be in the limitBounds center
    expect(page).to_have_url(re.compile(r".*#10/42\..+/1\..+"))


def test_limitbounds_beyond_the_poles(map, live_server, page, tilelayer):
    map.settings["properties"]["limitBounds"] = {
        "east": 200.960938,
        "west": -200.039063,
        "north": 90.200926,
        "south": -75.356995,
    }
    map.settings["properties"]["zoom"] = 3
    map.settings["geometry"] = {
        "type": "Point",
        "coordinates": [-12.1, 43.1],
    }
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page).to_have_url(re.compile(r".*#3/43\..+/-12\..+"))
