import base64
import re
from copy import deepcopy

import pytest
from playwright.sync_api import expect

from ..base import DataLayerFactory

pytestmark = pytest.mark.django_db

CENTER = [14.6889, 48.5529, 241]
# In pixels.
XY = {"x": 640, "y": 345}

DATALAYER_DATA = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {
                "name": "test marker",
                "description": "Some description",
            },
            "geometry": {
                "type": "Point",
                "coordinates": CENTER,
            },
        },
    ],
}


@pytest.fixture
def bootstrap(centered_map, live_server):
    DataLayerFactory(map=centered_map, data=DATALAYER_DATA)


@pytest.fixture
def centered_map(map):
    # Center the map on the marker so a click at the map hits its icon.
    map.settings["geometry"] = {
        "type": "Point",
        "coordinates": CENTER,
    }
    map.save()
    return map


def test_should_open_popup_on_click(live_server, map, page, bootstrap, wait_for_loaded):
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    wait_for_loaded(page)
    expect(page.locator(".umap-popup")).to_be_hidden()
    page.locator("#map").click(position=XY)
    expect(page.locator(".umap-popup")).to_be_visible()
    expect(page.get_by_role("heading", name="test marker")).to_be_visible()
    expect(page.get_by_text("Some description")).to_be_visible()
    # Close popup, clicking on the map, but outside of the popup.
    page.locator("#map").click(position={"x": 50, "y": 50})
    expect(page.locator(".umap-popup")).to_be_hidden()


def test_should_handle_locale_var_in_description(
    live_server, centered_map, page, wait_for_loaded
):
    data = deepcopy(DATALAYER_DATA)
    data["features"][0]["properties"]["description"] = (
        "this is a link to [[https://domain.org/?locale={locale}|Wikipedia]]"
    )
    DataLayerFactory(map=centered_map, data=data)
    page.goto(f"{live_server.url}{centered_map.get_absolute_url()}")
    wait_for_loaded(page)
    page.locator("#map").click(position=XY)
    link = page.get_by_role("link", name="Wikipedia")
    expect(link).to_be_visible()
    expect(link).to_have_attribute("href", "https://domain.org/?locale=en")


def test_should_use_custom_label_key_in_popup_default_template(
    live_server, centered_map, page, wait_for_loaded
):
    data = deepcopy(DATALAYER_DATA)
    data["features"][0]["properties"] = {
        "libellé": "my custom label",
    }
    data["properties"] = {"labelKey": "libellé"}
    DataLayerFactory(map=centered_map, data=data)
    page.goto(f"{live_server.url}{centered_map.get_absolute_url()}")
    wait_for_loaded(page)
    page.locator("#map").click(position=XY)
    expect(page.locator(".umap-popup h4")).to_have_text("my custom label")


def test_should_open_popup_panel_on_click(
    live_server, map, page, bootstrap, wait_for_loaded
):
    map.settings["properties"]["popupShape"] = "Panel"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    wait_for_loaded(page)
    panel = page.locator(".panel.left.on")
    expect(panel).to_be_hidden()
    page.locator("#map").click(position=XY)
    expect(panel).to_be_visible()
    expect(panel).to_have_class(re.compile(".*expanded.*"))
    expect(panel.get_by_role("heading", name="test marker")).to_be_visible()
    expect(panel.get_by_text("Some description")).to_be_visible()
    # Close the panel popup by clicking the map on an empty area (right side,
    # away from the panel on the left and the marker at the center).
    page.locator("#map").click(position={"x": 1000, "y": 400})
    expect(panel).to_be_hidden()


def test_image_should_fit_popup_panel(
    live_server, centered_map, page, wait_for_loaded, assert_screenshot
):
    svg = """
    <svg xmlns="http://www.w3.org/2000/svg" width="1000" height="200">
      <rect width="1000" height="200" fill="gold" stroke="crimson" stroke-width="20"/>
      <text x="30" y="120" font-size="60">← left</text>
      <text x="970" y="120" font-size="60" text-anchor="end">right →</text>
    </svg>
    """
    # Base64 keeps the markdown parser away from the SVG source.
    image = f"data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}"
    centered_map.settings["properties"]["popupShape"] = "Panel"
    centered_map.save()
    data = deepcopy(DATALAYER_DATA)
    data["features"][0]["properties"]["description"] = f"{{{{{image}}}}}"
    DataLayerFactory(map=centered_map, data=data)
    page.goto(f"{live_server.url}{centered_map.get_absolute_url()}")
    wait_for_loaded(page)
    page.locator("#map").click(position=XY)
    panel = page.locator(".panel.left.on")
    expect(panel.locator("img")).to_be_visible()
    assert_screenshot(panel)


