import json
import re
from io import BytesIO
from pathlib import Path

from PIL import Image

from umap.models import DataLayer

TILE_HEADERS = {
    "content_type": "image/png",
    "headers": {"Access-Control-Allow-Origin": "*"},
}


def colored_tile(color):
    buffer = BytesIO()
    Image.new("RGB", (256, 256), color).save(buffer, format="PNG")
    return buffer.getvalue()


def save_and_get_json(page):
    with page.expect_response(re.compile(r".*/datalayer/create/.*")):
        page.get_by_role("button", name="Save").click()
    datalayer = DataLayer.objects.last()
    return json.loads(Path(datalayer.geojson.path).read_text())
