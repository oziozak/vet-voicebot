from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from api.dependencies import get_current_superadmin_user

router = APIRouter(tags=["Superadmin Templates"], dependencies=[Depends(get_current_superadmin_user)])


@router.get("/", response_class=HTMLResponse)
async def superadmin_main():
    """Ana superadmin dashboard sayfası"""
    with open("templates/superadmin.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


@router.get("/users", response_class=HTMLResponse)
async def superadmin_users():
    """Kullanıcı yönetimi sayfası"""
    with open("templates/superadmin_users.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


@router.get("/clinics", response_class=HTMLResponse)
async def superadmin_clinics():
    """Klinik yönetimi sayfası"""
    with open("templates/superadmin_clinics.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


@router.get("/logs", response_class=HTMLResponse)
async def superadmin_logs():
    """Loglar ve analitikler sayfası"""
    with open("templates/superadmin_logs.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())
