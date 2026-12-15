# payment_client.py
# Talks to Stripe in TEST MODE (#41 part 2). Test mode = test cards only, never real money.
# Like postcode_client.py, it is a "repository" for an OUTSIDE service:
# the service layer asks it to create or check a payment and never calls Stripe itself.
# A test passes a FAKE client instead, so tests need no internet and no Stripe key.

import stripe


# Stripe said no to OUR request (e.g. wrong key, wrong setting) or could not be reached.
# The router turns this into a 503 with a clear message, instead of a crash (500).
class PaymentServiceError(Exception):
    pass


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
        try:
            intent = self.stripe.v1.payment_intents.create(params={
                "amount": amount_pennies,           # Stripe counts money in pennies: £13.02 = 1302
                "currency": "gbp",
                # No payment_method_types here: Stripe now picks the payment methods from the
                # Dashboard settings. The card box in the browser is set to cards only.
                "description": description,          # shows on the Stripe dashboard
            })
        except stripe.StripeError as error:
            # stripe.StripeError = the parent class of every error the Stripe library raises
            print(f"Stripe error: {error}")          # full reason in the backend terminal
            raise PaymentServiceError("Payment service is not available. Please try again later.")
        return intent.id, intent.client_secret

    # Asks Stripe what really happened to a payment.
    # Returns (status, amount in pennies). status "succeeded" = the money was taken.
    def get_payment(self, payment_id: str) -> tuple[str, int]:
        try:
            intent = self.stripe.v1.payment_intents.retrieve(payment_id)
        except stripe.StripeError as error:
            print(f"Stripe error: {error}")
            raise PaymentServiceError("Payment service is not available. Please try again later.")
        return intent.status, intent.amount
