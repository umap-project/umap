import copy
import re

import pytest
from playwright.sync_api import expect

from umap.models import DataLayer, Map

from ..base import DataLayerFactory

pytestmark = pytest.mark.django_db


DATALAYER_DATA1 = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {
                "mytype": "even",
                "name": "Point 2",
                "mynumber": 10,
                "mydate": "2024/04/14 12:19:17",
            },
            "geometry": {"type": "Point", "coordinates": [0.065918, 48.385442]},
        },
        {
            "type": "Feature",
            "properties": {
                "mytype": "odd",
                "name": "Point 1",
                "mynumber": 12,
                "mydate": "2024/03/13 12:20:20",
            },
            "geometry": {"type": "Point", "coordinates": [3.55957, 49.767074]},
        },
    ],
    "properties": {
        "name": "Calque 1",
    },
}


DATALAYER_DATA2 = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {
                "mytype": "even",
                "name": "Point 4",
                "mynumber": 10,
                "mydate": "2024/08/18 13:14:15",
            },
            "geometry": {"type": "Point", "coordinates": [0.856934, 45.290347]},
        },
        {
            "type": "Feature",
            "properties": {
                "mytype": "odd",
                "name": "Point 3",
                "mynumber": 14,
                "mydate": "2024-04-14T10:19:17.000Z",
            },
            "geometry": {"type": "Point", "coordinates": [4.372559, 47.945786]},
        },
    ],
    "properties": {
        "name": "Calque 2",
    },
}


DATALAYER_DATA3 = {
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
        },
    ],
    "properties": {"name": "Calque 2", "browsable": False},
}


DATALAYER_DATA_NATURAL_SORT = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"name": "Point 1", "mychoice": "10"},
            "geometry": {"type": "Point", "coordinates": [0, 48]},
        },
        {
            "type": "Feature",
            "properties": {"name": "Point 2", "mychoice": "2"},
            "geometry": {"type": "Point", "coordinates": [1, 48]},
        },
        {
            "type": "Feature",
            "properties": {"name": "Point 3", "mychoice": "1"},
            "geometry": {"type": "Point", "coordinates": [2, 48]},
        },
    ],
    "properties": {"name": "Calque 1"},
}


def test_simple_facet_search(live_server, page, map, assert_screenshot):
    map.settings["properties"]["onLoadPanel"] = "datafilters"
    map.settings["properties"]["filters"] = [
        {"fieldKey": "mytype", "label": "My type"},
        {"fieldKey": "mynumber", "label": "My number", "widget": "MinMax"},
    ]
    map.settings["properties"]["fields"] = [
        {"key": "mytype", "type": "String"},
        {"key": "mynumber", "type": "Number"},
    ]
    map.settings["properties"]["showLabel"] = True
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    DataLayerFactory(map=map, data=DATALAYER_DATA3)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#6/48.948/1.670")
    panel = page.locator(".panel.left.on")
    expect(panel).to_have_class(re.compile(".*expanded.*"))
    expect(panel.locator(".umap-browser")).to_be_visible()
    expect(panel).to_be_visible()
    # Facet name
    expect(page.get_by_text("My type")).to_be_visible()
    # Facet values
    oven = page.get_by_text("even")
    odd = page.get_by_text("odd")
    expect(oven).to_be_visible()
    expect(odd).to_be_visible()
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(4)
    # The polygon comes from a non browsable datalayer, so it is never filtered.
    assert_screenshot(page, suffix="four-markers", ui=False)

    # Datalist
    expect(panel.get_by_text("Point 1")).to_be_visible()
    expect(panel.get_by_text("Point 2")).to_be_visible()
    expect(panel.get_by_text("Point 3")).to_be_visible()
    expect(panel.get_by_text("Point 4")).to_be_visible()

    # Now let's filter
    odd.click()
    expect(features).to_have_count(2)
    assert_screenshot(page, suffix="two-markers", ui=False)
    expect(panel.get_by_text("Point 2")).to_be_hidden()
    expect(panel.get_by_text("Point 4")).to_be_hidden()
    expect(panel.get_by_text("Point 1")).to_be_visible()
    expect(panel.get_by_text("Point 3")).to_be_visible()
    # Now let's filter
    odd.click()
    expect(features).to_have_count(4)
    assert_screenshot(page, suffix="four-markers", ui=False)

    # Let's filter using the number facet
    expect(page.get_by_text("My Number")).to_be_visible()
    expect(page.get_by_label("Min")).to_have_value("10")
    expect(page.get_by_label("Max")).to_have_value("14")
    page.get_by_label("Min").fill("11")
    page.keyboard.press("Tab")  # Move out of the input, so the "change" event is sent
    expect(features).to_have_count(2)
    assert_screenshot(page, suffix="two-markers", ui=False)
    page.get_by_label("Max").fill("13")
    page.keyboard.press("Tab")
    expect(features).to_have_count(1)
    assert_screenshot(page, suffix="one-marker", ui=False)

    # Now let's combine
    page.get_by_label("Min").fill("10")
    page.keyboard.press("Tab")
    expect(features).to_have_count(3)
    assert_screenshot(page, suffix="three-markers", ui=False)
    odd.click()
    expect(features).to_have_count(1)
    assert_screenshot(page, suffix="one-marker", ui=False)


