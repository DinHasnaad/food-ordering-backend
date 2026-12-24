# test_restaurant_photos.py (#46)
# Tests the restaurant photo (pre-signed S3 upload, then save) and the dish emoji choice.
# No real AWS: a fake photo storage, and a real boto3 client with FAKE keys
# (signing a link happens on our side, so it works without calling AWS).

import base64
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from botocore.config import Config
from fastapi.testclient import TestClient

from app.csrf import make_csrf_token
from app.main import app
from app.models.restaurant import APPROVED, PENDING, Restaurant
from app.photo_storage import MAX_PHOTO_BYTES, VIEW_SECONDS, PhotoStorage, restaurant_photo_url
from app.restaurant.router import get_owner_service
from app.restaurant.schemas import DishIn, PhotoUploadIn
from app.restaurant.service import BadPhotoError, NotYourRestaurantError, OwnerService, PhotosOffError
from app.security import create_access_token
from tests.test_owner_dishes import FakeOwnerDishes, new_dish

SAM, AMY = 10, 20


# A pretend S3: remembers which keys were "uploaded"
class FakeStorage(PhotoStorage):
    def __init__(self):
        super().__init__("din-test-bucket", client=None)
        self.uploaded = set()

    def upload_form(self, key, content_type):
        return {"url": "https://s3.example/din-test-bucket", "fields": {"key": key, "Content-Type": content_type}}

    def exists(self, key):
        return key in self.uploaded

    def view_url(self, key):
        return f"https://s3.example/{key}?signed"


# The owner-dishes fake, plus update() for saving a restaurant
class FakeRepo(FakeOwnerDishes):
    def __init__(self):
        super().__init__()
        for restaurant in self.restaurants:      # the details the owner's page shows
            restaurant.cuisine, restaurant.description = "Wraps", None
            restaurant.address_line, restaurant.postcode = "1 High Road", "IG1 1LL"
            restaurant.opening_hours, restaurant.delivery_radius_miles = {"mon": "11:00-22:00"}, 2

    def update(self, restaurant):
        return restaurant


def make_service(storage="fake"):
    repo = FakeRepo()                  # Sam owns restaurant 1, Amy owns restaurant 2 (both approved)
    storage = FakeStorage() if storage == "fake" else storage
    return OwnerService(repo, postcode_client=None, photo_storage=storage), repo, storage


# Rule 13: the owner gets a 5-minute upload for a NEW key inside their restaurant's folder
def test_owner_gets_upload_link():
    service, _, _ = make_service()
    form = service.photo_upload(SAM, 1, "image/png")
    assert form["key"].startswith("restaurants/1/") and form["key"].endswith(".png")
    assert form["fields"]["Content-Type"] == "image/png"


# Rule 13: another owner can't get an upload link for Sam's restaurant
def test_other_owner_cannot_upload():
    service, _, _ = make_service()
    with pytest.raises(NotYourRestaurantError):
        service.photo_upload(AMY, 1, "image/jpeg")


# Only JPG or PNG, 5 MB at most
def test_wrong_file_type_or_size_is_refused():
    with pytest.raises(ValueError):
        PhotoUploadIn(content_type="image/gif", size_bytes=1000)
    with pytest.raises(ValueError):
        PhotoUploadIn(content_type="image/png", size_bytes=MAX_PHOTO_BYTES + 1)
    assert PhotoUploadIn(content_type="image/jpeg", size_bytes=MAX_PHOTO_BYTES).size_bytes == MAX_PHOTO_BYTES


# Rule 14: the key must be this restaurant's, and really uploaded; then the restaurant goes back to pending
def test_save_photo_rules():
    service, repo, storage = make_service()
    key = service.photo_upload(SAM, 1, "image/jpeg")["key"]
    with pytest.raises(BadPhotoError):
        service.save_photo(SAM, 1, key)                          # not uploaded yet
    with pytest.raises(BadPhotoError):
        service.save_photo(SAM, 1, "restaurants/2/someone-else.jpg")   # Amy's folder
    storage.uploaded.add(key)
    restaurant = service.save_photo(SAM, 1, key)
    assert restaurant.photo_key == key
    assert restaurant.status == PENDING                          # the admin checks the photo first


# No bucket in .env = photos turned off: a clear error, not a crash
def test_photos_off():
    service, _, _ = make_service(storage=None)
    with pytest.raises(PhotosOffError):
        service.photo_upload(SAM, 1, "image/png")


# The REAL PhotoStorage with a real boto3 client (fake keys, no network):
# the upload policy makes S3 itself refuse files over 5 MB or of another type,
# and the view link is signed and lasts 15 minutes
def test_real_presigned_links():
    client = boto3.client("s3", region_name="eu-west-2", aws_access_key_id="FAKE", aws_secret_access_key="FAKE",
                          config=Config(signature_version="s3v4"))
    storage = PhotoStorage("din-test-bucket", client)
    form = storage.upload_form("restaurants/1/a.png", "image/png")
    policy = json.loads(base64.b64decode(form["fields"]["policy"]))
    assert ["content-length-range", 1, MAX_PHOTO_BYTES] in policy["conditions"]
    assert {"Content-Type": "image/png"} in policy["conditions"]
    link = urlparse(storage.view_url("restaurants/1/a.png"))
    query = parse_qs(link.query)
    assert "X-Amz-Signature" in query
    assert query["X-Amz-Expires"] == [str(VIEW_SECONDS)]


# A restaurant without an owner's photo keeps its old photo_url (None = cuisine emoji)
def test_photo_url_falls_back():
    storage = FakeStorage()
    assert restaurant_photo_url(SimpleNamespace(photo_url=None, photo_key=None), storage) is None
    with_photo = Restaurant(name="Sam's Kitchen", photo_key="restaurants/1/a.jpg", status=APPROVED)
    assert restaurant_photo_url(with_photo, storage) == "https://s3.example/restaurants/1/a.jpg?signed"


# Dish picture = an emoji from the list only
def test_dish_emoji():
    service, _, _ = make_service()
    dish = service.add_dish(SAM, 1, new_dish(emoji="🥟"))
    assert dish.emoji == "🥟"
    with pytest.raises(ValueError):
        DishIn(**{**new_dish().model_dump(), "emoji": "🚗"})       # not food


# --- Through the real routes ---

def headers(user_id, role="restaurant_owner"):
    return {"Authorization": f"Bearer {create_access_token(user_id, role)}", "X-CSRF-Token": make_csrf_token()}


def test_photo_routes(monkeypatch):
    service, _, storage = make_service()
    app.dependency_overrides[get_owner_service] = lambda: service
    # the page's photo links come from the app-wide storage: use the fake one here
    monkeypatch.setattr("app.photo_storage.get_photo_storage", lambda: storage)
    try:
        client = TestClient(app)
        body = {"content_type": "image/jpeg", "size_bytes": 120000}
        upload = client.post("/api/owner/restaurants/1/photo-upload", json=body, headers=headers(SAM))
        assert upload.status_code == 200
        key = upload.json()["key"]
        storage.uploaded.add(key)                                # pretend the browser sent it to S3
        saved = client.put("/api/owner/restaurants/1/photo", json={"key": key}, headers=headers(SAM))
        assert saved.json()["status"] == "pending"
        assert saved.json()["photo_url"] == f"https://s3.example/{key}?signed"
        assert client.post("/api/owner/restaurants/1/photo-upload", json={**body, "content_type": "image/gif"},
                           headers=headers(SAM)).status_code == 422
        assert client.post("/api/owner/restaurants/1/photo-upload", json=body,
                           headers=headers(1, "customer")).status_code == 403
    finally:
        app.dependency_overrides.clear()
