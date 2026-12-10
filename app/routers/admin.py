# admin.py (routes)
# Routes only admins may use. For now there's one simple check route;
# the real admin features (approve restaurants, set fees) come in Sprint 3.

from fastapi import APIRouter, Depends

from app.dependencies import require_role

router = APIRouter(prefix="/api/admin", tags=["Admin"])


# GET /api/admin/check -> 200 for admins, 403 for everyone else
@router.get("/check")
def admin_check(user: dict = Depends(require_role("admin"))):
    return {"message": "Hello admin", "user": user}