def test_date_facet_search(live_server, page, map, assert_screenshot):
    map.settings["properties"]["onLoadPanel"] = "datafilters"
    map.settings["properties"]["filters"] = [
        {"fieldKey": "mydate", "label": "Date filter", "widget": "MinMax"}
    ]
    map.settings["properties"]["fields"] = [{"key": "mydate", "type": "Date"}]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#6/47.5/-1.5")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(4)
    assert_screenshot(page, suffix="four-markers", ui=False)
    expect(page.get_by_text("Date Filter")).to_be_visible()
    expect(page.get_by_label("From")).to_have_value("2024-03-13")
    expect(page.get_by_label("Until")).to_have_value("2024-08-18")
    page.get_by_label("From").fill("2024-03-14")
    expect(features).to_have_count(3)
    assert_screenshot(page, suffix="three-markers", ui=False)
    page.get_by_label("Until").fill("2024-08-17")
    expect(features).to_have_count(2)
    assert_screenshot(page, suffix="two-markers", ui=False)


def test_choice_with_empty_value(live_server, page, map, assert_screenshot):
    map.settings["properties"]["onLoadPanel"] = "datafilters"
    map.settings["properties"]["fields"] = [{"key": "mytype", "type": "String"}]
    map.settings["properties"]["filters"] = [{"fieldKey": "mytype", "label": "My type"}]
    map.save()
    data = copy.deepcopy(DATALAYER_DATA1)
    data["features"][0]["properties"]["mytype"] = ""
    del data["features"][1]["properties"]["mytype"]
    DataLayerFactory(map=map, data=data)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#6/47.5/-1.5")
    expect(page.get_by_text("[empty value]")).to_be_visible()
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(4)
    assert_screenshot(page, suffix="four-markers", ui=False)
    page.get_by_text("[empty value]").click()
    expect(features).to_have_count(2)
    assert_screenshot(page, suffix="two-markers", ui=False)


def test_choice_with_numbers(live_server, page, map, assert_screenshot):
    map.settings["properties"]["onLoadPanel"] = "datafilters"
    map.settings["properties"]["fields"] = [{"key": "mynumber", "type": "Number"}]
    map.settings["properties"]["filters"] = [
        {"fieldKey": "mynumber", "label": "My Number"}
    ]
    map.save()
    data = copy.deepcopy(DATALAYER_DATA1)
    data["features"][0]["properties"]["mynumber"] = ""
    del data["features"][1]["properties"]["mynumber"]
    DataLayerFactory(map=map, data=data)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#6/47.5/-1.5")
    expect(page.get_by_text("[empty value]")).to_be_visible()
    expect(page.get_by_text("14")).to_be_visible()
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(4)
    assert_screenshot(page, suffix="four-markers", ui=False)
    page.get_by_text("14", exact=True).click()
    expect(features).to_have_count(1)
    assert_screenshot(page, suffix="one-marker", ui=False)
    page.get_by_text("14", exact=True).click()  # Unselect this filter.
    page.get_by_text("[empty value]", exact=True).click()
    expect(features).to_have_count(2)
    assert_screenshot(page, suffix="two-markers", ui=False)


