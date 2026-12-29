# orders.py (routes)
# Checkout, orders and payment (#41). Every route needs a login,
# and the user id always comes from the token.

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user
from app.event_publisher import KafkaEventPublisher
from app.payment_client import PaymentServiceError, StripePaymentClient
from app.repositories.cart_repository import CartRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.platform_settings_repository import PlatformSettingsRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.routers.location import postcode_breaker
from app.postcode_client import PostcodeClient
from app.schemas.order import (CancelOut, CheckoutQuote, DeliveryDetails, DeliveryEstimate,
                               OrderNotificationOut, OrderOut,
                               OrderSummary, PlacedOrderOut)
from app.mongo import get_mongo_database
from app.repositories.notification_repository import (NotificationRepository,
                                                      OrderTimelineRepository)
from app.services.notification_service import NotificationService
from app.services.cancel_service import CancelService, CannotCancelError   # NEW (#34)
from app.services.cancel_service import OrderNotFoundError as CancelOrderNotFoundError
from app.services.checkout_service import (CheckoutError, CheckoutService, OrderNotFoundError,
                                           PaymentFailedError)
from app.schemas.order import OrderMapOut                                    # NEW (#128)
from app.services.route_service import OrderNotFoundError as MapOrderNotFoundError
from app.services.route_service import RouteService                         # NEW (#128)

router = APIRouter(prefix="/api", tags=["Checkout and orders"])

# ONE Kafka publisher for the whole app (#77), made once here and shared by every request,
# so we keep one connection to Kafka instead of opening a new one for each payment
event_publisher = KafkaEventPublisher(settings.kafka_bootstrap_servers)

# NEW (#35): ONE MongoDB connection for the whole app, shared the same way
# (MongoClient keeps a pool of connections; it doesn't connect until first used)
mongo_db = get_mongo_database()


def get_notification_service() -> NotificationService:
    return NotificationService(NotificationRepository(mongo_db), OrderTimelineRepository(mongo_db))


# Builds a CheckoutService with all the real repositories, sharing ONE database session
# (that is what lets the order, its lines and its payment go into the same transaction),
# plus the real Stripe client using the secret key from .env, and the postcode client
# (sharing the app's ONE postcode circuit breaker) for the delivery countdown (#54),
# and the Kafka publisher for the "order paid" event (#77)
def get_checkout_service(db: Session = Depends(get_db)) -> CheckoutService:
    return CheckoutService(CartRepository(db), RestaurantRepository(db), OrderRepository(db),
                           PlatformSettingsRepository(db), UserRepository(db),
                           StripePaymentClient(settings.stripe_secret_key),
                           postcode_client=PostcodeClient(postcode_breaker),
                           event_publisher=event_publisher)


# GET /api/checkout -> the cart, the price breakup and my saved address and phone
@router.get("/checkout", response_model=CheckoutQuote)
def view_checkout(user: dict = Depends(get_current_user),
                  service: CheckoutService = Depends(get_checkout_service)):
    try:
        return service.get_quote(user["id"])
    except CheckoutError as error:
        raise HTTPException(status_code=400, detail=str(error))


# NEW (frontend #7): GET /api/checkout/estimate?postcode=NW1 8AH -> "Arrives in about 24 min"
# before paying, and whether the restaurant delivers to that postcode
@router.get("/checkout/estimate", response_model=DeliveryEstimate)
def checkout_estimate(postcode: str,
                      user: dict = Depends(get_current_user),
                      service: CheckoutService = Depends(get_checkout_service)):
    try:
        return service.estimate(user["id"], postcode)
    except CheckoutError as error:
        raise HTTPException(status_code=400, detail=str(error))


