from copy import deepcopy

import pytest
from playwright.sync_api import expect

from ..base import DataLayerFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def setup_map(map):
    # Rules are asserted through the feature previews the browser displays.
    map.settings["properties"]["onLoadPanel"] = "databrowser"
    map.settings["properties"]["zoom"] = 6
    map.settings["geometry"] = {"type": "Point", "coordinates": [1.890, 48.093]}
    map.save()


DATALAYER_DATA1 = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {
                "mytype": "even",
                "name": "Point 2",
                "mynumber": 10,
                "myboolean": True,
                "mydate": "2024/04/14 12:19:17",
                "maybeempty": "not empty",
                "onlyinone": "blah",
            },
            "geometry": {"type": "Point", "coordinates": [0.065918, 48.385442]},
        },
        {
            "type": "Feature",
            "properties": {
                "mytype": "odd",
                "name": "Point 1",
                "mynumber": 12,
                "myboolean": False,
                "mydate": "2024/03/13 12:20:20",
                "maybeempty": "",
                "onlyinone": "ffff",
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
                "myboolean": "true",
                "mydate": "2024/08/18 13:14:15",
                "maybeempty": None,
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
        {
            "type": "Feature",
            "properties": {
                "mytype": "odd",
                "name": "Point 5",
                "mynumber": 10,
                "mydate": "2024-04-14T10:19:17.000Z",
                "myboolean": "notaboolean",
                "maybeempty": "foo",
            },
            "geometry": {"type": "Point", "coordinates": [4.1, 47.3]},
        },
    ],
    "properties": {
        "name": "Calque 2",
    },
}