def test_natural_sort_facet_search(live_server, page, map):
    map.settings["properties"]["onLoadPanel"] = "datafilters"
    map.settings["properties"]["filters"] = [
        {"fieldKey": "mychoice", "label": "My choice", "widget": "Checkbox"},
    ]
    map.settings["properties"]["fields"] = [
        {"key": "mychoice", "type": "String"},
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA_NATURAL_SORT)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")

    # Check that choices are sorted naturally: 1, 2, 10
    # They should appear in this order in the list.
    choices = page.locator(".umap-filter li")
    expect(choices).to_have_count(3)
    expect(choices.nth(0)).to_have_text("1")
    expect(choices.nth(1)).to_have_text("2")
    expect(choices.nth(2)).to_have_text("10")


def test_number_with_zero_value(live_server, page, map, assert_screenshot):
    map.settings["properties"]["onLoadPanel"] = "datafilters"
    map.settings["properties"]["filters"] = [
        {"fieldKey": "mynumber", "label": "Filter", "widget": "MinMax"}
    ]
    map.settings["properties"]["fields"] = [{"key": "mynumber", "type": "Number"}]
    map.save()
    data = copy.deepcopy(DATALAYER_DATA1)
    data["features"][0]["properties"]["mynumber"] = 0
    DataLayerFactory(map=map, data=data)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#6/47.5/-1.5")
    expect(page.get_by_label("Min")).to_have_value("0")
    expect(page.get_by_label("Max")).to_have_value("14")
    page.get_by_label("Min").fill("1")
    page.keyboard.press("Tab")  # Move out of the input, so the "change" event is sent
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(3)
    assert_screenshot(page, suffix="three-markers", ui=False)


def test_facets_search_are_persistent_when_closing_panel(
    live_server, page, map, assert_screenshot
):
    map.settings["properties"]["onLoadPanel"] = "datafilters"
    map.settings["properties"]["filters"] = [
        {"fieldKey": "mytype", "label": "My type"},
        {"fieldKey": "mynumber", "label": "My Number", "widget": "MinMax"},
    ]
    map.settings["properties"]["fields"] = [
        {"key": "mytype"},
        {"key": "mynumber", "type": "Number"},
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}#6/48.948/1.670")
    panel = page.locator(".panel.left")

    # Facet values
    odd = page.get_by_label("odd")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(4)
    assert_screenshot(page, suffix="four-markers", ui=False)

    # Datalist in the browser
    expect(panel.get_by_text("Point 1")).to_be_visible()
    expect(panel.get_by_text("Point 2")).to_be_visible()
    expect(panel.get_by_text("Point 3")).to_be_visible()
    expect(panel.get_by_text("Point 4")).to_be_visible()

    # Now let's filter
    odd.click()
    expect(page.locator(".filters summary")).to_have_attribute("data-badge", " ")
    expect(page.locator(".umap-control-browse")).to_have_attribute("data-badge", " ")
    expect(features).to_have_count(2)
    assert_screenshot(page, suffix="two-markers", ui=False)
    expect(panel.get_by_text("Point 2")).to_be_hidden()
    expect(panel.get_by_text("Point 4")).to_be_hidden()
    expect(panel.get_by_text("Point 1")).to_be_visible()
    expect(panel.get_by_text("Point 3")).to_be_visible()

    # Let's filter using the number facet
    expect(panel.get_by_label("Min")).to_have_value("10")
    expect(panel.get_by_label("Max")).to_have_value("14")
    page.get_by_label("Min").fill("13")
    page.keyboard.press("Tab")  # Move out of the input, so the "change" event is sent
    expect(panel.get_by_label("Min")).to_have_attribute("data-modified", "true")
    expect(features).to_have_count(1)
    assert_screenshot(page, suffix="one-marker", ui=False)
    expect(panel.get_by_text("Point 2")).to_be_hidden()
    expect(panel.get_by_text("Point 4")).to_be_hidden()
    expect(panel.get_by_text("Point 1")).to_be_hidden()
    expect(panel.get_by_text("Point 3")).to_be_visible()

    # Close panel
    expect(panel.locator(".filters summary")).to_have_attribute("data-badge", " ")
    expect(page.locator(".umap-control-browse")).to_have_attribute("data-badge", " ")
    panel.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="Open browser").click()
    expect(panel.get_by_label("Min")).to_have_value("13")
    expect(panel.get_by_label("Min")).to_have_attribute("data-modified", "true")
    expect(panel.get_by_label("odd")).to_be_checked()
    assert_screenshot(page, suffix="one-marker", ui=False)

    # Datalist in the browser should be inchanged
    expect(panel.get_by_text("Point 2")).to_be_hidden()
    expect(panel.get_by_text("Point 4")).to_be_hidden()
    expect(panel.get_by_text("Point 1")).to_be_hidden()
    expect(panel.get_by_text("Point 3")).to_be_visible()


