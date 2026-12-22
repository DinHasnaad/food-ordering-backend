"""add allergens and sizes to Ilford dishes

Revision ID: 5ccab3ca1bd1
Revises: 279cd1801485
Create Date: 2026-12-22 17:14:16.348726

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5ccab3ca1bd1'
down_revision: Union[str, Sequence[str], None] = '279cd1801485'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# DATA migration (no table changes): the Ilford restaurants had dishes with NO allergens
# and NO sizes, so the "Free from" filter and the size buttons did nothing there.
# Each dish is found by its restaurant id AND its name (ids of dishes can differ
# between databases, names don't).

# Allergens per dish: (restaurant id, dish name, [allergens]).
# The names must be 3 of the 14 in the allergens table, e.g. "cereals containing gluten".
GLUTEN = "cereals containing gluten"
ALLERGENS = [
    # 7 Ayla's Grill
    (7, "Chicken Tikka Wrap", [GLUTEN, "milk"]),
    (7, "Lamb Seekh Kebab", ["milk", "mustard"]),
    # (Masala Chips: none, so it shows "No listed allergens")
    # 8 Alyan's Chaat House
    (8, "Pani Puri", [GLUTEN]),
    (8, "Samosa Chaat", [GLUTEN, "milk"]),
    (8, "Mango Lassi", ["milk"]),
    # 9 Safa Pizza Slice
    (9, "Margherita Slice", [GLUTEN, "milk"]),
    (9, "Chicken Tikka Pizza Slice", [GLUTEN, "milk"]),
    (9, "Garlic Bread", [GLUTEN, "milk"]),
    # 10 Zuhaira's Bagel Bar
    (10, "Salt Beef Bagel", [GLUTEN, "mustard", "sesame"]),
    (10, "Cream Cheese Bagel", [GLUTEN, "milk", "sesame"]),
    (10, "Latte", ["milk"]),
    # 11 Anaya's Dessert Lab
    (11, "Chocolate Waffle", [GLUTEN, "milk", "eggs", "soya"]),
    (11, "Kulfi", ["milk", "tree nuts"]),
    (11, "Strawberry Milkshake", ["milk"]),
]

# Sizes per dish: (restaurant id, dish name, [(size name, price), ...]).
# Rule kept from #53: the FIRST size's price is the dish's normal price (menu_items.price).
SIZES = [
    (7, "Chicken Tikka Wrap", [("Regular", 5.99), ("Large", 7.49)]),
    (7, "Lamb Seekh Kebab", [("Regular", 6.49), ("Large", 7.99)]),
    (7, "Masala Chips", [("Regular", 2.99), ("Large", 3.79)]),
    (8, "Mango Lassi", [("Regular", 2.49), ("Large", 3.29)]),
    (9, "Margherita Slice", [("1 slice", 3.50), ("2 slices", 6.49)]),
    (9, "Chicken Tikka Pizza Slice", [("1 slice", 3.99), ("2 slices", 7.49)]),
    (10, "Latte", [("Regular", 2.60), ("Large", 3.10)]),
    (11, "Strawberry Milkshake", [("Regular", 3.99), ("Large", 4.79)]),
    (12, "Chicken Doner Wrap", [("Regular", 6.49), ("Large", 7.99)]),
    (13, "Salmon Maki Box", [("6 pieces", 6.99), ("12 pieces", 12.49)]),
    (16, "Mozzarella Corn Dog", [("1 corn dog", 4.49), ("2 corn dogs", 7.99)]),
]


def upgrade() -> None:
    """Give the Ilford dishes their allergens and sizes."""
    # 1. Allergens: INSERT ... SELECT finds the dish's id and the allergen's id by name
    for restaurant_id, dish, names in ALLERGENS:
        for allergen in names:
            op.execute(sa.text(
                "INSERT INTO menu_item_allergens (menu_item_id, allergen_id) "
                "SELECT m.id, a.id FROM menu_items m, allergens a "
                "WHERE m.restaurant_id = :rid AND m.name = :dish AND a.name = :allergen"
            ).bindparams(rid=restaurant_id, dish=dish, allergen=allergen))

    # 2. Sizes: one row per size in menu_item_sizes
    for restaurant_id, dish, sizes in SIZES:
        for size_name, price in sizes:
            op.execute(sa.text(
                "INSERT INTO menu_item_sizes (menu_item_id, name, price) "
                "SELECT id, :size_name, :price FROM menu_items "
                "WHERE restaurant_id = :rid AND name = :dish"
            ).bindparams(rid=restaurant_id, dish=dish, size_name=size_name, price=price))


def downgrade() -> None:
    """Take the same allergens and sizes away again (the dishes themselves stay).
    This fails on purpose if a size is in someone's cart or order, so history isn't lost."""
    for restaurant_id, dish, _names in ALLERGENS:
        op.execute(sa.text(
            "DELETE FROM menu_item_allergens WHERE menu_item_id IN "
            "(SELECT id FROM menu_items WHERE restaurant_id = :rid AND name = :dish)"
        ).bindparams(rid=restaurant_id, dish=dish))
    for restaurant_id, dish, _sizes in SIZES:
        op.execute(sa.text(
            "DELETE FROM menu_item_sizes WHERE menu_item_id IN "
            "(SELECT id FROM menu_items WHERE restaurant_id = :rid AND name = :dish)"
        ).bindparams(rid=restaurant_id, dish=dish))
