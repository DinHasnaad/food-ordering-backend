# map_tiles.py (routes, #128 live rider map)
# The MAP PICTURES for the rider map come from Ordnance Survey (OS Maps API).
# A web map is made of small square pictures called TILES (256 x 256 pixels). Each tile is
# named by z/x/y: z = zoom level (bigger = closer), x and y = which square at that zoom.
# Leaflet (the map library in the browser) asks for the tiles it needs as the map moves.
#
# Why the browser asks US and not OS directly: the OS key must be sent with every tile.
# If the browser asked OS, anyone could read the key in the page. So this route is a small
# PROXY: browser -> GET /api/map/tiles/15/16384/10895.png -> this route adds the key and
# asks OS -> sends the picture back. The key stays on the backend (OS_MAPS_API_KEY in .env).
#
# Rules:
#   Rule 1: only zoom levels 7-16. These are OS "OpenData" (free) tiles; 17-20 are Premium
#           (they cost transactions), so we never ask for them.
#   Rule 2: no OS key in .env -> 503 (the map shows grey squares, the rest of the page works)
#   Rule 3: each tile is kept in memory once fetched (and the browser keeps it for a day),
#           so the same street isn't asked from OS again and again
#   Rule 4: OS down or slow -> 503 for that tile only

from collections import OrderedDict

import requests
from fastapi import APIRouter, HTTPException, Response
from opentelemetry.instrumentation.utils import suppress_instrumentation

from app.config import settings

router = APIRouter(prefix="/api/map", tags=["Rider map"])

# Road_3857 = the OS "Road" style in Web Mercator (EPSG:3857), the projection web maps use
OS_TILE_URL = "https://api.os.uk/maps/raster/v1/zxy/Road_3857/{z}/{x}/{y}.png"
MIN_ZOOM, MAX_ZOOM = 7, 16
TIMEOUT_SECONDS = 5
MAX_CACHED_TILES = 500            # about 10 MB of pictures at most

# Rule 3: an "LRU" cache (least recently used): when full, the tile not used for the
# longest time is dropped. OrderedDict remembers the order things were added/used.
tile_cache: OrderedDict[tuple[int, int, int], bytes] = OrderedDict()


def fetch_tile(z: int, x: int, y: int, http_get=requests.get) -> bytes:
    key = (z, x, y)
    if key in tile_cache:
        tile_cache.move_to_end(key)            # just used: move to the "newest" end
        return tile_cache[key]
    # suppress_instrumentation: no trace span for each tile (dozens per map, they would
    # bury the interesting traces in Tempo)
    with suppress_instrumentation():
        response = http_get(OS_TILE_URL.format(z=z, x=x, y=y),
                            headers={"key": settings.os_maps_api_key}, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    tile_cache[key] = response.content
    if len(tile_cache) > MAX_CACHED_TILES:
        tile_cache.popitem(last=False)         # drop the oldest
    return response.content


# GET /api/map/tiles/15/16384/10895.png -> one map picture (no login: it's just a street map)
@router.get("/tiles/{z}/{x}/{y}.png")
def map_tile(z: int, x: int, y: int):
    if not MIN_ZOOM <= z <= MAX_ZOOM:                          # Rule 1
        raise HTTPException(status_code=404, detail="Zoom level not available")
    if not settings.os_maps_api_key:                           # Rule 2
        raise HTTPException(status_code=503, detail="Map tiles are switched off")
    try:
        picture = fetch_tile(z, x, y)
    except requests.RequestException:                          # Rule 4
        raise HTTPException(status_code=503, detail="Map service is not available")
    # Cache-Control: the browser keeps the tile for a day (86400 seconds)
    return Response(content=picture, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})
