import re

import pytest
from playwright.sync_api import expect

from ..base import DataLayerFactory

pytestmark = pytest.mark.django_db


def test_caption(live_server, page, map):
    map.settings["properties"]["onLoadPanel"] = "caption"
    map.save()
    basic = DataLayerFactory(map=map, name="Basic layer")
    non_loaded = DataLayerFactory(
        map=map, name="Non loaded", settings={"displayOnLoad": False}
    )
    hidden = DataLayerFactory(map=map, name="Hidden", settings={"inCaption": False})
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    panel = page.locator(".panel.left.on")
    expect(panel).to_have_class(re.compile(".*condensed.*"))
    expect(panel.locator(".umap-caption")).to_be_visible()
    expect(panel.locator(".caption-item").get_by_text(basic.name)).to_be_visible()
    expect(
        panel.locator(".caption-item .off").get_by_text(non_loaded.name)
    ).to_be_visible()
    expect(panel.locator(".caption-item").get_by_text(hidden.name)).to_be_hidden()
    expect(panel.get_by_text("Created at")).to_be_visible()


def test_caption_should_display_owner_as_author(live_server, page, map):
    map.settings["properties"]["onLoadPanel"] = "caption"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    panel = page.locator(".panel.left.on")
    expect(panel).to_be_visible()
    expect(panel.get_by_text("By Gabriel")).to_be_visible()


def test_caption_should_display_team_as_author(live_server, page, map, team):
    map.settings["properties"]["onLoadPanel"] = "caption"
    map.team = team
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    panel = page.locator(".panel.left.on")
    expect(panel).to_be_visible()
    expect(panel.get_by_text("By Gabriel")).to_be_hidden()
    expect(panel.get_by_text("By Awesome Team")).to_be_visible()


def test_caption_bar_should_display_map_name(live_server, page, map):
    map.settings["properties"]["captionBar"] = True
    map.settings["properties"]["onLoadPanel"] = "none"
    map.save()
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(page.locator(".umap-caption-bar .map-name")).to_have_text(map.name)


def test_caption_bar_should_display_map_name_when_enabled_after_load(
    live_server, page, openmap
):
    openmap.settings["properties"]["onLoadPanel"] = "none"
    openmap.save()
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    expect(page.locator(".umap-caption-bar")).to_be_hidden()
    page.get_by_role("button", name="Map advanced properties").click()
    page.locator("summary").filter(has_text="User interface options").click()
    page.locator(".umap-field-captionBar").get_by_text(
        "Do you want to display a caption bar?"
    ).click()
    expect(page.locator(".umap-caption-bar .map-name")).to_have_text(openmap.name)


def test_caption_layer_color_inherits_from_group(live_server, page, map):
    map.settings["properties"]["onLoadPanel"] = "caption"
    map.save()
    parent = DataLayerFactory(
        map=map,
        name="Group",
        data={"properties": {"color": "DarkRed"}},
        group=True,
    )
    child = DataLayerFactory(map=map, name="Child", parent=parent)
    own = DataLayerFactory(map=map, name="Own color", settings={"color": "DarkGreen"})
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    panel = page.locator(".panel.left.on")
    child_color = panel.locator(
        f'details[data-id="{child.pk}"] > .datalayer-legend .datalayer-color'
    )
    expect(child_color).to_have_css("background-color", "rgb(139, 0, 0)")
    own_color = panel.locator(
        f'details[data-id="{own.pk}"] > .datalayer-legend .datalayer-color'
    )
    expect(own_color).to_have_css("background-color", "rgb(0, 100, 0)")
