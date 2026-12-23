# password_reset_service.py (#13)
# The RULES for "Forgot password?": email a 6-digit code, then let the customer
# set a new password with that code.
# It is GIVEN its helpers (real ones in the app, fakes in the tests):
#   users          = UserRepository          (find the user, save the new password)
#   codes          = ResetCodeRepository     (the codes in Redis)
#   refresh_tokens = RefreshTokenRepository  (log out everywhere)
#   email_sender   = SmtpEmailSender         (Mailpit on the laptop)

import hashlib
import hmac
import secrets

import bcrypt

MAX_WRONG_TRIES = 5


class TooSoonError(Exception):           # asked again within 60 seconds -> 429
    pass


class GoogleAccountError(Exception):     # the account has no password -> 400
    pass


class CodeError(Exception):              # wrong, expired or cancelled code -> 400
    pass


# Hash a code with SHA-256 (64 characters). Codes only live 10 minutes and are
# cancelled after 5 wrong tries, so a fast hash is enough here (passwords use bcrypt).
def hash_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


# A random 6-digit code. "secrets" is made for security (unpredictable);
# "random" is not. zfill(6) keeps leading zeros: 4821 -> "004821".
def make_six_digit_code() -> str:
    return str(secrets.randbelow(1_000_000)).zfill(6)


class PasswordResetService:
    def __init__(self, users, codes, refresh_tokens, email_sender, make_code=make_six_digit_code):
        self.users = users
        self.codes = codes
        self.refresh_tokens = refresh_tokens
        self.email_sender = email_sender
        self.make_code = make_code          # a test passes a function that gives a known code

    # Step 1: the customer types their email and presses "Send code"
    def request_code(self, email: str):
        email = email.strip().lower()

        # Rule 1: one code per 60 seconds per email. Checked for EVERY email (even unknown
        # ones), so the wait message never shows whether an account exists.
        if self.codes.is_waiting(email):
            raise TooSoonError("Please wait a minute before asking for a new code.")
        self.codes.start_wait(email)

        # Rule 2: unknown email -> do nothing. The route shows the SAME message either way
        # ("If that email is registered, we've sent a code"), so nobody can test emails.
        user = self.users.get_by_email(email)
        if user is None:
            return

        # Rule 3: a Google-only account has no password to reset
        if user.hashed_password is None:
            raise GoogleAccountError("This account uses Google. Please log in with Google instead.")

        # Rule 4: make a code, save only its HASH in Redis (10 minutes, replaces the old one)
        code = self.make_code()
        self.codes.save(email, hash_code(code))

        # Rule 5: email the code (on the laptop it lands in Mailpit, localhost:8025)
        self.email_sender.send(
            to=email,
            subject="Your SnackTrack password reset code",
            text=f"Your code is {code}. It works once and runs out in 10 minutes.\n"
                 "If you didn't ask for it, ignore this email.",
            html=f"<p>Your code is <strong style='font-size:24px'>{code}</strong></p>"
                 "<p>It works once and runs out in 10 minutes.</p>"
                 "<p>If you didn't ask for it, ignore this email.</p>",
        )

    # Step 2: the customer types the code and a new password
    def reset_password(self, email: str, code: str, new_password: str):
        email = email.strip().lower()

        # Rule 6: no code saved = it expired after 10 minutes, was used, or was cancelled
        saved = self.codes.get(email)
        if saved is None:
            raise CodeError("This code has expired. Please ask for a new code.")

        # Rule 7: wrong code -> count it; after 5 wrong tries the code is cancelled.
        # hmac.compare_digest compares in the same time whether 1 or 64 characters match,
        # so an attacker can't learn anything from how long the check takes.
        if not hmac.compare_digest(hash_code(code), saved["code_hash"]):
            tries = self.codes.add_wrong_try(email)
            if tries >= MAX_WRONG_TRIES:
                self.codes.delete(email)
                raise CodeError("Too many wrong codes. Please ask for a new code.")
            raise CodeError(f"Wrong code. {MAX_WRONG_TRIES - tries} tries left.")

        # Rule 8: correct -> delete the code FIRST, so it works only once
        self.codes.delete(email)

        # Rule 9: save the new password (bcrypt hash, like sign up)
        user = self.users.get_by_email(email)
        if user is None:                       # account deleted in the meantime
            raise CodeError("This code has expired. Please ask for a new code.")
        user.hashed_password = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
        self.users.update(user)

        # Rule 10: log out everywhere: every old refresh token stops working
        self.refresh_tokens.revoke_all_for_user(user.id)
