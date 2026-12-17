import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.django_db


def test_scale_control(map, live_server, datalayer, page):
    control = page.locator(".ol-scale-line")
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(control).to_be_visible()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?scaleControl=false")
    expect(control).to_be_hidden()


def test_datalayers_control(map, live_server, datalayer, page):
    control = page.locator(".umap-control-browse")
    browser = page.locator(".umap-browser")
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(control).to_be_visible()
    expect(browser).to_be_hidden()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?datalayersControl=true")
    expect(control).to_be_visible()
    expect(browser).to_be_hidden()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?datalayersControl=null")
    expect(control).to_be_hidden()
    expect(browser).to_be_hidden()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?datalayersControl=false")
    expect(control).to_be_hidden()
    expect(browser).to_be_hidden()
    # Retrocompat
    page.goto(f"{live_server.url}{map.get_absolute_url()}?datalayersControl=expanded")
    expect(control).to_be_visible()
    expect(browser).to_be_visible()
    # Should not override onLoadPanel
    page.goto(
        f"{live_server.url}{map.get_absolute_url()}?datalayersControl=expanded&onLoadPanel=caption"
    )
    expect(control).to_be_visible()
    expect(browser).to_be_hidden()
    expect(page.locator(".umap-caption")).to_be_visible()


def test_zoom_control(map, live_server, datalayer, page):
    control = page.locator(".umap-control-zoom")
    page.goto(f"{live_server.url}{map.get_absolute_url()}")
    expect(control).to_be_visible()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?zoomControl=false")
    expect(control).to_be_hidden()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?zoomControl=true")
    expect(control).to_be_visible()
    page.goto(f"{live_server.url}{map.get_absolute_url()}?zoomControl=null")
    expect(control).to_be_hidden()
    page.locator(".umap-control-more").click()
    expect(control).to_be_visible()
