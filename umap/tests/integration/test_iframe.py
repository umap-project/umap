from playwright.sync_api import expect


def test_home_control_is_hidden(live_server, map, tilelayer, page):
    body = f"""
    <html>
        <head></head>
        <body>
            <iframe style="width: 100%; height: 300px; border: 0;" allowfullscreen allow="geolocation"
            src="{map.get_absolute_url()}?scaleControl=false&miniMap=false&zoomControl=true&editMode=disabled&moreControl=true&searchControl=null&tilelayersControl=null&embedControl=null&datalayersControl=true&onLoadPanel=caption&captionBar=false&captionMenus=true"></iframe>
        </body>
    </html>
    """

    def handle(route):
        route.fulfill(body=body)

    url = f"{live_server.url}/test-iframe"
    # Intercept the route
    page.route(url, handle)

    page.goto(url)
    expect(
        page.locator("iframe").content_frame.get_by_role("link", name="Home logo")
    ).to_be_hidden()


def test_host_page_should_not_scroll_to_the_map(live_server, map, tilelayer, page):
    body = f"""
    <html>
        <head></head>
        <body>
            <div style="height: 3000px;"></div>
            <iframe style="width: 100%; height: 300px; border: 0;"
            src="{map.get_absolute_url()}"></iframe>
        </body>
    </html>
    """

    def handle(route):
        route.fulfill(body=body)

    url = f"{live_server.url}/test-iframe"
    page.route(url, handle)

    page.goto(url)
    page.locator("iframe").content_frame.locator(".umap-loaded").wait_for()
    assert page.evaluate("window.scrollY") == 0


def test_wheel_zooms_the_map_only_once_clicked(live_server, map, tilelayer, page):
    body = f"""
    <html>
        <head></head>
        <body>
            <iframe style="width: 100%; height: 300px; border: 0;"
            src="{map.get_absolute_url()}"></iframe>
            <div style="height: 3000px;"></div>
        </body>
    </html>
    """

    def handle(route):
        route.fulfill(body=body)

    url = f"{live_server.url}/test-iframe"
    page.route(url, handle)

    page.goto(url)
    frame = page.locator("iframe").element_handle().content_frame()
    frame.locator(".umap-loaded").wait_for()
    frame.wait_for_function("location.hash.startsWith('#7/')")
    page.mouse.move(400, 150)
    page.mouse.wheel(0, 120)
    # The host page only scrolls when the map lets the wheel event through.
    page.wait_for_function("window.scrollY > 0")
    assert frame.evaluate("location.hash").startswith("#7/")
    page.mouse.click(400, 150)
    page.mouse.wheel(0, 120)
    frame.wait_for_function("!location.hash.startsWith('#7/')")
