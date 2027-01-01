# conftest.py (notification-service)
# pytest reads this file FIRST. Two jobs:
#   1. Its folder (notification-service/) goes on Python's import path, so the tests can
#      "import notifications" whether pytest is started from the repo root or from here.
#   2. Test settings: a known JWT secret (the tests make their own tokens with it) and
#      no Kafka consumer (the tests never connect to Kafka or MongoDB).

from notifications.config import settings

settings.jwt_secret_key = "test-secret-for-notification-service"
settings.kafka_consumer_enabled = False