def test_can_load_legacy_facetKey(live_server, page, openmap):
    openmap.settings["properties"]["facetKey"] = (
        "mytype|My Type|radio,mynumber|My Number|number,mydate|My Date|date"
    )
    openmap.save()
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    expect(
        page.get_by_text("The map has been upgraded to latest version, please save it.")
    ).to_be_visible()
    with page.expect_response(re.compile("./update/settings/.*")):
        page.get_by_role("button", name="Save", exact=True).click()
    saved = Map.objects.first()
    assert "facetKey" not in saved.settings["properties"]
    assert saved.settings["properties"]["filters"] == [
        {
            "fieldKey": "mytype",
            "label": "My Type",
            "widget": "Radio",
        },
        {
            "fieldKey": "mynumber",
            "label": "My Number",
            "widget": "MinMax",
        },
        {
            "fieldKey": "mydate",
            "label": "My Date",
            "widget": "MinMax",
        },
    ]
    assert saved.settings["properties"]["fields"] == [
        {"key": "mytype", "type": "String"},
        {"key": "mynumber", "type": "Number"},
        {"key": "mydate", "type": "Date"},
    ]


def test_deleting_field_should_delete_filter(live_server, page, openmap, datalayer):
    datalayer.settings["fields"] = [
        {"key": "name", "type": "String"},
        {"key": "foobar", "type": "Number"},
        {"key": "description", "type": "Text"},
    ]
    datalayer.settings["filters"] = [
        {"fieldKey": "foobar", "widget": "MinMax", "label": "Foo Bar"},
        {"fieldKey": "name", "widget": "Checkbox", "label": "Bar Foo"},
    ]
    datalayer.save()
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    page.get_by_role("button", name="Manage layers").click()
    page.get_by_role("button", name="Edit", exact=True).click()
    page.get_by_text("Manage Fields").click()
    page.get_by_role("button", name="Delete this field").nth(1).click()
    page.get_by_role("button", name="OK").click()
    with page.expect_response(re.compile(r".*/datalayer/update/")):
        page.get_by_role("button", name="Save").click()
    saved = DataLayer.objects.first()
    assert saved.settings["fields"] == [
        {"key": "name", "type": "String"},
        {"key": "description", "type": "Text"},
    ]
    saved.settings["filters"] == [
        {"fieldKey": "name", "widget": "Checkbox", "label": "Bar Foo"},
    ]
    page.locator(".edit-undo").click()
    with page.expect_response(re.compile(r".*/datalayer/update/")):
        page.get_by_role("button", name="Save").click()
    saved = DataLayer.objects.first()
    assert saved.settings["fields"] == [
        {"key": "name", "type": "String"},
        {"key": "foobar", "type": "Number"},
        {"key": "description", "type": "Text"},
    ]
    saved.settings["filters"] == [
        {"fieldKey": "foobar", "widget": "MinMax", "label": "Foo Bar"},
        {"fieldKey": "name", "widget": "Checkbox", "label": "Bar Foo"},
    ]


def test_deleting_field_from_map_should_delete_filter(live_server, page, openmap):
    openmap.settings["properties"]["fields"] = [
        {"key": "name", "type": "String"},
        {"key": "foobar", "type": "Number"},
        {"key": "description", "type": "Text"},
    ]
    openmap.settings["properties"]["filters"] = [
        {"fieldKey": "foobar", "widget": "MinMax", "label": "Foo Bar"},
        {"fieldKey": "name", "widget": "Checkbox", "label": "Bar Foo"},
    ]
    openmap.save()
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    page.get_by_role("button", name="Map advanced properties").click()
    page.get_by_text("Manage Fields").click()
    page.get_by_role("button", name="Delete this field").nth(1).click()
    page.get_by_role("button", name="OK").click()
    with page.expect_response(re.compile(r"./update/settings/.*")):
        page.get_by_role("button", name="Save").click()
    saved = Map.objects.first()
    assert saved.settings["properties"]["fields"] == [
        {"key": "name", "type": "String"},
        {"key": "description", "type": "Text"},
    ]
    saved.settings["properties"]["filters"] == [
        {"fieldKey": "name", "widget": "Checkbox", "label": "Bar Foo"},
    ]
    page.locator(".edit-undo").click()
    with page.expect_response(re.compile(r"./update/settings/.*")):
        page.get_by_role("button", name="Save").click()
    saved = Map.objects.first()
    assert saved.settings["properties"]["fields"] == [
        {"key": "name", "type": "String"},
        {"key": "foobar", "type": "Number"},
        {"key": "description", "type": "Text"},
    ]
    saved.settings["properties"]["filters"] == [
        {"fieldKey": "foobar", "widget": "MinMax", "label": "Foo Bar"},
        {"fieldKey": "name", "widget": "Checkbox", "label": "Bar Foo"},
    ]


