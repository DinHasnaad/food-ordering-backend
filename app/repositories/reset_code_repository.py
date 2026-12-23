# reset_code_repository.py (#13)
# The ONLY place that reads or writes forgot-password codes in Redis.
# (Like the other repositories: the service has the rules, this file only stores.)
#
# Two keys per email:
#   reset:<email>       a HASH (like a small dictionary) {"code_hash": "...", "tries": "0"}
#                       with an expiry of 10 minutes -> Redis deletes it by itself
#   reset-wait:<email>  just "1", expiry 60 seconds -> "a code was asked for very recently"

CODE_SECONDS = 600       # a code lasts 10 minutes
WAIT_SECONDS = 60        # a new code can be asked for after 60 seconds


class ResetCodeRepository:
    def __init__(self, redis_client):
        self.redis = redis_client

    # Is the 60-second wait still running for this email?
    def is_waiting(self, email: str) -> bool:
        return self.redis.exists(f"reset-wait:{email}") == 1

    # Start the 60-second wait (SET key value EX 60)
    def start_wait(self, email: str):
        self.redis.set(f"reset-wait:{email}", "1", ex=WAIT_SECONDS)

    # Save a NEW code (its hash), replacing any old one, with 0 tries and a 10-minute expiry.
    # A PIPELINE sends the 3 commands together, so nobody can see a half-saved code.
    def save(self, email: str, code_hash: str):
        key = f"reset:{email}"
        pipe = self.redis.pipeline()
        pipe.delete(key)                                          # the old code stops working
        pipe.hset(key, mapping={"code_hash": code_hash, "tries": 0})
        pipe.expire(key, CODE_SECONDS)
        pipe.execute()

    # The saved code, e.g. {"code_hash": "...", "tries": 2}, or None if expired / never asked
    def get(self, email: str) -> dict | None:
        data = self.redis.hgetall(f"reset:{email}")
        if not data:
            return None
        return {"code_hash": data["code_hash"], "tries": int(data["tries"])}

    # One more wrong try. HINCRBY adds 1 inside Redis and gives back the new number.
    def add_wrong_try(self, email: str) -> int:
        return self.redis.hincrby(f"reset:{email}", "tries", 1)

    # Remove the code (used, or too many wrong tries)
    def delete(self, email: str):
        self.redis.delete(f"reset:{email}")
