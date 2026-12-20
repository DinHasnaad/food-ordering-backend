# email_service.py
# The business rules for the order emails sent by the email consumer (consumers/emails.py).
#
# Rule 1: only TWO events send an email:
#           order_paid      -> "Order confirmed" (what was ordered, the total, expected time)
#           order_delivered -> "Delivered"       (with a link to rate the restaurant)
#         every other event is ignored
# Rule 2: the customer's email address and the order details are read from PostgreSQL,
#         never from the Kafka event, so no email address travels through Kafka
# Rule 3: each email is sent only ONCE per order. Kafka can deliver the same event again
#         (e.g. after a restart), so before sending we check MongoDB "sent_emails"
# Rule 4: times in the email are shown in UK time (the database keeps UTC)
# Rule 5: if sending fails, the error goes up to the runner: it tries 3 times, then puts
#         the event on the dead-letter topic. Nothing is marked as sent, so a replay sends it.

from datetime import datetime, timezone
from html import escape
from zoneinfo import ZoneInfo

from app.models.order import order_number

UK = ZoneInfo("Europe/London")
RED = "#b3341c"            # SnackTrack red, same as the website


# "2026-12-20 13:05 UTC" -> "13:05" in UK time (Rule 4)
def uk_clock(moment: datetime) -> str:
    return moment.astimezone(UK).strftime("%H:%M")


# 13.5 -> "£13.50"
def pounds(amount) -> str:
    return f"£{float(amount):.2f}"