def test_can_create_filter_from_new_field(live_server, page, openmap):
    openmap.settings["properties"]["onLoadPanel"] = "datafilters"
    openmap.save()
    DataLayerFactory(map=openmap, data=DATALAYER_DATA1)
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    page.get_by_role("button", name="Manage layers").click()
    page.get_by_role("button", name="Edit", exact=True).nth(1).click()
    page.get_by_role("heading", name="Manage Fields").click()
    page.get_by_role("button", name="Add a new field").click()
    page.get_by_role("textbox", name="Field Name ✔").fill("foobar")
    page.get_by_label("Field Type").select_option("Boolean")
    page.get_by_role("button", name="Add filter for this field").click()
    page.get_by_role("textbox", name="Human readable name of the").fill("Foo Bar")
    expect(page.get_by_text("Yes/No")).to_be_checked()
    page.wait_for_timeout(300)  # Input throttling.
    page.get_by_text("Edit this field").click()
    expect(page.locator(".umap-filter span").filter(has_text="Foo Bar")).to_be_visible()
    with page.expect_response(re.compile(r".*/datalayer/update/")):
        page.get_by_role("button", name="Save").click()
    saved = DataLayer.objects.first()
    assert saved.settings["fields"] == [
        {
            "key": "mytype",
            "type": "String",
        },
        {
            "key": "name",
            "type": "String",
        },
        {
            "key": "mynumber",
            "type": "String",
        },
        {
            "key": "mydate",
            "type": "String",
        },
        {
            "key": "foobar",
            "type": "Boolean",
        },
    ]

    assert saved.settings["filters"] == [
        {
            "fieldKey": "foobar",
            "label": "Foo Bar",
            "widget": "Switch",
        },
    ]


def test_can_create_new_filter_on_map_from_panel(live_server, page, openmap):
    openmap.settings["properties"]["onLoadPanel"] = "datafilters"
    openmap.settings["properties"]["fields"] = [
        {"key": "name", "type": "String"},
        {"key": "foobar", "type": "Number"},
        {"key": "description", "type": "Text"},
    ]
    openmap.save()
    DataLayerFactory(map=openmap, data=DATALAYER_DATA1)
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    page.get_by_role("button", name="Manage filters").click()
    page.get_by_role("button", name="Add filter").first.click()
    page.get_by_label("Filter on").select_option("foobar")
    page.get_by_role("textbox", name="Human readable name").fill("Foo Bar")
    page.wait_for_timeout(300)
    page.get_by_text("Exclusive choice").click()
    page.get_by_role("button", name="OK").click()
    expect(
        page.locator(".panel.left").get_by_role("group", name="Foo Bar")
    ).to_be_visible()
    with page.expect_response(re.compile("./update/settings/.*")):
        page.get_by_role("button", name="Save", exact=True).click()
    saved = Map.objects.first()
    assert saved.settings["properties"]["filters"] == [
        {"fieldKey": "foobar", "label": "Foo Bar", "widget": "Radio"}
    ]


def test_undo_filter_creation_removes_it(live_server, page, openmap):
    openmap.settings["properties"]["onLoadPanel"] = "datafilters"
    openmap.settings["properties"]["fields"] = [
        {"key": "name", "type": "String"},
        {"key": "foobar", "type": "Number"},
    ]
    openmap.save()
    DataLayerFactory(map=openmap, data=DATALAYER_DATA1)
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    page.get_by_role("button", name="Manage filters").click()
    page.get_by_role("button", name="Add filter").first.click()
    page.get_by_label("Filter on").select_option("foobar")
    page.get_by_role("textbox", name="Human readable name").fill("Foo Bar")
    page.wait_for_timeout(300)  # Input throttling.
    page.get_by_role("button", name="OK").click()
    filter_group = page.locator(".panel.left").get_by_role("group", name="Foo Bar")
    expect(filter_group).to_be_visible()
    page.locator(".edit-undo").click()
    expect(filter_group).to_be_hidden()


