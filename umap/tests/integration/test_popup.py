import pytest
from playwright.sync_api import expect

from ..base import DataLayerFactory

pytestmark = pytest.mark.django_db

OSM_DATA = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [2.49, 48.79]},
            "properties": {
                "amenity": "restaurant",
                "cuisine": "italian",
                "name": "A Casa di Nonna",
                "panoramax": "d811b398-d930-4cf8-95a2-0c29c34d9fca",
                "phone": "+33 1 48 89 54 12",
                "takeaway:covid19": "yes",
                "wheelchair": "no",
                "id": "node/1130849864",
            },
            "id": "AzMjk",
        },
    ],
    "properties": {
        "popupTemplate": "OSM",
    },
}


def test_openstreetmap_popup(live_server, map, page, wait_for_loaded):
    DataLayerFactory(map=map, data=OSM_DATA)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#18/48.79/2.49")
    wait_for_loaded(page)
    # The marker is drawn on the canvas (centered by the hash); click it to open the popup.
    page.locator("#map").click(position={"x": 640, "y": 340})
    expect(page.get_by_role("heading", name="A Casa di Nonna")).to_be_visible()
    expect(page.get_by_text("+33 1 48 89 54 12")).to_be_visible()
    img = page.locator(".umap-popup aside img:not(.icon)")
    expect(img).to_have_attribute(
        "src",
        "https://api.panoramax.xyz/api/pictures/d811b398-d930-4cf8-95a2-0c29c34d9fca/sd.jpg",
    )


def test_table_popup(live_server, map, page, wait_for_loaded):
    data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [2.49, 48.79]},
                "properties": {
                    "url": "https://restaurant.org",
                    "formatted": "with **bold**",
                },
                "id": "AzMjk",
            },
        ],
        "properties": {
            "popupTemplate": "Table",
            "fields": [
                {"key": "url", "type": "String"},
                {"key": "formatted", "type": "Text"},
            ],
        },
    }
    DataLayerFactory(map=map, data=data)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#18/48.79/2.49")
    wait_for_loaded(page)
    page.locator("#map").click(position={"x": 640, "y": 340})
    expect(page.get_by_role("link", name="https://restaurant.org")).to_be_visible()
    expect(page.get_by_role("cell", name="with bold").locator("strong")).to_have_text(
        "bold"
    )


def test_popup_alignment_in_rtl_language(live_server, map, page, wait_for_loaded):
    data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [2.49, 48.79]},
                "properties": {"name": "מסעדה"},
                "id": "AzMjk",
            },
        ],
    }
    DataLayerFactory(map=map, data=data)
    path = map.get_absolute_url().replace("/en/", "/he/")
    page.goto(f"{live_server.url}{path}#18/48.79/2.49")
    wait_for_loaded(page)
    page.locator("#map").click(position={"x": 640, "y": 340})

    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    expect(page.locator(".umap-popup aside")).to_have_css("text-align", "start")


def test_should_open_large_popup(live_server, map, page, wait_for_loaded):
    data = {
        "type": "FeatureCollection",
        "properties": {"popupShape": "Large"},
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "name": "test marker",
                    "description": "Some description",
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [14.6889, 48.5529, 241],
                },
            },
        ],
    }
    DataLayerFactory(map=map, data=data)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#16/48.5529/14.6889")
    wait_for_loaded(page)
    expect(page.locator(".umap-popup-large")).to_be_hidden()
    page.locator("#map").click(position={"x": 640, "y": 340})
    expect(page.locator(".umap-popup-large")).to_be_visible()
    expect(page.get_by_role("heading", name="test marker")).to_be_visible()
    expect(page.get_by_text("Some description")).to_be_visible()
    # Close popup, clicking on the map, but outside of the popup.
    page.locator("#map").click(position={"x": 50, "y": 50})
    expect(page.locator(".umap-popup-large")).to_be_hidden()


def test_escape_closes_popup(live_server, map, page, wait_for_loaded):
    DataLayerFactory(map=map, data=OSM_DATA)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#18/48.79/2.49")
    wait_for_loaded(page)
    page.locator("#map").click(position={"x": 640, "y": 340})
    heading = page.get_by_role("heading", name="A Casa di Nonna")
    expect(heading).to_be_visible()
    page.keyboard.press("Escape")
    expect(heading).to_be_hidden()
