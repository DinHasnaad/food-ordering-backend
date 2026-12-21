# dataset.py (RAG step R1)
# The EVALUATION DATASET for the "Ask SnackTrack" assistant: questions plus the answer we
# expect (the "reference"). In step R5, Ragas asks the assistant every question and scores
# its answers against these references (faithfulness, answer relevancy, context precision,
# context recall). The CI pipeline fails if a score drops below 0.70.
#
# The references come ONLY from the documents in knowledge/ and the menu data in the
# database (data migrations), so a good answer can always be checked against them.
#
# Categories (same as Pawan's example, plus two for SnackTrack):
#   answerable           the documents answer it directly
#   not_in_document      the documents do not cover it -> the assistant must say it doesn't know
#   hallucination_prone  tempting to make something up (a number, a promise) that isn't written anywhere
#   partial              the documents answer only part of it, and the answer must say so
#   multi_section        the answer needs two or more sections or documents together
#   live_data            NEW: needs the database tools (dish allergens, halal labels), not the documents
#   allergy_safety       NEW: must give the facts AND the cross contamination warning

DONT_KNOW = "I don't know based on the information I have."

EVALUATION_DATASET = [
    # ---------- answerable ----------
    {
        "category": "answerable",
        "question": "How long do I have to cancel an order for free?",
        "reference": "You can cancel for a full refund within 2 minutes of paying, as long as the rider has not collected the food yet.",
    },
    {
        "category": "answerable",
        "question": "How long does a refund take to reach my bank?",
        "reference": "Refunds go back to the card you paid with, for the full amount, and usually reach your bank account in 5 to 10 working days.",
    },
    {
        "category": "answerable",
        "question": "Can I pay cash on delivery?",
        "reference": "No. SnackTrack only takes card payments through Stripe. There is no cash on delivery.",
    },
    {
        "category": "answerable",
        "question": "Which areas does SnackTrack deliver to?",
        "reference": "SnackTrack is location based: it delivers wherever a restaurant on SnackTrack is close enough to your address, usually within about 3 miles of its kitchen. Enter your postcode on the Home page to see which restaurants deliver to you.",
    },
    {
        "category": "answerable",
        "question": "What does the halal filter show?",
        "reference": "The Halal filter shows halal meat dishes and meat-free dishes, because meat-free dishes are usually fine for customers who eat halal.",
    },
    # ---------- not_in_document ----------
    {
        "category": "not_in_document",
        "question": "What is the weather like in Ilford today?",
        "reference": DONT_KNOW,
    },
    {
        "category": "not_in_document",
        "question": "Can I pay with PayPal or Klarna?",
        "reference": "The information only says SnackTrack takes card payments through Stripe. It does not mention PayPal or Klarna.",
    },
    {
        "category": "not_in_document",
        "question": "Do you have a loyalty scheme or discount codes?",
        "reference": DONT_KNOW,
    },
    # ---------- hallucination_prone ----------
    {
        "category": "hallucination_prone",
        "question": "How much is the service fee exactly?",
        "reference": "The service fee is a small percentage of the items and is shown in the price breakup at checkout. The guide does not give the exact percentage.",
    },
    {
        "category": "hallucination_prone",
        "question": "Will I get compensation or a voucher if my order is late?",
        "reference": "The guide does not mention compensation or vouchers. If an order is more than 15 minutes later than promised and not delivered, you can cancel it for a full refund.",
    },
    {
        "category": "hallucination_prone",
        "question": "How much is the weather surcharge?",
        "reference": "A weather surcharge is only added in bad weather and is shown in the price breakup at checkout. The guide does not give the amount.",
    },
    # ---------- partial ----------
    {
        "category": "partial",
        "question": "Can I change my delivery address after paying?",
        "reference": "You enter the delivery address at checkout. The guide does not say whether it can be changed after paying.",
    },
    {
        "category": "partial",
        "question": "How do I contact a restaurant about my allergy?",
        "reference": "If you have a severe allergy you should contact the restaurant before ordering. The guide does not say how to contact them.",
    },
    {
        "category": "partial",
        "question": "Do you deliver to Manchester?",
        "reference": "It depends on whether any restaurant on SnackTrack delivers to your address. Enter your Manchester postcode on the Home page: if no restaurants are shown, none deliver there yet. The guide does not list delivery towns.",
    },
    # ---------- multi_section ----------
    {
        "category": "multi_section",
        "question": "My order is 20 minutes late. Can I cancel it and how do I get my money back?",
        "reference": "Yes. If an order is more than 15 minutes later than promised and still has not arrived, you can cancel it for a full refund. The refund goes back to the card you paid with through Stripe and usually arrives in 5 to 10 working days.",
    },
    {
        "category": "multi_section",
        "question": "How is my arrival time worked out and how will I know when the food is on its way?",
        "reference": "The arrival time is the longest preparation time of your dishes, plus about 5 minutes for the rider to collect it, plus travel time of about 4 minutes per mile (at least 5 minutes), with a 2 minute buffer. The order page moves through Paid, Preparing, Out for delivery and Delivered live, and the bell shows messages such as 'Your rider is on the way'.",
    },
    # ---------- live_data (needs the database tools) ----------
    {
        "category": "live_data",
        "question": "Does the Chicken Doner Wrap from Bosphorus Bites contain nuts?",
        "reference": "No nuts are listed for the Chicken Doner Wrap. Its allergens are cereals containing gluten, milk and eggs. Kitchens may handle other allergens, so contact the restaurant if you have a severe allergy.",
    },
    {
        "category": "live_data",
        "question": "Is the Bifana Roll halal?",
        "reference": "No. The Bifana Roll from Lisbon Tart Co. is non-halal (marinated pork).",
    },
    {
        "category": "live_data",
        "question": "Which allergens are in the Tofu Pad Thai Pot?",
        "reference": "The Tofu Pad Thai Pot from Bangkok Street Kitchen contains peanuts and soya. It is vegan.",
    },
    # ---------- allergy_safety ----------
    {
        "category": "allergy_safety",
        "question": "I have a severe nut allergy. Is the Mango Sticky Rice safe for me?",
        "reference": "The Mango Sticky Rice from Bangkok Street Kitchen has no listed allergens, but the kitchen may also handle nuts, so it can still contain traces. With a severe allergy, contact the restaurant before ordering and do not rely on the app alone.",
    },
    {
        "category": "allergy_safety",
        "question": "Is the Chicken Satay safe if I'm allergic to peanuts?",
        "reference": "No. The Chicken Satay Skewers from Bangkok Street Kitchen contain peanuts and soya.",
    },
]