def test_can_create_new_filter_on_datalayer_from_panel(live_server, page, openmap):
    openmap.settings["properties"]["fields"] = [
        {"key": "name", "type": "String"},
        {"key": "foobar", "type": "Number"},
        {"key": "description", "type": "Text"},
    ]
    openmap.save()
    datalayer = DataLayerFactory(map=openmap, data=DATALAYER_DATA1)
    page.goto(
        f"{live_server.url}{openmap.get_absolute_url()}?edit&onLoadPanel=datafilters"
    )
    page.get_by_role("button", name="Manage filters").click()
    page.get_by_role("button", name="Add filter").nth(1).click()
    expect(page.get_by_label("Apply filter to")).to_have_value(f"layer:{datalayer.pk}")
    page.get_by_label("Filter on").select_option("mynumber")
    page.get_by_role("textbox", name="Human readable name of the").fill("Foo Bar")
    page.wait_for_timeout(300)
    page.get_by_text("Exclusive choice").click()
    page.get_by_role("button", name="OK").click()
    expect(
        page.locator(".panel.left").get_by_role("group", name="Foo Bar")
    ).to_be_visible()
    with page.expect_response(re.compile("./datalayer/update/.*")):
        page.get_by_role("button", name="Save", exact=True).click()
    saved = DataLayer.objects.first()
    assert saved.settings["filters"] == [
        {"fieldKey": "mynumber", "label": "Foo Bar", "widget": "Radio"}
    ]


def test_can_edit_filter_from_panel(live_server, page, openmap):
    openmap.settings["properties"]["fields"] = [
        {"key": "name", "type": "String"},
        {"key": "foobar", "type": "Number"},
        {"key": "description", "type": "Text"},
    ]
    openmap.settings["properties"]["filters"] = [
        {"fieldKey": "foobar", "widget": "MinMax", "label": "Foo Bar"},
        {"fieldKey": "name", "widget": "Checkbox", "label": "Bar Foo"},
    ]
    openmap.save()
    page.goto(
        f"{live_server.url}{openmap.get_absolute_url()}?edit&onLoadPanel=datafilters"
    )
    page.get_by_role("group", name="Foo Bar").get_by_role("button").click()
    expect(page.get_by_label("Apply filter to")).to_have_value(f"map:{openmap.pk}")
    expect(page.get_by_label("Apply filter to")).to_be_disabled()
    page.get_by_role("textbox", name="Human readable name of the").fill("Foo Bar Baz")
    page.wait_for_timeout(300)  # Input throttling.
    page.get_by_role("button", name="OK").click()
    expect(
        page.get_by_role("group", name="Foo Bar Baz").locator("legend")
    ).to_be_visible()


def test_filter_with_enum(live_server, openmap, page, assert_screenshot):
    data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "name": "Point 2",
                    "products": "flour,vegetable,bread",
                },
                "geometry": {"type": "Point", "coordinates": [0.065918, 48.385442]},
            },
            {
                "type": "Feature",
                "properties": {
                    "name": "Point 1",
                    "products": "vegetable,bread",
                },
                "geometry": {"type": "Point", "coordinates": [3.55957, 49.767074]},
            },
            {
                "type": "Feature",
                "properties": {
                    "name": "Point 3",
                    "products": "flour,vegetable,milk,eggs",
                },
                "geometry": {"type": "Point", "coordinates": [0.856934, 45.290347]},
            },
        ],
        "properties": {
            "name": "Calque 1",
            "fields": [{"key": "products", "type": "Enum"}],
        },
    }
    DataLayerFactory(map=openmap, data=data)
    page.goto(
        f"{live_server.url}{openmap.get_absolute_url()}?edit&onLoadPanel=datafilters#6/48.948/1.670"
    )
    page.get_by_role("button", name="Manage filters").click()
    page.get_by_role("button", name="Add filter").nth(1).click()
    page.get_by_label("Filter on").select_option("products")
    page.get_by_role("button", name="OK").click()
    expect(
        page.locator(".umap-browser .filters span").filter(has_text="products")
    ).to_be_visible()
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(3)
    assert_screenshot(page, suffix="three-markers", ui=False)
    page.get_by_role("checkbox", name="bread").check()
    expect(features).to_have_count(2)
    assert_screenshot(page, suffix="two-markers", ui=False)
    page.get_by_role("checkbox", name="bread").uncheck()
    expect(features).to_have_count(3)
    assert_screenshot(page, suffix="three-markers", ui=False)
    page.get_by_role("checkbox", name="vegetable").check()
    expect(features).to_have_count(3)
    assert_screenshot(page, suffix="three-markers", ui=False)
    page.get_by_role("checkbox", name="milk").check()
    expect(features).to_have_count(1)
    assert_screenshot(page, suffix="one-marker", ui=False)