def test_simple_equal_rule_at_load(live_server, page, map, assert_screenshot):
    map.settings["properties"]["fields"] = [
        {"key": "mytype", "type": "String"},
    ]
    map.settings["properties"]["rules"] = [
        {"condition": "mytype=odd", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, ui=False)


def test_simple_not_equal_rule_at_load(
    live_server, page, map, wait_for_loaded, assert_screenshot
):
    map.settings["properties"]["fields"] = [
        {"key": "mytype", "type": "String"},
    ]
    map.settings["properties"]["rules"] = [
        {"condition": "mytype!=even", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    wait_for_loaded(page)
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, ui=False)


def test_gt_rule_with_number_at_load(live_server, page, map, assert_screenshot):
    map.settings["properties"]["fields"] = [
        {"key": "mynumber", "type": "Number"},
    ]
    map.settings["properties"]["rules"] = [
        {"condition": "mynumber>10", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(2)
    assert_screenshot(page, ui=False)


def test_lt_rule_with_number_at_load(live_server, page, map, assert_screenshot):
    map.settings["properties"]["fields"] = [
        {"key": "mynumber", "type": "Number"},
    ]
    map.settings["properties"]["rules"] = [
        {"condition": "mynumber<14", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(4)
    assert_screenshot(page, ui=False)


def test_lt_rule_with_float_at_load(live_server, page, map, assert_screenshot):
    map.settings["properties"]["rules"] = [
        {"condition": "mynumber<12.3", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(4)
    assert_screenshot(page, ui=False)


def test_equal_rule_with_boolean_at_load(live_server, page, map, assert_screenshot):
    map.settings["properties"]["rules"] = [
        {"condition": "myboolean=true", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(2)
    assert_screenshot(page, ui=False)


def test_equal_rule_with_boolean_not_true_at_load(
    live_server, page, map, assert_screenshot
):
    map.settings["properties"]["rules"] = [
        {"condition": "myboolean!=true", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, ui=False)


def test_equal_rule_with_boolean_false_at_load(
    live_server, page, map, assert_screenshot
):
    map.settings["properties"]["rules"] = [
        {"condition": "myboolean=false", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(1)
    assert_screenshot(page, ui=False)


def test_equal_rule_with_boolean_not_false_at_load(
    live_server, page, map, assert_screenshot
):
    map.settings["properties"]["rules"] = [
        {"condition": "myboolean!=false", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(4)
    assert_screenshot(page, ui=False)


def test_empty_rule_at_load(live_server, page, map, assert_screenshot):
    map.settings["properties"]["rules"] = [
        {"condition": "maybeempty=", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, ui=False)


def test_not_empty_rule_at_load(live_server, page, map, assert_screenshot):
    map.settings["properties"]["rules"] = [
        {"condition": "maybeempty!=", "properties": {"color": "aliceblue"}}
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(2)
    assert_screenshot(page, ui=False)


def test_can_create_new_rule(live_server, page, openmap, assert_screenshot):
    DataLayerFactory(map=openmap, data=DATALAYER_DATA1)
    DataLayerFactory(map=openmap, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(0)
    assert_screenshot(page, suffix="no-rule", ui=False)
    page.get_by_role("button", name="Edit").click()
    page.get_by_role("button", name="Map advanced properties").click()
    page.get_by_text("Conditional style rules").click()
    page.get_by_role("button", name="Add rule").click()
    page.locator("input[name=condition]").click()
    page.locator("input[name=condition]").fill("mytype=odd")
    page.locator(".umap-field-color .define").first.click()
    page.get_by_title("AliceBlue").first.click()
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, suffix="rule-applied", ui=False)
    page.locator(".edit-undo").click()
    expect(aliceblue).to_have_count(0)
    assert_screenshot(page, suffix="no-rule", ui=False)


def test_rule_can_remove_stroke(live_server, page, openmap, assert_screenshot):
    data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"mytype": mytype},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[x, 48], [x + 1, 48], [x + 1, 49], [x, 48]]],
                },
            }
            for mytype, x in [("even", 1), ("odd", 3)]
        ],
    }
    DataLayerFactory(map=openmap, data=data)
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}")
    assert_screenshot(page, suffix="with-stroke", ui=False)
    page.get_by_role("button", name="Edit").click()
    page.get_by_role("button", name="Map advanced properties").click()
    page.get_by_text("Conditional style rules").click()
    page.get_by_role("button", name="Add rule").click()
    page.locator("input[name=condition]").fill("mytype=odd")
    page.locator(".umap-field-stroke .define").click()
    page.locator(".umap-field-stroke .show-on-defined label").first.click()
    assert_screenshot(page, suffix="odd-without-stroke", ui=False)


def test_can_deactivate_rule_from_list(live_server, page, openmap, assert_screenshot):
    openmap.settings["properties"]["rules"] = [
        {"condition": "mytype=odd", "properties": {"color": "aliceblue"}}
    ]
    openmap.save()
    DataLayerFactory(map=openmap, data=DATALAYER_DATA1)
    DataLayerFactory(map=openmap, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, suffix="rule-on", ui=False)
    page.get_by_role("button", name="Edit").click()
    page.get_by_role("button", name="Map advanced properties").click()
    page.get_by_text("Conditional style rules").click()
    page.get_by_role("button", name="Toggle rule").click()
    expect(aliceblue).to_have_count(0)
    assert_screenshot(page, suffix="rule-off", ui=False)
    page.get_by_role("button", name="Toggle rule").click()
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, suffix="rule-on", ui=False)


def test_autocomplete_datalist(live_server, page, openmap):
    openmap.settings["properties"]["fields"] = [
        {"key": "myboolean", "type": "String"},
        {"key": "mytype", "type": "String"},
        {"key": "mynumber", "type": "String"},
        {"key": "mydate", "type": "String"},
        {"key": "name", "type": "String"},
        {"key": "maybeempty", "type": "String"},
        {"key": "onlyinone", "type": "String"},
    ]
    openmap.save()
    DataLayerFactory(map=openmap, data=DATALAYER_DATA1)
    page.goto(f"{live_server.url}{openmap.get_absolute_url()}?edit")
    page.get_by_role("button", name="Map advanced properties").click()
    page.locator("summary").filter(has_text="Conditional style rules").click()
    page.get_by_role("button", name="Add rule").click()
    panel = page.locator(".panel.right.on")
    datalist = panel.locator(".umap-field-condition datalist option")
    expect(datalist).to_have_count(7)
    values = {option.inner_text() for option in datalist.all()}
    assert values == {
        "myboolean",
        "mytype",
        "mynumber",
        "mydate",
        "name",
        "maybeempty",
        "onlyinone",
    }
    page.get_by_placeholder("key=value or key!=value").fill("mytype")
    expect(datalist).to_have_count(4)
    values = {option.inner_text() for option in datalist.all()}
    assert values == {"mytype=", "mytype!=", "mytype>", "mytype<"}
    page.get_by_placeholder("key=value or key!=value").fill("mytype=")
    expect(datalist).to_have_count(2)
    values = {option.inner_text() for option in datalist.all()}
    assert values == {"mytype=even", "mytype=odd"}


def test_can_combine_rules(live_server, page, map, assert_screenshot):
    map.settings["properties"]["rules"] = [
        {"condition": "mytype=odd", "properties": {"color": "aliceblue"}},
        {"condition": "mynumber>10", "properties": {"iconClass": "Drop"}},
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, ui=False)


def test_first_matching_rule_wins_on_given_property(
    live_server, page, map, assert_screenshot
):
    map.settings["properties"]["rules"] = [
        {"condition": "mytype=odd", "properties": {"color": "aliceblue"}},
        {"condition": "mytype!=even", "properties": {"color": "darkred"}},
    ]
    map.save()
    DataLayerFactory(map=map, data=DATALAYER_DATA1)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(3)
    assert_screenshot(page, ui=False)


def test_rules_from_datalayer(live_server, page, map, assert_screenshot):
    map.settings["properties"]["rules"] = [
        {"condition": "mytype=odd", "properties": {"color": "darkred"}}
    ]
    map.save()
    data = deepcopy(DATALAYER_DATA1)
    data["properties"]["rules"] = [
        {"condition": "mytype=odd", "properties": {"color": "aliceblue"}}
    ]
    DataLayerFactory(map=map, data=data)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    features = page.locator(".umap-browser li.feature")
    expect(features).to_have_count(5)
    # Alice Blue should only affect layer 1
    aliceblue = page.locator(
        '.umap-browser .feature-color[style*="background-color: aliceblue"]'
    )
    expect(aliceblue).to_have_count(1)
    # Dark Red as for map global rules
    darkred = page.locator(
        '.umap-browser .feature-color[style*="background-color: darkred"]'
    )
    expect(darkred).to_have_count(2)
    assert_screenshot(page, ui=False)


def test_rules_in_caption(live_server, page, map):
    map.settings["properties"]["rules"] = [
        {
            "condition": "mytype=odd",
            "name": "Rule shown twice",
            "properties": {"color": "darkred"},
        },
        {
            "condition": "onlyinone=fff",
            "name": "Rule shown once",
            "properties": {"color": "darkred"},
        },
    ]
    map.settings["properties"]["onLoadPanel"] = "caption"
    map.save()
    data = deepcopy(DATALAYER_DATA1)
    data["properties"]["rules"] = [
        {
            "condition": "myboolean=true",
            "name": "Rule shown also once",
            "properties": {"color": "aliceblue"},
        }
    ]
    DataLayerFactory(map=map, data=data)
    DataLayerFactory(map=map, data=DATALAYER_DATA2)
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    panel = page.locator(".panel.left.on")
    expect(panel.get_by_text("Rule shown twice")).to_have_count(2)
    expect(panel.get_by_text("Rule shown once")).to_have_count(1)
    expect(panel.get_by_text("Rule shown also once")).to_have_count(1)
