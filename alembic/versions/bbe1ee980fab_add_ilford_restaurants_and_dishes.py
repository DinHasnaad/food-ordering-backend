"""add Ilford restaurants and dishes

Revision ID: bbe1ee980fab
Revises: df178c09b640
Create Date: 2026-12-16 12:54:08.627551

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = 'bbe1ee980fab'
down_revision: Union[str, Sequence[str], None] = 'df178c09b640'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# A light copy of the two tables, just the columns we fill in
# (same idea as the Camden sample data migration 8b6cc18feb7a).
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

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_HOURS = {day: "11:00-23:00" for day in DAYS}
# Open in the MORNING too, so the app can be demoed at any time of day (#72)
BREAKFAST_HOURS = {day: "07:00-22:00" for day in DAYS}

# Dishes for each restaurant: (name, description, section, price, diet_type, halal_status, prep_minutes)
DISHES = {
    7: [("Chicken Tikka Wrap", "Charcoal-grilled chicken tikka, mint sauce", "Mains", 5.99, "non_veg", "halal", 8),
        ("Lamb Seekh Kebab", "Two seekh kebabs with salad", "Mains", 6.49, "non_veg", "halal", 9),
        ("Masala Chips", "Chips tossed in spicy masala", "Starters", 2.99, "vegan", "not_applicable", 4)],
    8: [("Pani Puri", "Crispy puris with tangy water", "Starters", 3.49, "vegan", "not_applicable", 4),
        ("Samosa Chaat", "Samosa with chickpeas, yoghurt, chutney", "Mains", 4.49, "vegetarian", "not_applicable", 6),
        ("Mango Lassi", "Mango and yoghurt", "Drinks", 2.49, "vegetarian", "not_applicable", 2)],
    9: [("Margherita Slice", "Tomato and mozzarella", "Mains", 3.50, "vegetarian", "not_applicable", 12),
        ("Chicken Tikka Pizza Slice", "Halal chicken tikka and peppers", "Mains", 3.99, "non_veg", "halal", 12),
        ("Garlic Bread", "With herb butter", "Starters", 2.49, "vegetarian", "not_applicable", 8)],
    10: [("Salt Beef Bagel", "Salt beef and mustard", "Mains", 5.49, "non_veg", "halal", 5),
         ("Cream Cheese Bagel", "Plain bagel with cream cheese", "Mains", 2.99, "vegetarian", "not_applicable", 3),
         ("Latte", "Regular latte", "Drinks", 2.60, "vegetarian", "not_applicable", 3)],
    11: [("Chocolate Waffle", "Belgian waffle with chocolate sauce", "Desserts", 4.99, "vegetarian", "not_applicable", 7),
         ("Kulfi", "Pistachio kulfi on a stick", "Desserts", 2.49, "vegetarian", "not_applicable", 1),
         ("Strawberry Milkshake", "Fresh strawberries and ice cream", "Drinks", 3.99, "vegetarian", "not_applicable", 4)],
}


def upgrade() -> None:
    """Add 5 restaurants around Ilford (IG1 to IG6), at different distances,
    so the 'quick first, slower with a label' list (#72) has both groups."""
    op.bulk_insert(restaurants, [
        {"id": 7, "name": "Alya's Grill", "cuisine": "Grill", "description": "Grilled wraps and kebabs",
         "address_line": "120 High Road, Ilford", "postcode": "IG1 1DD", "latitude": 51.5590, "longitude": 0.0745,
         "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
        {"id": 8, "name": "Alyan's Chaat House", "cuisine": "Street food", "description": "Indian street food",
         "address_line": "650 High Road, Seven Kings", "postcode": "IG3 8RJ", "latitude": 51.5637, "longitude": 0.0975,
         "delivery_radius_miles": 3, "delivery_fee": 1.29, "opening_hours": DAY_HOURS},
        {"id": 9, "name": "Safa Pizza Slice", "cuisine": "Pizza", "description": "Pizza by the slice",
         "address_line": "15 Cranbrook Road, Gants Hill", "postcode": "IG2 6UE", "latitude": 51.5765, "longitude": 0.0660,
         "delivery_radius_miles": 3, "delivery_fee": 1.99, "opening_hours": DAY_HOURS},
        {"id": 10, "name": "Zuhaira's Bagel Bar", "cuisine": "Bagels", "description": "Bagels and coffee from 7am",
         "address_line": "40 High Street, Barkingside", "postcode": "IG6 1HA", "latitude": 51.5856, "longitude": 0.0886,
         "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": BREAKFAST_HOURS},
        {"id": 11, "name": "Anaya's Dessert Lab", "cuisine": "Desserts", "description": "Waffles, kulfi and shakes",
         "address_line": "8 Goodmayes Road, Goodmayes", "postcode": "IG3 9ST", "latitude": 51.5655, "longitude": 0.1110,
         "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    ])
    # Tell PostgreSQL the next new restaurant id is 12 (we typed ids 7 to 11 ourselves)
    op.execute("SELECT setval('restaurants_id_seq', (SELECT MAX(id) FROM restaurants))")

    # Turn the DISHES list above into rows for the menu_items table
    rows = []
    for restaurant_id, dishes in DISHES.items():
        for name, description, section, price, diet, halal, prep in dishes:
            rows.append({"restaurant_id": restaurant_id, "name": name, "description": description,
                         "section": section, "price": price, "diet_type": diet, "halal_status": halal,
                         "prep_minutes": prep, "is_available": True})
    op.bulk_insert(menu_items, rows)


def downgrade() -> None:
    """Remove the Ilford data again (dishes first, because they point at restaurants)."""
    op.execute("DELETE FROM menu_items WHERE restaurant_id BETWEEN 7 AND 11")
    op.execute("DELETE FROM restaurants WHERE id BETWEEN 7 AND 11")