def test_unselecting_should_keep_panel_showing_other_content(
    live_server, map, page, bootstrap, wait_for_loaded
):
    map.settings["properties"]["popupShape"] = "Panel"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    wait_for_loaded(page)
    panel = page.locator(".panel.left.on")
    page.locator("#map").click(position=XY)
    expect(panel.get_by_role("heading", name="test marker")).to_be_visible()
    page.get_by_title("Open browser").click()
    expect(panel.locator(".umap-browser")).to_be_visible()
    page.keyboard.press("Escape")
    expect(panel.locator(".umap-browser")).to_be_visible()


def test_extended_properties_in_popup(
    live_server, map, page, bootstrap, wait_for_loaded
):
    map.settings["properties"]["popupContentTemplate"] = """
    Rank: {rank}
    Locale: {locale}
    Lang: {lang}
    Lat: {lat}
    Lon: {lon}
    Alt: {alt}
    Zoom: {zoom}
    Layer: {layer}
    """
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    wait_for_loaded(page)
    page.locator("#map").click(position=XY)
    expect(page.locator(".umap-popup")).to_be_visible()
    expect(page.get_by_text("Rank: 1")).to_be_visible()
    expect(page.get_by_text("Locale: en")).to_be_visible()
    expect(page.get_by_text("Lang: en")).to_be_visible()
    expect(page.get_by_text("Lat: 48.5529")).to_be_visible()
    expect(page.get_by_text("Lon: 14.6889")).to_be_visible()
    expect(page.get_by_text("Alt: 241")).to_be_visible()
    expect(page.get_by_text("Zoom: 7")).to_be_visible()
    expect(page.get_by_text("Layer: test datalayer")).to_be_visible()


def test_should_display_tooltip_on_hover(
    live_server, map, page, bootstrap, wait_for_loaded
):
    # Hover mode (showLabel=None): the label is a DOM tooltip, shown on hover.
    map.settings["properties"]["showLabel"] = None
    map.settings["properties"]["labelKey"] = "Foo {name}"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    wait_for_loaded(page)
    expect(page.get_by_text("Foo test marker")).to_be_hidden()
    # Hover the marker icon (canvas hit-detection at the map center).
    page.locator("#map").hover(position={"x": 640, "y": 345})
    expect(page.get_by_text("Foo test marker")).to_be_visible()


def test_can_drag_map_from_hover_label(
    live_server, map, page, bootstrap, wait_for_loaded
):
    map.settings["properties"]["showLabel"] = None
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    wait_for_loaded(page)
    page.locator("#map").hover(position={"x": 640, "y": 345})
    label = page.get_by_text("test marker")
    expect(label).to_be_visible()
    url = page.url
    # Press the mouse on the label itself, as when the pointer catches up with it.
    box = label.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 100, y + 100, steps=10)
    page.mouse.up()
    expect(page).not_to_have_url(url)


def test_should_not_hover_feature_under_a_control(
    live_server, map, page, wait_for_loaded
):
    map.settings["properties"]["showLabel"] = None
    map.save()
    # A polygon covering the whole map, so a feature lies under every control.
    DataLayerFactory(
        map=map,
        data={
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"name": "everywhere"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [-170, -80],
                                [170, -80],
                                [170, 80],
                                [-170, 80],
                                [-170, -80],
                            ]
                        ],
                    },
                },
            ],
        },
    )
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    wait_for_loaded(page)
    page.locator("#map").hover(position=XY)
    expect(page.get_by_text("everywhere")).to_be_visible()
    expect(page.locator("#map")).to_have_css("cursor", "pointer")
    page.get_by_label("Zoom in").hover()
    expect(page.get_by_text("everywhere")).to_be_hidden()
    expect(page.locator("#map")).not_to_have_css("cursor", "pointer")
