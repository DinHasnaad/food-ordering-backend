"""add 20 more restaurants and dishes

Revision ID: 279cd1801485
Revises: df2d05f49bc0
Create Date: 2026-12-20 14:45:06.270282

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision: str = '279cd1801485'
down_revision: Union[str, Sequence[str], None] = 'df2d05f49bc0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# A light copy of the two tables, just the columns we fill in
# (same idea as the Camden 8b6cc18feb7a and Ilford bbe1ee980fab data migrations).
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

# The new restaurants get ids 12 to 31 (1-6 = Camden, 7-11 = Ilford already)
FIRST_ID = 12
LAST_ID = 31

# Opening hours. A day that is missing from the dictionary = closed all day.
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_HOURS = {day: "11:00-23:00" for day in DAYS}
BREAKFAST_HOURS = {day: "07:00-22:00" for day in DAYS}
# Bakery: breakfast and lunch only, so it shows "Closed" in an evening demo
BAKERY_HOURS = {day: "07:00-15:00" for day in DAYS}
# Late night: closes after midnight (end time smaller than start time, see app/opening_hours.py)
LATE_HOURS = {day: "17:00-02:00" for day in DAYS}
# Closed on Mondays (no "mon" key)
NO_MONDAY_HOURS = {day: "11:00-22:00" for day in DAYS if day != "mon"}


# One dish. A small helper so each dish fits on one line below.
# allergens = names from the 14 UK allergens (app/models/allergen.py), () = none listed
# sizes = (size name, price) pairs, the FIRST size costs the same as price; None = one size only
# available=False = shown greyed out as "Sold out"
def dish(name, description, section, price, diet, halal, prep,
         allergens=(), sizes=None, available=True):
    return {"name": name, "description": description, "section": section, "price": price,
            "diet_type": diet, "halal_status": halal, "prep_minutes": prep,
            "allergens": allergens, "sizes": sizes, "is_available": available}


# Short names for the labels, to keep the lines below readable
VEG, VEGAN, MEAT = "vegetarian", "vegan", "non_veg"
HALAL, NOT_HALAL, NA = "halal", "non_halal", "not_applicable"
GLUTEN, MILK, EGGS, SESAME, SOYA = "cereals containing gluten", "milk", "eggs", "sesame", "soya"
PEANUTS, NUTS, FISH, MUSTARD, CELERY = "peanuts", "tree nuts", "fish", "mustard", "celery"
CRUSTACEANS, SULPHITES = "crustaceans", "sulphites"

# The 20 new restaurants: 8 in Ilford, 6 in Camden, 6 in a new area (Stratford).
# Different cuisines from around the world, each with its own speed and opening hours.
NEW_RESTAURANTS = [
    # ---------- Ilford (IG1 to IG6) ----------
    {"id": 12, "name": "Bosphorus Bites", "cuisine": "Turkish", "description": "Lahmacun, doner wraps and baklava",
     "address_line": "210 High Road, Ilford", "postcode": "IG1 1QB", "latitude": 51.5598, "longitude": 0.0770,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    {"id": 13, "name": "Sakura Sushi Bar", "cuisine": "Japanese", "description": "Fresh sushi boxes and katsu",
     "address_line": "18 Ilford Lane, Ilford", "postcode": "IG1 2JZ", "latitude": 51.5555, "longitude": 0.0712,
     "delivery_radius_miles": 3, "delivery_fee": 1.99, "opening_hours": DAY_HOURS},
    {"id": 14, "name": "Island Patty Shack", "cuisine": "Caribbean", "description": "Jamaican patties and jerk chicken",
     "address_line": "77 Green Lane, Ilford", "postcode": "IG1 1XE", "latitude": 51.5610, "longitude": 0.0860,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    {"id": 15, "name": "Little Taqueria", "cuisine": "Mexican", "description": "Tacos, burritos and churros",
     "address_line": "5 Cranbrook Road, Ilford", "postcode": "IG1 4DU", "latitude": 51.5622, "longitude": 0.0695,
     "delivery_radius_miles": 3, "delivery_fee": 1.29, "opening_hours": DAY_HOURS},
    {"id": 16, "name": "Seoul Corn Dogs", "cuisine": "Korean", "description": "Korean corn dogs and kimchi fries",
     "address_line": "33 Gants Hill Crescent, Gants Hill", "postcode": "IG2 6TT", "latitude": 51.5755, "longitude": 0.0665,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": LATE_HOURS},
    {"id": 17, "name": "Golden Lantern Dim Sum", "cuisine": "Chinese", "description": "Bao, dumplings and spring rolls",
     "address_line": "402 High Road, Seven Kings", "postcode": "IG3 8QS", "latitude": 51.5640, "longitude": 0.0950,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    # Further away (Wanstead), bakery hours: shows "Takes longer" and is closed after 15:00
    {"id": 18, "name": "Lisbon Tart Co.", "cuisine": "Portuguese", "description": "Custard tarts and bifana rolls",
     "address_line": "12 High Street, Wanstead", "postcode": "E11 2AJ", "latitude": 51.5755, "longitude": 0.0285,
     "delivery_radius_miles": 3.5, "delivery_fee": 1.99, "opening_hours": BAKERY_HOURS},
    # Furthest away (Chadwell Heath), closed on Mondays: also shows "Takes longer"
    {"id": 19, "name": "Babcia's Pierogi", "cuisine": "Polish", "description": "Handmade pierogi and doughnuts",
     "address_line": "90 High Road, Chadwell Heath", "postcode": "RM6 6NU", "latitude": 51.5690, "longitude": 0.1290,
     "delivery_radius_miles": 3.5, "delivery_fee": 2.49, "opening_hours": NO_MONDAY_HOURS},

    # ---------- Camden (NW1) ----------
    {"id": 20, "name": "Athens Pitta Bar", "cuisine": "Greek", "description": "Souvlaki pittas and halloumi fries",
     "address_line": "60 Camden High Street", "postcode": "NW1 0LT", "latitude": 51.5365, "longitude": -0.1400,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    {"id": 21, "name": "Saigon Roll", "cuisine": "Vietnamese", "description": "Banh mi and summer rolls",
     "address_line": "14 Pratt Street", "postcode": "NW1 0AB", "latitude": 51.5375, "longitude": -0.1385,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    {"id": 22, "name": "Beirut Mezze Box", "cuisine": "Lebanese", "description": "Falafel, manakish and mezze pots",
     "address_line": "101 Chalk Farm Road", "postcode": "NW1 8AR", "latitude": 51.5428, "longitude": -0.1495,
     "delivery_radius_miles": 3, "delivery_fee": 1.29, "opening_hours": DAY_HOURS},
    {"id": 23, "name": "Big Apple Dogs", "cuisine": "American", "description": "Hot dogs, sliders and shakes till late",
     "address_line": "8 Camden Lock Place", "postcode": "NW1 8AF", "latitude": 51.5413, "longitude": -0.1462,
     "delivery_radius_miles": 3, "delivery_fee": 1.99, "opening_hours": LATE_HOURS},
    {"id": 24, "name": "La Petite Crêpe", "cuisine": "French", "description": "Sweet crêpes, galettes and croissants",
     "address_line": "27 Parkway", "postcode": "NW1 7PN", "latitude": 51.5382, "longitude": -0.1438,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": BREAKFAST_HOURS},
    {"id": 25, "name": "Bangkok Street Kitchen", "cuisine": "Thai", "description": "Pad thai pots and satay",
     "address_line": "155 Kentish Town Road", "postcode": "NW1 8PB", "latitude": 51.5435, "longitude": -0.1410,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},

    # ---------- Stratford (E15 / E20), a third area ----------
    {"id": 26, "name": "Lagos Jollof Pot", "cuisine": "Nigerian", "description": "Jollof rice, suya and puff puff",
     "address_line": "45 Broadway, Stratford", "postcode": "E15 4BQ", "latitude": 51.5418, "longitude": -0.0020,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    {"id": 27, "name": "Copacabana Açaí", "cuisine": "Brazilian", "description": "Açaí bowls and cheese bread",
     "address_line": "Unit 4, Westfield Avenue, Stratford", "postcode": "E20 1GL", "latitude": 51.5440, "longitude": -0.0075,
     "delivery_radius_miles": 3, "delivery_fee": 1.99, "opening_hours": BREAKFAST_HOURS},
    {"id": 28, "name": "Tapas Rápidas", "cuisine": "Spanish", "description": "Quick tapas to share",
     "address_line": "20 Romford Road, Stratford", "postcode": "E15 4BZ", "latitude": 51.5435, "longitude": 0.0040,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": NO_MONDAY_HOURS},
    {"id": 29, "name": "Marrakech Mint", "cuisine": "Moroccan", "description": "Merguez wraps, msemen and mint tea",
     "address_line": "9 West Ham Lane, Stratford", "postcode": "E15 4PH", "latitude": 51.5395, "longitude": 0.0010,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
    {"id": 30, "name": "Bubble Lab", "cuisine": "Bubble tea", "description": "Bubble tea, popcorn chicken and mochi",
     "address_line": "2 Great Eastern Road, Stratford", "postcode": "E15 1BB", "latitude": 51.5425, "longitude": -0.0045,
     "delivery_radius_miles": 3, "delivery_fee": 1.29, "opening_hours": DAY_HOURS},
    {"id": 31, "name": "Stratford Chippy", "cuisine": "British", "description": "Fish bites, chips and mushy peas",
     "address_line": "130 High Street, Stratford", "postcode": "E15 2NE", "latitude": 51.5360, "longitude": -0.0070,
     "delivery_radius_miles": 3, "delivery_fee": 1.49, "opening_hours": DAY_HOURS},
]

# Dishes for each restaurant id. SnackTrack rule: every prep time is 10 minutes or less.
DISHES = {
    12: [dish("Chicken Doner Wrap", "Halal chicken doner, salad, garlic sauce", "Mains", 6.49, MEAT, HALAL, 7, (GLUTEN, MILK, EGGS)),
         dish("Lahmacun", "Thin flatbread with spiced lamb mince", "Mains", 4.99, MEAT, HALAL, 8, (GLUTEN,)),
         dish("Red Lentil Soup", "Mercimek soup with lemon", "Starters", 3.49, VEGAN, NA, 3, (CELERY,)),
         dish("Pistachio Baklava", "Three pieces with syrup", "Desserts", 3.99, VEG, NA, 1, (GLUTEN, NUTS, MILK)),
         dish("Ayran", "Salted yoghurt drink", "Drinks", 1.50, VEG, NA, 1, (MILK,))],
    13: [dish("Salmon Maki Box", "8 salmon maki with soy and ginger", "Mains", 6.99, MEAT, NA, 5, (FISH, SOYA, SESAME, GLUTEN)),
         dish("Avocado Cucumber Maki", "8 veggie maki", "Mains", 5.49, VEGAN, NA, 5, (SOYA, SESAME)),
         dish("Chicken Katsu Bao", "Crispy chicken, katsu sauce", "Mains", 5.99, MEAT, HALAL, 9, (GLUTEN, EGGS, SOYA)),
         dish("Salted Edamame", "Steamed soy beans", "Starters", 2.99, VEGAN, NA, 4, (SOYA,)),
         dish("Matcha Mochi", "Two green tea mochi", "Desserts", 3.49, VEG, NA, 1, (MILK,))],
    14: [dish("Beef Patty", "Spicy Jamaican beef patty", "Mains", 3.49, MEAT, HALAL, 4, (GLUTEN, EGGS)),
         dish("Jerk Chicken Wrap", "Jerk chicken, slaw, hot pepper sauce", "Mains", 6.99, MEAT, HALAL, 9, (GLUTEN, EGGS, MUSTARD)),
         dish("Callaloo Patty", "Leafy greens in flaky pastry", "Mains", 3.29, VEGAN, NA, 4, (GLUTEN,)),
         dish("Fried Plantain", "Sweet ripe plantain", "Starters", 2.99, VEGAN, NA, 6),
         dish("Ginger Beer", "Fiery Jamaican ginger beer", "Drinks", 1.80, VEGAN, NA, 1, (), [("Can", 1.80), ("Bottle 500ml", 2.60)])],
    15: [dish("Chicken Tinga Tacos", "Two tacos, chipotle chicken, salsa", "Mains", 6.49, MEAT, HALAL, 7, (MILK,)),
         dish("Bean & Cheese Burrito", "Black beans, rice, cheese, pico de gallo", "Mains", 6.99, VEG, NA, 8, (GLUTEN, MILK),
              [("Regular", 6.99), ("Large", 8.49)]),
         dish("Nachos with Guacamole", "Tortilla chips, guacamole, salsa", "Starters", 3.99, VEGAN, NA, 4),
         dish("Churros", "Cinnamon sugar churros, chocolate dip", "Desserts", 3.49, VEG, NA, 6, (GLUTEN, MILK, EGGS)),
         dish("Horchata", "Rice and cinnamon drink", "Drinks", 2.49, VEGAN, NA, 2)],
    16: [dish("Mozzarella Corn Dog", "Cheese-filled corn dog, sugar dusted", "Mains", 4.49, VEG, NA, 7, (GLUTEN, MILK, EGGS)),
         dish("Chicken Sausage Corn Dog", "Halal chicken sausage corn dog", "Mains", 4.79, MEAT, HALAL, 7, (GLUTEN, EGGS)),
         dish("Kimchi Fries", "Fries with kimchi and gochujang mayo", "Starters", 3.99, VEG, NA, 6, (EGGS, SOYA, SESAME)),
         dish("Tteokbokki Cup", "Chewy rice cakes in sweet chilli sauce", "Mains", 4.99, VEGAN, NA, 8, (SOYA, SESAME)),
         dish("Banana Milk", "Korean banana milk", "Drinks", 1.99, VEG, NA, 1, (MILK,))],
    17: [dish("Char Siu Bao", "Two steamed BBQ pork buns", "Mains", 4.99, MEAT, NOT_HALAL, 8, (GLUTEN, SOYA, SESAME)),
         dish("Veg Spring Rolls", "Four crispy spring rolls, sweet chilli", "Starters", 3.49, VEGAN, NA, 6, (GLUTEN, SOYA)),
         dish("Prawn Har Gow", "Four steamed prawn dumplings", "Starters", 4.99, MEAT, NA, 8, (CRUSTACEANS, GLUTEN)),
         dish("Egg Fried Rice", "Wok-fried rice with egg and spring onion", "Mains", 3.99, VEG, NA, 6, (EGGS, SOYA),
              [("Regular", 3.99), ("Large", 5.49)]),
         dish("Jasmine Iced Tea", "Lightly sweet jasmine tea", "Drinks", 2.29, VEGAN, NA, 1)],
    18: [dish("Pastel de Nata", "Portuguese custard tart", "Desserts", 1.99, VEG, NA, 2, (GLUTEN, MILK, EGGS),
              [("1 tart", 1.99), ("Box of 4", 6.99)]),
         dish("Bifana Roll", "Marinated pork steak in a soft roll", "Mains", 5.99, MEAT, NOT_HALAL, 9, (GLUTEN, MUSTARD)),
         dish("Peri Peri Chicken Roll", "Halal chicken, peri peri sauce", "Mains", 6.29, MEAT, HALAL, 9, (GLUTEN, EGGS)),
         dish("Cheese Toastie", "Portuguese cheese in a toasted roll", "Mains", 3.99, VEG, NA, 5, (GLUTEN, MILK)),
         dish("Galão", "Portuguese milky coffee", "Drinks", 2.49, VEG, NA, 3, (MILK,))],
    19: [dish("Pierogi Ruskie", "8 dumplings, potato and cheese, fried onion", "Mains", 6.49, VEG, NA, 10, (GLUTEN, MILK, EGGS)),
         dish("Kielbasa Roll", "Smoked pork sausage, mustard, onion", "Mains", 5.49, MEAT, NOT_HALAL, 8, (GLUTEN, MUSTARD)),
         dish("Mushroom Pierogi", "8 dumplings, cabbage and mushroom", "Mains", 6.49, VEGAN, NA, 10, (GLUTEN,)),
         dish("Pączki Doughnut", "Rose jam filled doughnut", "Desserts", 2.29, VEG, NA, 1, (GLUTEN, MILK, EGGS)),
         dish("Kompot", "Homemade fruit drink", "Drinks", 1.99, VEGAN, NA, 1)],
    20: [dish("Chicken Souvlaki Pitta", "Grilled halal chicken, tzatziki, chips inside", "Mains", 7.49, MEAT, HALAL, 9, (GLUTEN, MILK)),
         dish("Halloumi Fries", "With honey and pomegranate", "Starters", 4.49, VEG, NA, 6, (MILK,)),
         dish("Greek Salad Pot", "Feta, olives, tomato, cucumber", "Starters", 4.29, VEG, NA, 3, (MILK, SULPHITES)),
         dish("Loukoumades", "Honey doughnut bites with cinnamon", "Desserts", 3.99, VEG, NA, 7, (GLUTEN, MILK, NUTS)),
         dish("Iced Frappé", "Greek whipped iced coffee", "Drinks", 2.99, VEG, NA, 3, (MILK,))],
    21: [dish("Lemongrass Chicken Banh Mi", "Halal chicken, pickles, coriander", "Mains", 6.99, MEAT, HALAL, 7, (GLUTEN, EGGS, SOYA)),
         dish("Tofu Banh Mi", "Crispy tofu, pickles, chilli", "Mains", 6.49, VEGAN, NA, 7, (GLUTEN, SOYA)),
         dish("Prawn Summer Rolls", "Two rice paper rolls, peanut dip", "Starters", 4.99, MEAT, NA, 5, (CRUSTACEANS, PEANUTS, FISH)),
         dish("Vietnamese Iced Coffee", "Strong coffee, condensed milk", "Drinks", 3.29, VEG, NA, 3, (MILK,)),
         dish("Pandan Waffle", "Green pandan waffle", "Desserts", 3.49, VEG, NA, 6, (GLUTEN, EGGS, MILK), available=False)],
    22: [dish("Falafel Wrap", "Falafel, tahini, pickles, salad", "Mains", 5.99, VEGAN, NA, 6, (GLUTEN, SESAME)),
         dish("Za'atar Manakish", "Flatbread with za'atar and olive oil", "Mains", 3.99, VEGAN, NA, 7, (GLUTEN, SESAME)),
         dish("Chicken Shish Wrap", "Halal chicken shish, garlic toum", "Mains", 7.29, MEAT, HALAL, 9, (GLUTEN,)),
         dish("Hummus & Pitta Pot", "Hummus with warm pitta", "Starters", 3.49, VEGAN, NA, 2, (GLUTEN, SESAME)),
         dish("Mint Lemonade", "Fresh lemon and mint", "Drinks", 2.79, VEGAN, NA, 2, (), [("Regular", 2.79), ("Large", 3.79)])],
    23: [dish("Classic Beef Hot Dog", "Halal beef frank, onions, mustard, ketchup", "Mains", 5.49, MEAT, HALAL, 6, (GLUTEN, MUSTARD)),
         dish("Cheeseburger Slider", "Two mini halal beef cheeseburgers", "Mains", 5.99, MEAT, HALAL, 8, (GLUTEN, MILK, MUSTARD, SESAME)),
         dish("Mac & Cheese Cup", "Creamy three-cheese macaroni", "Starters", 3.99, VEG, NA, 5, (GLUTEN, MILK)),
         dish("Chocolate Chip Cookie", "Warm and gooey", "Desserts", 1.99, VEG, NA, 1, (GLUTEN, MILK, EGGS, SOYA)),
         dish("Vanilla Milkshake", "Thick vanilla shake", "Drinks", 3.99, VEG, NA, 3, (MILK,), [("Regular", 3.99), ("Large", 4.99)])],
    24: [dish("Nutella & Banana Crêpe", "Sweet crêpe with hazelnut spread", "Desserts", 5.49, VEG, NA, 6, (GLUTEN, MILK, EGGS, NUTS, SOYA)),
         dish("Lemon & Sugar Crêpe", "The classic", "Desserts", 3.99, VEG, NA, 5, (GLUTEN, MILK, EGGS)),
         dish("Ham & Emmental Galette", "Buckwheat galette, ham, cheese, egg", "Mains", 6.99, MEAT, NOT_HALAL, 8, (MILK, EGGS)),
         dish("Butter Croissant", "Freshly baked", "Desserts", 1.89, VEG, NA, 1, (GLUTEN, MILK, EGGS)),
         dish("Hot Chocolate", "Rich French hot chocolate", "Drinks", 2.99, VEG, NA, 3, (MILK,))],
    25: [dish("Chicken Pad Thai Pot", "Rice noodles, egg, peanuts, tamarind", "Mains", 7.49, MEAT, HALAL, 9, (EGGS, PEANUTS, FISH, SOYA)),
         dish("Tofu Pad Thai Pot", "Rice noodles, tofu, peanuts", "Mains", 6.99, VEGAN, NA, 9, (PEANUTS, SOYA)),
         dish("Chicken Satay Skewers", "Three skewers, peanut sauce", "Starters", 4.99, MEAT, HALAL, 8, (PEANUTS, SOYA)),
         dish("Mango Sticky Rice", "Coconut sticky rice with mango", "Desserts", 4.49, VEGAN, NA, 3),
         dish("Thai Iced Tea", "Sweet spiced tea with milk", "Drinks", 2.99, VEG, NA, 2, (MILK,))],
    26: [dish("Jollof Rice Pot", "Smoky tomato jollof rice", "Mains", 5.99, VEGAN, NA, 5, (), [("Regular", 5.99), ("Large", 7.49)]),
         dish("Chicken Suya Skewers", "Spicy peanut-rubbed halal chicken", "Mains", 6.49, MEAT, HALAL, 9, (PEANUTS,)),
         dish("Puff Puff", "Six sweet fried dough balls", "Desserts", 2.99, VEG, NA, 6, (GLUTEN, MILK)),
         dish("Dodo (Fried Plantain)", "Sweet fried plantain", "Starters", 2.99, VEGAN, NA, 6),
         dish("Zobo", "Hibiscus and ginger drink", "Drinks", 2.29, VEGAN, NA, 1)],
    27: [dish("Classic Açaí Bowl", "Açaí, banana, granola, honey", "Desserts", 6.99, VEG, NA, 5, (GLUTEN, NUTS),
              [("Regular", 6.99), ("Large", 8.99)]),
         dish("Pão de Queijo", "Five warm cheese bread balls", "Starters", 3.49, VEG, NA, 4, (MILK, EGGS)),
         dish("Chicken Coxinha", "Two crispy chicken croquettes", "Starters", 3.99, MEAT, HALAL, 6, (GLUTEN, MILK, EGGS)),
         dish("Brigadeiro", "Three chocolate truffles", "Desserts", 2.49, VEG, NA, 1, (MILK,)),
         dish("Guaraná", "Brazilian soft drink can", "Drinks", 1.49, VEGAN, NA, 1)],
    28: [dish("Patatas Bravas", "Crispy potatoes, spicy tomato, aioli", "Starters", 4.49, VEG, NA, 7, (EGGS,)),
         dish("Chorizo al Vino", "Pork chorizo in red wine", "Mains", 5.49, MEAT, NOT_HALAL, 6, (SULPHITES,)),
         dish("Spanish Tortilla Slice", "Potato and onion omelette", "Mains", 3.99, VEG, NA, 2, (EGGS,)),
         dish("Manchego Toastie", "Manchego and quince on sourdough", "Mains", 5.29, VEG, NA, 5, (GLUTEN, MILK)),
         dish("Sparkling Lemonade", "Spanish lemon soda", "Drinks", 1.99, VEGAN, NA, 1)],
    29: [dish("Merguez Wrap", "Spiced halal lamb sausage, harissa, salad", "Mains", 6.99, MEAT, HALAL, 8, (GLUTEN,)),
         dish("Msemen with Honey", "Flaky Moroccan pancake", "Desserts", 3.29, VEG, NA, 6, (GLUTEN, MILK)),
         dish("Harira Soup", "Tomato, lentil and chickpea soup", "Starters", 3.99, VEGAN, NA, 3, (CELERY, GLUTEN)),
         dish("Date & Almond Bites", "Four sweet date bites", "Desserts", 2.99, VEGAN, NA, 1, (NUTS,)),
         dish("Moroccan Mint Tea", "Fresh mint green tea", "Drinks", 1.99, VEGAN, NA, 3, (), [("Glass", 1.99), ("Pot for two", 3.49)])],
    30: [dish("Brown Sugar Bubble Tea", "Milk tea with brown sugar pearls", "Drinks", 4.49, VEG, NA, 3, (MILK,),
              [("Regular", 4.49), ("Large", 5.29)]),
         dish("Taro Bubble Tea", "Taro milk tea with pearls", "Drinks", 4.49, VEG, NA, 3, (MILK,), [("Regular", 4.49), ("Large", 5.29)]),
         dish("Mango Fruit Tea", "Green tea, mango, popping boba", "Drinks", 3.99, VEGAN, NA, 3, (), [("Regular", 3.99), ("Large", 4.79)]),
         dish("Popcorn Chicken", "Taiwanese salt and pepper chicken", "Starters", 4.49, MEAT, HALAL, 8, (GLUTEN, EGGS, SOYA)),
         dish("Strawberry Mochi", "Two strawberry mochi", "Desserts", 3.29, VEG, NA, 1, (MILK,))],
    31: [dish("Cod Bites & Chips", "Battered cod goujons with chips", "Mains", 7.49, MEAT, NA, 10, (FISH, GLUTEN),
              [("Regular", 7.49), ("Large", 9.49)]),
         dish("Chip Butty", "Chips in a buttered white roll", "Mains", 3.49, VEG, NA, 6, (GLUTEN, MILK)),
         dish("Battered Sausage", "Pork sausage in crispy batter", "Mains", 2.99, MEAT, NOT_HALAL, 7, (GLUTEN, SULPHITES)),
         dish("Mushy Peas", "Classic side", "Starters", 1.79, VEGAN, NA, 2),
         dish("Sticky Toffee Pudding Pot", "With toffee sauce", "Desserts", 3.49, VEG, NA, 2, (GLUTEN, MILK, EGGS))],
}


def upgrade() -> None:
    """Add 20 restaurants (ids 12-31) in Ilford, Camden and Stratford, with 5 dishes each,
    their allergens and sizes, so Home, search and the filters have plenty to show."""
    # 1. The restaurants
    op.bulk_insert(restaurants, NEW_RESTAURANTS)
    # Tell PostgreSQL the next new restaurant id is 32 (we typed ids 12 to 31 ourselves)
    op.execute("SELECT setval('restaurants_id_seq', (SELECT MAX(id) FROM restaurants))")

    # 2. The dishes: turn the DISHES list above into rows for the menu_items table
    #    (allergens and sizes live in their own tables, so they are left out here)
    rows = []
    for restaurant_id, dishes in DISHES.items():
        for d in dishes:
            rows.append({"restaurant_id": restaurant_id, "name": d["name"], "description": d["description"],
                         "section": d["section"], "price": d["price"], "diet_type": d["diet_type"],
                         "halal_status": d["halal_status"], "prep_minutes": d["prep_minutes"],
                         "is_available": d["is_available"]})
    op.bulk_insert(menu_items, rows)

    # 3. Allergens and sizes. INSERT ... SELECT finds the new dish's id by restaurant id AND
    #    name (two restaurants could both sell a "Falafel Wrap", so the name alone is not enough).
    for restaurant_id, dishes in DISHES.items():
        for d in dishes:
            for allergen in d["allergens"]:
                op.execute(sa.text(
                    "INSERT INTO menu_item_allergens (menu_item_id, allergen_id) "
                    "SELECT m.id, a.id FROM menu_items m, allergens a "
                    "WHERE m.restaurant_id = :rid AND m.name = :dish AND a.name = :allergen"
                ).bindparams(rid=restaurant_id, dish=d["name"], allergen=allergen))
            for size_name, price in d["sizes"] or []:   # "or []": no sizes = loop 0 times
                op.execute(sa.text(
                    "INSERT INTO menu_item_sizes (menu_item_id, name, price) "
                    "SELECT id, :size_name, :price FROM menu_items "
                    "WHERE restaurant_id = :rid AND name = :dish"
                ).bindparams(rid=restaurant_id, dish=d["name"], size_name=size_name, price=price))


def downgrade() -> None:
    """Remove the 20 restaurants again. Deleting the dishes also deletes their allergen
    links, sizes and cart lines (ON DELETE CASCADE). This fails on purpose if anyone has
    ORDERED or RATED one of these restaurants, because order history must not be lost."""
    op.execute(f"DELETE FROM menu_items WHERE restaurant_id BETWEEN {FIRST_ID} AND {LAST_ID}")
    op.execute(f"DELETE FROM restaurants WHERE id BETWEEN {FIRST_ID} AND {LAST_ID}")
