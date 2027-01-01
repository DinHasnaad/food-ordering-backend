# test_consumer_retry.py (notification-service)
# Checks the Kafka consumer's retry rules (notifications/consumer.py) without Kafka.

from fakes import PAID
from notifications.consumer import handle_with_retry


# A saved event counts once and nothing goes to the dead-letter topic
def test_handled_first_time():
    dead = []
    assert handle_with_retry(PAID, lambda event: True, dead.append, "test", 0) == "saved"
    assert dead == []


# Fails twice, works the 3rd time -> saved, no dead letter
def test_retries_until_it_works():
    tries = []

    def flaky(event):
        tries.append(1)
        if len(tries) < 3:
            raise RuntimeError("MongoDB busy")
        return True

    dead = []
    assert handle_with_retry(PAID, flaky, dead.append, "test", 0) == "saved"
    assert len(tries) == 3
    assert dead == []


# Fails 3 times -> the event goes to the dead-letter topic with the error
def test_three_failures_go_to_dead_letter():
    def broken(event):
        raise RuntimeError("MongoDB down")

    dead = []
    assert handle_with_retry(PAID, broken, dead.append, "notification-service", 0) == "dead_letter"
    assert dead[0]["order_number"] == "ST-10011"
    assert dead[0]["error"] == "MongoDB down"
    assert dead[0]["failed_in"] == "notification-service"
