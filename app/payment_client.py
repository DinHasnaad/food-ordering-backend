# payment_client.py
# Talks to Stripe in TEST MODE (#41 part 2). Test mode = test cards only, never real money.
# Like postcode_client.py, it is a "repository" for an OUTSIDE service:
# the service layer asks it to create or check a payment and never calls Stripe itself.
# A test passes a FAKE client instead, so tests need no internet and no Stripe key.

import stripe


class StripePaymentClient:
    # secret_key = the sk_test_... key from .env
    def __init__(self, secret_key: str):
        # StripeClient = the official Stripe library's way of calling the Stripe API
        self.stripe = stripe.StripeClient(secret_key)

    # Asks Stripe to get ready to take a payment of "amount_pennies" in GBP.
    # Stripe answers with a PaymentIntent: think of it as "a payment waiting for a card".
    # Returns (payment intent id, client secret).
    #   - the id ("pi_...") is saved in our payments table
    #   - the client secret goes to the browser, so Stripe's card box can pay THIS payment
    def create_payment(self, amount_pennies: int, description: str) -> tuple[str, str]:
        intent = self.stripe.v1.payment_intents.create(params={
            "amount": amount_pennies,               # Stripe counts money in pennies: £13.02 = 1302
            "currency": "gbp",
            "payment_method_types": ["card"],        # cards only (no bank redirects)
            "description": description,              # shows on the Stripe dashboard
        })
        return intent.id, intent.client_secret

    # Asks Stripe what really happened to a payment.
    # Returns (status, amount in pennies). status "succeeded" = the money was taken.
    def get_payment(self, payment_id: str) -> tuple[str, int]:
        intent = self.stripe.v1.payment_intents.retrieve(payment_id)
        return intent.status, intent.amount