@pytest.mark.parametrize("on_layer", [False, True])
@pytest.mark.parametrize(
    "field,kind,widget,default,expected",
    [
        ("mytype", "String", "Checkbox", {"selected": ["odd"]}, 2),
        ("mytype", "String", "Radio", {"selected": ["even"]}, 2),
        ("mynumber", "Number", "MinMax", {"min": 12}, 2),
        ("mydate", "Date", "MinMax", {"min": "2024-04-14"}, 3),
        ("mydate", "Datetime", "MinMax", {"min": "2024-04-14T10:19:17Z"}, 3),
        ("active", "Boolean", "Switch", {"wanted": False}, 2),
    ],
)
def test_saved_default_filters_apply_on_load(
    live_server, page, map, on_layer, field, kind, widget, default, expected
):
    data = copy.deepcopy(DATALAYER_DATA1)
    data["features"][0]["properties"]["active"] = True
    data["features"][1]["properties"]["active"] = False
    data2 = copy.deepcopy(DATALAYER_DATA2)
    data2["features"][0]["properties"]["active"] = True
    data2["features"][1]["properties"]["active"] = False
    filters = [{"fieldKey": field, "widget": widget, "defaultValue": default}]
    fields = [{"key": field, "type": kind}]
    if on_layer:
        data["properties"].update(filters=filters, fields=fields)
        data2["properties"].update(filters=filters, fields=fields)
    else:
        map.settings["properties"].update(filters=filters, fields=fields)
        map.save()
    DataLayerFactory(map=map, data=data)
    DataLayerFactory(map=map, data=data2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    page.get_by_role("button", name="Open browser").click()
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(expected)
    page.locator(".filters summary").click()
    if widget == "Switch":
        for radio in page.get_by_role("radio", name="no", exact=True).all():
            expect(radio).to_be_checked()
    for details in page.locator(".umap-browser details[data-id]").all():
        if details.get_attribute("open") is None:
            details.locator(":scope > summary").click()
    page.get_by_role("button", name="Reset all", exact=True).click()
    expect(features).to_have_count(4)
    page.reload()
    page.get_by_role("button", name="Open browser").click()
    expect(features).to_have_count(expected)


def test_edit_save_and_remove_default_filter(live_server, page, openmap, tmp_path):
    openmap.settings["properties"].update(
        fields=[{"key": "mytype", "type": "String"}],
        filters=[{"fieldKey": "mytype", "widget": "Checkbox", "label": "My type"}],
    )
    openmap.save()
    DataLayerFactory(map=openmap, data=DATALAYER_DATA1)
    page.goto(
        f"{live_server.url}{openmap.get_absolute_url()}?edit&onLoadPanel=datafilters"
    )
    page.get_by_role("group", name="My type").get_by_role("button").click()
    defaults = page.get_by_role("group", name="Default filter value")
    expect(defaults.get_by_role("checkbox", name="odd")).not_to_be_checked()
    page.screenshot(path=str(tmp_path / "default-filter-before.png"))
    defaults.get_by_role("checkbox", name="odd").check()
    page.screenshot(path=str(tmp_path / "default-filter-after.png"))
    page.get_by_role("button", name="OK", exact=True).click()
    expect(page.locator(".umap-browser li.feature")).to_have_count(1)
    with page.expect_response(re.compile(".*/update/settings/.*")):
        page.get_by_role("button", name="Save", exact=True).click()
    openmap.refresh_from_db()
    assert openmap.settings["properties"]["filters"][0]["defaultValue"] == {
        "selected": ["odd"]
    }
    page.goto(
        f"{live_server.url}{openmap.get_absolute_url()}?edit&onLoadPanel=datafilters"
    )
    expect(page.locator(".umap-browser li.feature")).to_have_count(1)
    page.get_by_role("group", name="My type").get_by_role("button").click()
    defaults.get_by_role("checkbox", name="odd").uncheck()
    page.get_by_role("button", name="OK", exact=True).click()
    expect(page.locator(".umap-browser li.feature")).to_have_count(2)
    with page.expect_response(re.compile(".*/update/settings/.*")):
        page.get_by_role("button", name="Save", exact=True).click()
    openmap.refresh_from_db()
    assert "defaultValue" not in openmap.settings["properties"]["filters"][0]


def test_default_number_can_be_zero(live_server, page, openmap):
    data = copy.deepcopy(DATALAYER_DATA1)
    data["features"][0]["properties"]["mynumber"] = -1
    data["features"][1]["properties"]["mynumber"] = 1
    DataLayerFactory(map=openmap, data=data)
    openmap.settings["properties"].update(
        fields=[{"key": "mynumber", "type": "Number"}],
        filters=[{"fieldKey": "mynumber", "widget": "MinMax", "label": "Number"}],
    )
    openmap.save()
    page.goto(
        f"{live_server.url}{openmap.get_absolute_url()}?edit&onLoadPanel=datafilters"
    )
    page.get_by_role("group", name="Number").get_by_role("button").click()
    page.get_by_role("group", name="Default filter value").get_by_label("Min").fill("0")
    page.keyboard.press("Tab")
    page.get_by_role("button", name="OK", exact=True).click()
    expect(page.locator(".umap-browser li.feature")).to_have_count(1)
    with page.expect_response(re.compile(".*/update/settings/.*")):
        page.get_by_role("button", name="Save", exact=True).click()
    openmap.refresh_from_db()
    assert openmap.settings["properties"]["filters"][0]["defaultValue"] == {"min": 0}
    page.reload()
    expect(page.locator(".umap-browser li.feature")).to_have_count(1)


@pytest.mark.parametrize("on_layer", [False, True])
def test_create_date_filter_with_default(live_server, page, openmap, on_layer):
    data = copy.deepcopy(DATALAYER_DATA1)
    fields = [{"key": "mydate", "type": "Date"}]
    if on_layer:
        data["properties"]["fields"] = fields
    else:
        openmap.settings["properties"]["fields"] = fields
        openmap.save()
    layer = DataLayerFactory(map=openmap, data=data)
    page.goto(
        f"{live_server.url}{openmap.get_absolute_url()}?edit&onLoadPanel=datafilters"
    )
    page.get_by_role("button", name="Manage filters").click()
    page.get_by_role("button", name="Add filter").nth(int(on_layer)).click()
    page.get_by_label("Filter on").select_option("mydate")
    page.get_by_text("Min/Max", exact=True).click()
    defaults = page.get_by_role("group", name="Default filter value")
    defaults.get_by_label("From").fill("2024-04-01")
    page.keyboard.press("Tab")
    page.get_by_role("button", name="OK", exact=True).click()
    expect(page.locator(".umap-browser li.feature")).to_have_count(1)
    pattern = ".*/datalayer/update/.*" if on_layer else ".*/update/settings/.*"
    with page.expect_response(re.compile(pattern)):
        page.get_by_role("button", name="Save", exact=True).click()
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?onLoadPanel=datafilters")
    expect(page.locator(".umap-browser li.feature")).to_have_count(1)
    expect(page.get_by_label("From")).to_have_value("2024-04-01")
    if on_layer:
        layer.refresh_from_db()
        assert layer.settings["filters"][0]["defaultValue"]["min"].startswith(
            "2024-04-01"
        )
    else:
        openmap.refresh_from_db()
        assert openmap.settings["properties"]["filters"][0]["defaultValue"][
            "min"
        ].startswith("2024-04-01")


def test_default_calendar_date_in_western_timezone(live_server, map, browser, new_page):
    map.settings["properties"].update(
        fields=[{"key": "mydate", "type": "Date"}],
        filters=[
            {
                "fieldKey": "mydate",
                "widget": "MinMax",
                "defaultValue": {"min": "2024-04-14"},
            }
        ],
    )
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    with browser.new_context(
        timezone_id="America/Los_Angeles", locale="en-GB"
    ) as context:
        page = new_page(custom_context=context)
        page.goto(f"{live_server.url}{map.get_absolute_url()}?onLoadPanel=datafilters")
        expect(page.get_by_label("From")).to_have_value("2024-04-14")
        expect(page.locator(".umap-browser li.feature")).to_have_count(3)