# POST /api/orders -> place the order (201 = created) and get the Stripe client secret.
# A bad phone or postcode gets a 422.
@router.post("/orders", response_model=PlacedOrderOut, status_code=201)
def place_order(details: DeliveryDetails,
                user: dict = Depends(get_current_user),
                service: CheckoutService = Depends(get_checkout_service)):
    try:
        return service.place_order(user["id"], details)
    except CheckoutError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except PaymentServiceError as error:
        # 503 Service Unavailable: Stripe had a problem; nothing was saved
        raise HTTPException(status_code=503, detail=str(error))


# POST /api/orders/{order_id}/confirm-payment -> the backend asks Stripe if it was paid.
# 200 = paid (order "paid", cart emptied), 402 = not paid (try again), 404 = not your order,
# 503 = Stripe could not be asked.
@router.post("/orders/{order_id}/confirm-payment", response_model=OrderOut)
def confirm_payment(order_id: int,
                    user: dict = Depends(get_current_user),
                    service: CheckoutService = Depends(get_checkout_service)):
    try:
        return service.confirm_payment(user["id"], order_id)
    except OrderNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except PaymentFailedError as error:
        raise HTTPException(status_code=402, detail=str(error))
    except PaymentServiceError as error:
        raise HTTPException(status_code=503, detail=str(error))


# GET /api/orders -> my orders, newest first (#33)
@router.get("/orders", response_model=list[OrderSummary])
def my_orders(user: dict = Depends(get_current_user),
              service: CheckoutService = Depends(get_checkout_service)):
    return service.list_orders(user["id"])


# GET /api/orders/{order_id} -> one of my orders with its dishes and countdown (#33, #54).
# 404 if it is not mine.
@router.get("/orders/{order_id}", response_model=OrderOut)
def my_order(order_id: int,
             user: dict = Depends(get_current_user),
             service: CheckoutService = Depends(get_checkout_service)):
    try:
        return service.get_order(user["id"], order_id)
    except OrderNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))


# NEW (#35): GET /api/orders/12/notifications -> that order's notifications from MongoDB,
# newest first. 404 if the order isn't mine (same check as GET /api/orders/12).
@router.get("/orders/{order_id}/notifications", response_model=list[OrderNotificationOut])
def order_notifications(order_id: int, user: dict = Depends(get_current_user),
                        service: CheckoutService = Depends(get_checkout_service),
                        notifications: NotificationService = Depends(get_notification_service)):
    try:
        order = service.get_order(user["id"], order_id)
    except OrderNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    return notifications.latest_for_order(user["id"], order.order_number)


# NEW (#34): builds a CancelService with the real order repository, the real Stripe client
# and the shared Kafka publisher
def get_cancel_service(db: Session = Depends(get_db)) -> CancelService:
    return CancelService(OrderRepository(db), StripePaymentClient(settings.stripe_secret_key),
                         event_publisher=event_publisher)


# NEW (#34): POST /api/orders/{order_id}/cancel -> cancel my order and refund it in full.
# 200 = cancelled and refunded, 400 = too late (or already cancelled), 404 = not my order,
# 503 = Stripe could not be reached (nothing was changed, try again).
@router.post("/orders/{order_id}/cancel", response_model=CancelOut)
def cancel_order(order_id: int,
                 user: dict = Depends(get_current_user),
                 service: CancelService = Depends(get_cancel_service)):
    try:
        return service.cancel_order(user["id"], order_id)
    except CancelOrderNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except CannotCancelError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except PaymentServiceError as error:
        raise HTTPException(status_code=503, detail=str(error))


# NEW (#128): the RouteService for the map endpoint. Only map_for() is used here
# (it reads the saved route), so it needs no postcode or route client.
def get_route_service(db: Session = Depends(get_db)) -> RouteService:
    return RouteService(OrderRepository(db), postcode_client=None, route_client=None)


# NEW (#128): GET /api/orders/12/map -> restaurant, customer and the rider's route
@router.get("/orders/{order_id}/map", response_model=OrderMapOut)
def order_map(order_id: int, user: dict = Depends(get_current_user),
              service: RouteService = Depends(get_route_service)):
    try:
        return service.map_for(user["id"], order_id)
    except MapOrderNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
