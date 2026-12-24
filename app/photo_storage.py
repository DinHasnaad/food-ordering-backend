# photo_storage.py (#46)
# RESTAURANT photos (shopfront or logo) live in a PRIVATE S3 bucket. Dishes don't have photos:
# their picture is an emoji the owner picks, to keep the SnackTrack look. Nobody can open a photo with a normal link;
# the backend hands out PRE-SIGNED URLs instead: a link signed with our AWS login that
# works for a few minutes only, for one file and one action.
#   upload link (POST) = lets the OWNER's browser send one photo straight to S3 (5 minutes)
#   view link   (GET)  = lets a CUSTOMER's browser show one photo (15 minutes)
# The photo never passes through our backend, and the database only stores its key
# (restaurants.photo_key).

import uuid
from functools import lru_cache

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings

UPLOAD_SECONDS = 5 * 60            # the upload link works for 5 minutes
VIEW_SECONDS = 15 * 60             # a view link works for 15 minutes (the menu asks again after that)
MAX_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB
# The only file types allowed, and the file ending each one gets in S3
PHOTO_TYPES = {"image/jpeg": "jpg", "image/png": "png"}


class PhotoStorageError(Exception):     # S3 not reachable, or the AWS login ran out -> 503
    pass


class PhotoStorage:
    # bucket = the bucket name; client = a boto3 S3 client (a fake one in the tests)
    def __init__(self, bucket: str, client):
        self.bucket = bucket
        self.client = client

    # A NEW random key for one restaurant, e.g. "restaurants/12/3f9a1c...e2.jpg".
    # Random (uuid4) so a new photo never overwrites an old one that a page may still show.
    def new_key(self, restaurant_id: int, content_type: str) -> str:
        return f"restaurants/{restaurant_id}/{uuid.uuid4().hex}.{PHOTO_TYPES[content_type]}"

    # The pre-signed UPLOAD (a "POST policy"). S3 ITSELF refuses the upload if the file is
    # bigger than 5 MB or not the type we signed, so the browser can't cheat the checks.
    # Gives back {"url": ..., "fields": {...}}: the browser sends the fields + the file to the url.
    def upload_form(self, key: str, content_type: str) -> dict:
        try:
            return self.client.generate_presigned_post(
                Bucket=self.bucket,
                Key=key,
                Fields={"Content-Type": content_type},
                Conditions=[
                    {"Content-Type": content_type},
                    ["content-length-range", 1, MAX_PHOTO_BYTES],
                ],
                ExpiresIn=UPLOAD_SECONDS,
            )
        except (BotoCoreError, ClientError) as error:
            raise PhotoStorageError("Photo upload is not working right now. Please try again.") from error

    # Is the file really in S3? (HEAD = ask about it without downloading it)
    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise PhotoStorageError("Photo upload is not working right now. Please try again.") from error
        except BotoCoreError as error:
            raise PhotoStorageError("Photo upload is not working right now. Please try again.") from error

    # The pre-signed VIEW link for one photo. Signing happens on our side (no call to AWS),
    # so it is quick even for a whole menu.
    def view_url(self, key: str) -> str | None:
        try:
            return self.client.generate_presigned_url(
                "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=VIEW_SECONDS)
        except (BotoCoreError, ClientError):
            return None       # can't sign: the page shows the placeholder instead


# ONE PhotoStorage for the whole app, made the first time it is needed (lru_cache = remember it).
# None when no bucket is set in .env (tests, or a laptop without AWS).
@lru_cache
def get_photo_storage() -> PhotoStorage | None:
    if not settings.s3_photos_bucket:
        return None
    session = boto3.Session(profile_name=settings.aws_profile or None, region_name=settings.aws_region)
    # signature_version s3v4 = the signing method S3 needs in eu-west-2 (London).
    # addressing_style "virtual" = links use the REGIONAL address
    # (bucket.s3.eu-west-2.amazonaws.com) instead of the global one (bucket.s3.amazonaws.com).
    # A new bucket can take up to a day to work on the global address: until then S3 answers
    # with a 307 redirect, and the browser blocks a redirected upload (CORS).
    config = boto3.session.Config(signature_version="s3v4", s3={"addressing_style": "virtual"})
    client = session.client("s3", config=config)
    return PhotoStorage(settings.s3_photos_bucket, client)


# The photo link for a restaurant: a pre-signed S3 link for the owner's photo,
# otherwise the old photo_url column (empty for the sample restaurants = cuisine emoji).
def restaurant_photo_url(restaurant, storage: PhotoStorage | None = None) -> str | None:
    key = getattr(restaurant, "photo_key", None)   # getattr: older test stand-ins have no photo_key
    storage = storage or get_photo_storage()
    if key and storage is not None:
        return storage.view_url(key)
    return getattr(restaurant, "photo_url", None)
