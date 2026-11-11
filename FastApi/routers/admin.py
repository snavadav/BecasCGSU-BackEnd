import logging
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Depends
from fastapi.concurrency import run_in_threadpool
from core.database import supabase_admin
from core.security import get_current_user_profile
from core.validators import UUIDStr
from pydantic import BaseModel, EmailStr, Field, model_validator

router = APIRouter()
logger = logging.getLogger(__name__)

StaffRole = Literal["admin", "campus_admin", "reviewer"]

# --- MODELOS DE DATOS ---



class AdminUserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: StaffRole
    campus: Optional[UUIDStr] = None
    full_name: str = Field(min_length=2, max_length=120)

    @model_validator(mode="after")
    def validate_campus(self):
        if self.role in ("campus_admin", "reviewer") and not self.campus:
            raise ValueError("El centro universitario es obligatorio para este rol")
        if self.role == "admin" and self.campus:
            raise ValueError("Un administrador global no debe tener centro asignado")
        return self

class AdminUserUpdate(BaseModel):
    role: Optional[StaffRole] = None
    campus: Optional[UUIDStr] = None
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    is_active: Optional[bool] = None

# --- DEPENDENCIAS DE SEGURIDAD ---

def verify_super_admin(profile: dict):
    if profile.get('role') != 'admin':
        raise HTTPException(status_code=403, detail="Acceso denegado: Se requieren permisos de Super Admin")



# --- RUTAS ---



@router.post(path= "/admin/users")
async def create_user_with_role(
    user_data: AdminUserCreate,
    profile: dict = Depends(get_current_user_profile)
):
    verify_super_admin(profile) 
    if not supabase_admin: raise HTTPException(status_code=503, detail="BD no disponible")

    try:
        auth_response = await run_in_threadpool(lambda: supabase_admin.auth.admin.create_user({
            "email": user_data.email,
            "password": user_data.password,
            "email_confirm": True,
        }))
        new_user_id = auth_response.user.id

        profile_data = {
            "id": new_user_id,
            "email": user_data.email,
            "full_name": user_data.full_name,
            "role": user_data.role,
            "campus": user_data.campus if user_data.role != "admin" else None,
        }
        await run_in_threadpool(lambda: supabase_admin.table("profiles").upsert(profile_data).execute())

        return {"status": "success", "message": f"Usuario creado: {user_data.email}", "user_id": new_user_id}

    except Exception:
        logger.exception("User creation error")
        raise HTTPException(status_code=400, detail="Error al crear usuario")

    
@router.get(path="/admin/users")
async def list_users(profile: dict = Depends(get_current_user_profile)):
    verify_super_admin(profile)
    try:
        response = await run_in_threadpool(
            lambda: supabase_admin.table("profiles")
            .select("id, email, full_name, role, campus, is_active")
            .execute()
        )
        return {"status": "success", "data": response.data}
    except Exception as exc:
        logger.exception("Error listing users")
        if "is_active" in str(exc):
            raise HTTPException(
                status_code=503,
                detail="La base de datos requiere la migración 20260807140000_add_profile_active_status.sql",
            )
        raise HTTPException(status_code=400, detail="Error al listar usuarios")

@router.delete(path= "/admin/users/{user_id}")
async def delete_user(user_id: UUID, profile: dict = Depends(get_current_user_profile)):
    verify_super_admin(profile)
    user_id = str(user_id)
    try:
        if user_id == profile.get("id"):
            raise HTTPException(status_code=400, detail="No puedes eliminar tu propia cuenta")
        await run_in_threadpool(lambda: supabase_admin.auth.admin.delete_user(user_id))
        return {"status": "success", "message": "Usuario eliminado"}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error deleting user")
        raise HTTPException(status_code=400, detail="Error al eliminar usuario")

@router.put(path= "/admin/users/{user_id}")
async def update_user_role(
    user_id: UUID,
    update_data: AdminUserUpdate,
    profile: dict = Depends(get_current_user_profile)
):
    verify_super_admin(profile)
    user_id = str(user_id)
    try:
        existing = await run_in_threadpool(
            lambda: supabase_admin.table("profiles").select("role, campus, is_active").eq("id", user_id).single().execute()
        )
        if not existing.data:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        data_to_update = update_data.model_dump(exclude_unset=True)
        if "is_active" in data_to_update and existing.data["role"] == "admin":
            raise HTTPException(status_code=403, detail="No se puede desactivar una cuenta de administrador global")
        final_role = data_to_update.get("role", existing.data["role"])
        final_campus = data_to_update.get("campus", existing.data.get("campus"))
        if final_role in ("campus_admin", "reviewer") and not final_campus:
            raise HTTPException(status_code=422, detail="El centro universitario es obligatorio para este rol")
        if final_role == "admin":
            data_to_update["campus"] = None
        if not data_to_update:
            raise HTTPException(status_code=400, detail="Sin datos")

        response = await run_in_threadpool(
            lambda: supabase_admin.table("profiles").update(data_to_update).eq("id", user_id).execute()
        )
        if not response.data: raise HTTPException(status_code=404, detail="Usuario no encontrado")
        return {"status": "success", "message": "Actualizado", "data": response.data}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error updating user")
        raise HTTPException(status_code=400, detail="Error al actualizar usuario")
