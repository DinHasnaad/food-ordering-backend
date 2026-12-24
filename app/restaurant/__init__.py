# app/restaurant/ (#44, #45)
# Everything a RESTAURANT OWNER uses, in one folder:
#   schemas.py = what the owner sends and gets back
#   service.py = the rules (only your own restaurants, new ones start "pending", ...)
#   router.py  = the /api/owner/... routes
# The Restaurant model and RestaurantRepository stay in app/models and app/repositories,
# because customers' pages use them too.
