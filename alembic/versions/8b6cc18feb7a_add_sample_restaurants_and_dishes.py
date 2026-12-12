"""add sample restaurants and dishes

Revision ID: 8b6cc18feb7a
Revises: f964a5fff550
Create Date: 2026-12-12 11:55:44.674681

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = '8b6cc18feb7a'
down_revision: Union[str, Sequence[str], None] = 'f964a5fff550'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# A light copy of the two tables, just the columns we fill in.
# (Migrations don't import our models, because models change over time.)
restaurants = sa.table(
    "restaurants",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("cuisine", sa.String),
    sa.column("description", sa.String),
    sa.column("address_line", sa.String),
    sa.column("postcode", sa.String),
    sa.column("latitude", sa.Float),
    sa.column("longitude", sa.Float),
    sa.column("delivery_radius_miles", sa.Float),
    sa.column("delivery_fee", sa.Numeric),
    sa.column("opening_hours", JSONB),
)

menu_items = sa.table(
    "menu_items",
    sa.column("restaurant_id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("description", sa.String),
    sa.column("section", sa.String),
    sa.column("price", sa.Numeric),
    sa.column("diet_type", sa.String),
    sa.column("halal_status", sa.String),
    sa.column("prep_minutes", sa.Integer),
    sa.column("is_available", sa.Boolean),
)

# Same hours every day, except Sunday
DAY_HOURS = {"mon": "11:00-23:00", "tue": "11:00-23:00", "wed": "11:00-23:00",
             "thu": "11:00-23:00", "fri": "11:00-01:00", "sat": "11:00-01:00", "sun": "12:00-22:00"}
# Open late every day (the "closes after midnight" case for #28)
LATE_HOURS = {day: "17:00-02:00" for day in DAY_HOURS}


def upgrade() -> None:
    """Add the 6 sample restaurants (all around Camden, NW1) and their dishes."""
    op.bulk_insert(restaurants, [
        {"id": 1, "name": "Wrap Rapid", "cuisine": "Wraps", "description": "Grilled wraps, ready in minutes",
         "address_line": "12 Camden High Street", "postcode": "NW1 0JH", "latitude": 51.5372, "longitude": -0.1407,
         "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
        {"id": 2, "name": "Crunch Corner", "cuisine": "Crisps and snacks", "description": "Crisps, snacks and sweets",
         "address_line": "48 Chalk Farm Road", "postcode": "NW1 8AJ", "latitude": 51.5420, "longitude": -0.1480,
         "delivery_radius_miles": 3, "delivery_fee": 0.99, "opening_hours": LATE_HOURS},
        {"id": 3, "name": "Toastie Lab", "cuisine": "Toasties", "description": "Hot toasties, halal and non-halal",
         "address_line": "5 Parkway", "postcode": "NW1 7PG", "latitude": 51.5378, "longitude": -0.1449,
         "delivery_radius_miles": 2.5, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
        {"id": 4, "name": "Noodle Dash", "cuisine": "Noodles", "description": "Noodle pots in 5 minutes",
         "address_line": "90 Kentish Town Road", "postcode": "NW1 9PX", "latitude": 51.5410, "longitude": -0.1420,
         "delivery_radius_miles": 3, "delivery_fee": 1.99, "opening_hours": DAY_HOURS},
        {"id": 5, "name": "Bottle & Bite", "cuisine": "Drinks", "description": "Cold drinks and quick bites",
         "address_line": "21 Camden Road", "postcode": "NW1 9LJ", "latitude": 51.5395, "longitude": -0.1385,
         "delivery_radius_miles": 3.5, "delivery_fee": 0.99, "opening_hours": LATE_HOURS},
        {"id": 6, "name": "Smoothie Spot", "cuisine": "Smoothies", "description": "Fresh smoothies and lassis",
         "address_line": "3 Inverness Street", "postcode": "NW1 7HJ", "latitude": 51.5390, "longitude": -0.1445,
         "delivery_radius_miles": 2, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    ])
    # Tell PostgreSQL the next new restaurant id is 7 (we typed ids 1 to 6 ourselves)
    op.execute("SELECT setval('restaurants_id_seq', (SELECT MAX(id) FROM restaurants))")

    op.bulk_insert(menu_items, [
        # Wrap Rapid (1)
        {"restaurant_id": 1, "name": "Chicken Shawarma Wrap", "description": "Grilled chicken, garlic sauce, pickles", "section": "Mains", "price": 5.49, "diet_type": "non_veg", "halal_status": "halal", "prep_minutes": 7, "is_available": True},
        {"restaurant_id": 1, "name": "Peri Peri Chicken Wrap", "description": "Spicy peri peri chicken, lettuce, mayo", "section": "Mains", "price": 5.99, "diet_type": "non_veg", "halal_status": "halal", "prep_minutes": 8, "is_available": True},
        {"restaurant_id": 1, "name": "Falafel & Hummus Wrap", "description": "Falafel, hummus, salad", "section": "Mains", "price": 4.99, "diet_type": "vegan", "halal_status": "not_applicable", "prep_minutes": 6, "is_available": True},
        {"restaurant_id": 1, "name": "Halloumi & Pepper Wrap", "description": "Grilled halloumi, roasted peppers", "section": "Mains", "price": 5.29, "diet_type": "vegetarian", "halal_status": "not_applicable", "prep_minutes": 7, "is_available": False},
        {"restaurant_id": 1, "name": "Loaded Nachos", "description": "Nachos with cheese and salsa", "section": "Starters", "price": 3.49, "diet_type": "vegetarian", "halal_status": "not_applicable", "prep_minutes": 5, "is_available": True},
        {"restaurant_id": 1, "name": "Cola 330ml can", "description": None, "section": "Drinks", "price": 1.20, "diet_type": "vegan", "halal_status": "not_applicable", "prep_minutes": 1, "is_available": True},
        # Crunch Corner (2)
        {"restaurant_id": 2, "name": "Sea Salt Crisps 40g", "description": None, "section": "Starters", "price": 1.10, "diet_type": "vegan", "halal_status": "not_applicable", "prep_minutes": 1, "is_available": True},
        {"restaurant_id": 2, "name": "Chocolate Bar", "description": None, "section": "Desserts", "price": 1.00, "diet_type": "vegetarian", "halal_status": "not_applicable", "prep_minutes": 1, "is_available": True},
        {"restaurant_id": 2, "name": "Still Water 500ml", "description": None, "section": "Drinks", "price": 0.99, "diet_type": "vegan", "halal_status": "not_applicable", "prep_minutes": 1, "is_available": True},
        # Toastie Lab (3)
        {"restaurant_id": 3, "name": "Ham & Cheese Toastie", "description": "Ham and cheddar on sourdough", "section": "Mains", "price": 4.20, "diet_type": "non_veg", "halal_status": "non_halal", "prep_minutes": 6, "is_available": True},
        {"restaurant_id": 3, "name": "Halal Chicken & Cheese Toastie", "description": "Halal chicken and mozzarella", "section": "Mains", "price": 4.99, "diet_type": "non_veg", "halal_status": "halal", "prep_minutes": 7, "is_available": True},
        {"restaurant_id": 3, "name": "Cheese & Tomato Toastie", "description": "Cheddar and tomato", "section": "Mains", "price": 3.80, "diet_type": "vegetarian", "halal_status": "not_applicable", "prep_minutes": 5, "is_available": True},
        # Noodle Dash (4)
        {"restaurant_id": 4, "name": "Chicken Noodle Pot", "description": "Egg noodles, chicken, soy", "section": "Mains", "price": 6.49, "diet_type": "non_veg", "halal_status": "halal", "prep_minutes": 6, "is_available": True},
        {"restaurant_id": 4, "name": "Veg Noodle Pot", "description": "Rice noodles, crunchy veg", "section": "Mains", "price": 5.49, "diet_type": "vegan", "halal_status": "not_applicable", "prep_minutes": 5, "is_available": True},
        {"restaurant_id": 4, "name": "Prawn Crackers", "description": None, "section": "Starters", "price": 1.50, "diet_type": "non_veg", "halal_status": "non_halal", "prep_minutes": 1, "is_available": True},
        # Bottle & Bite (5)
        {"restaurant_id": 5, "name": "Cola 330ml can", "description": None, "section": "Drinks", "price": 1.20, "diet_type": "vegan", "halal_status": "not_applicable", "prep_minutes": 1, "is_available": True},
        {"restaurant_id": 5, "name": "Iced Coffee Bottle", "description": None, "section": "Drinks", "price": 2.20, "diet_type": "vegetarian", "halal_status": "not_applicable", "prep_minutes": 1, "is_available": True},
        {"restaurant_id": 5, "name": "Cookie", "description": "Chocolate chip", "section": "Desserts", "price": 1.50, "diet_type": "vegetarian", "halal_status": "not_applicable", "prep_minutes": 1, "is_available": True},
        # Smoothie Spot (6)
        {"restaurant_id": 6, "name": "Berry Blast Smoothie", "description": "Strawberry, blueberry, banana", "section": "Drinks", "price": 3.99, "diet_type": "vegan", "halal_status": "not_applicable", "prep_minutes": 4, "is_available": True},
        {"restaurant_id": 6, "name": "Mango Lassi Bottle", "description": "Mango and yoghurt", "section": "Drinks", "price": 3.00, "diet_type": "vegetarian", "halal_status": "not_applicable", "prep_minutes": 1, "is_available": True},
        {"restaurant_id": 6, "name": "Fruit Pot", "description": "Fresh melon, grapes, pineapple", "section": "Desserts", "price": 2.49, "diet_type": "vegan", "halal_status": "not_applicable", "prep_minutes": 2, "is_available": True},
    ])


def downgrade() -> None:
    """Remove the sample data again (dishes first, because they point at restaurants)."""
    op.execute("DELETE FROM menu_items WHERE restaurant_id BETWEEN 1 AND 6")
    op.execute("DELETE FROM restaurants WHERE id BETWEEN 1 AND 6")