class EmailService:
    # order_repo + user_repo read PostgreSQL, sent_repo reads/writes MongoDB,
    # sender sends the email. site_url = the frontend's address, for the links.
    # A test passes fakes for all of them. "now" can be fixed by a test.
    def __init__(self, order_repo, user_repo, sent_repo, sender, site_url: str,
                 now: datetime | None = None):
        self.order_repo = order_repo
        self.user_repo = user_repo
        self.sent_repo = sent_repo
        self.sender = sender
        self.site_url = site_url.rstrip("/")
        self.now = now

    def utc_now(self) -> datetime:
        return self.now or datetime.now(timezone.utc)

    # Called for EVERY event the email consumer reads. True = an email was sent.
    def handle_event(self, event: dict) -> bool:
        # Rule 1: which email (if any) this event sends
        kind = {"order_paid": "confirmed", "order_delivered": "delivered"}.get(event.get("event"))
        if kind is None:
            return False

        # Rule 2: the order and the customer come from PostgreSQL
        order = self.order_repo.get_by_id(event["order_id"])
        if order is None:
            return False
        customer = self.user_repo.get_by_id(order.user_id)
        if customer is None:
            return False

        # Rule 3: already sent? Then this is a repeat of the same event: do nothing
        key = f"{order_number(order.id)}:{kind}"
        if self.sent_repo.was_sent(key):
            return False

        if kind == "confirmed":
            subject, text, html = self.confirmed_email(order, customer)
        else:
            subject, text, html = self.delivered_email(order, customer)

        # Rule 5: if this fails, the error goes up and nothing is marked as sent
        self.sender.send(customer.email, subject, text, html)
        self.sent_repo.mark_sent(key, customer.email, subject, self.utc_now())
        return True

    # "Order confirmed": what was ordered, the price breakup and the expected time
    def confirmed_email(self, order, customer) -> tuple[str, str, str]:
        number = order_number(order.id)
        restaurant = order.restaurant.name
        # The time we promised (with the buffer); old orders without it use the estimate
        promise = order.promised_at or order.estimated_delivery_at
        expected = uk_clock(promise) if promise else "soon"
        link = f"{self.site_url}/orders/{order.id}"
        # One (dish, price) pair per line, e.g. ("2 x Chicken Shawarma Wrap (Large)", "£13.00")
        dishes = [(f"{item.quantity} x {item.name}"
                   + (f" ({item.size_name})" if item.size_name else ""),
                   pounds(item.line_total)) for item in order.items]

        subject = f"Order {number} confirmed - {restaurant}"
        text = "\n".join([
            f"Hi {customer.full_name},",
            "",
            f"Thanks for your order! {restaurant} has it and is getting started.",
            f"Order: {number}",
            f"Expected at: {expected}",
            "",
            *[f"{dish}  {price}" for dish, price in dishes],
            "",
            f"Items {pounds(order.items_subtotal)} + service {pounds(order.service_fee)}"
            f" + delivery {pounds(order.delivery_fee)}"
            + (f" + surcharge {pounds(order.surcharge)}" if order.surcharge else ""),
            f"Total paid: {pounds(order.total)}",
            "",
            f"Delivering to: {order.delivery_address_line}, {order.delivery_postcode}",
            f"Track it live: {link}",
            "",
            "SnackTrack - quick food, tracked to your door",
        ])
        # The same dishes as table rows for the HTML version (escape = make names safe in HTML)
        rows = "".join(f"<tr><td style='padding:4px 0'>{escape(dish)}</td>"
                       f"<td style='text-align:right'>{price}</td></tr>"
                       for dish, price in dishes)
        html = self.page(
            f"⚡ Order {escape(number)} confirmed",
            f"<p>Hi {escape(customer.full_name)},</p>"
            f"<p>Thanks for your order! <b>{escape(restaurant)}</b> has it and is getting started.</p>"
            f"<p style='font-size:20px'><b>Expected at {expected}</b></p>"
            f"<table style='width:100%;border-collapse:collapse'>{rows}"
            f"<tr><td style='padding-top:8px;border-top:1px solid #eee'><b>Total paid</b></td>"
            f"<td style='padding-top:8px;border-top:1px solid #eee;text-align:right'>"
            f"<b>{pounds(order.total)}</b></td></tr></table>"
            f"<p>Delivering to {escape(order.delivery_address_line)}, "
            f"{escape(order.delivery_postcode)}</p>",
            link, "Track my order live",
        )
        return subject, text, html

    # "Delivered": the time it arrived and a link to rate the restaurant (#38)
    def delivered_email(self, order, customer) -> tuple[str, str, str]:
        number = order_number(order.id)
        restaurant = order.restaurant.name
        arrived = uk_clock(order.estimated_delivery_at) if order.estimated_delivery_at else ""
        link = f"{self.site_url}/orders/{order.id}"

        subject = f"Order {number} delivered - enjoy!"
        text = "\n".join([
            f"Hi {customer.full_name},",
            "",
            f"Your order {number} from {restaurant} was delivered"
            + (f" at {arrived}." if arrived else "."),
            "Enjoy your food!",
            "",
            f"How was it? Rate {restaurant}: {link}",
            "",
            "SnackTrack - quick food, tracked to your door",
        ])
        html = self.page(
            f"🏠 Order {escape(number)} delivered",
            f"<p>Hi {escape(customer.full_name)},</p>"
            f"<p>Your order from <b>{escape(restaurant)}</b> was delivered"
            + (f" at <b>{arrived}</b>." if arrived else ".")
            + " Enjoy your food!</p>"
            f"<p>How was it? Your stars help other customers choose.</p>",
            link, f"Rate {escape(restaurant)}",
        )
        return subject, text, html

    # The same simple layout for every email: red heading, the message, one red button.
    # Styles are written INSIDE the tags ("inline"), because most email apps ignore
    # style sheets.
    def page(self, heading: str, body: str, link: str, button: str) -> str:
        return (
            "<div style='font-family:Arial,sans-serif;max-width:520px;margin:auto;"
            "color:#2b1d16'>"
            f"<h2 style='color:{RED}'>{heading}</h2>"
            f"{body}"
            f"<p><a href='{link}' style='background:{RED};color:white;padding:10px 18px;"
            f"border-radius:8px;text-decoration:none;font-weight:bold'>{button}</a></p>"
            "<p style='color:#8a7b70;font-size:12px'>SnackTrack - quick food, tracked to "
            "your door</p></div>"
        )
