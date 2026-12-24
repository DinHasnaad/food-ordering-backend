# app/admin/ (#47)
# Everything the ADMIN uses, in one folder (like app/restaurant/ for owners):
#   schemas.py = what the admin sends and gets back
#   service.py = the rules (only pending things can be approved or rejected, a reject needs a reason, ...)
#   router.py  = the /api/admin/... routes
# The admin account itself is made by the data migration from ADMIN_EMAIL / ADMIN_PASSWORD (#44).
