
import logging
from fastapi import APIRouter, HTTPException, Depends
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, model_validator
from typing import Optional, List, Literal
from datetime import datetime
from core.database import supabase, supabase_admin  # público para lecturas, admin para escrituras
from core.security import get_current_user_profile

router = APIRouter()
logger = logging.getLogger(__name__)

# --- SECURITY HELPERS ---

def verify_admin_or_campus_admin(profile: dict):
    """Verifica que el usuario sea admin o campus_admin."""
    if profile.get('role') not in ['admin', 'campus_admin']:
        raise HTTPException(
            status_code=403,
            detail="Acceso denegado: Se requieren permisos de administrador"
        )

def verify_super_admin(profile: dict):
    """Verifica que el usuario sea super admin (admin global)."""
    if profile.get('role') != 'admin':
        raise HTTPException(
            status_code=403,
            detail="Acceso denegado: Se requieren permisos de Super Admin"
        )


def verify_campus_ownership(profile: dict, university_center_id: str):
    """
    Verifica que un campus_admin solo pueda gestionar becas de su campus.
    Super admin puede gestionar cualquier campus.
    """
    role = profile.get('role')

    if role == 'admin':
        return True  # Super admin puede todo

    if role == 'campus_admin':
        campus = profile.get('campus')
        if not campus:
            raise HTTPException(
                status_code=403,
                detail="Tu usuario es Admin de Sede pero no tiene campus asignado"
            )
        if campus != university_center_id:
            raise HTTPException(
                status_code=403,
                detail="No tienes permiso para gestionar becas de otro campus"
            )
        return True

    return False


# --- MODELOS DE DATOS ---

ScholarshipStatus = Literal["active", "closed", "draft", "archived"]


class ScholarshipCreate(BaseModel):
    title: str
    description: str
    university_center_id: str  # UUID
    scholarship_type_id: Optional[str] = None  # UUID
    requirements: Optional[List[str]] = []  # JSONB: lo manejamos como lista de textos
    monto: Optional[float] = None
    duracion: Optional[str] = None
    target_audience: Optional[str] = None
    frequency: Optional[str] = None
    support_type: Optional[str] = None
    contact: Optional[str] = None
    url: Optional[str] = None
    application_start_date: datetime
    application_end_date: datetime
    status: ScholarshipStatus = "active"


    @model_validator(mode="after")
    def check_dates(self):
        if self.application_end_date <= self.application_start_date:
            raise ValueError(
                "La fecha de fin debe ser posterior a la fecha de inicio"
            )
        return self


class ScholarshipUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    university_center_id: Optional[str] = None
    scholarship_type_id: Optional[str] = None
    requirements: Optional[List[str]] = None
    monto: Optional[float] = None
    duracion: Optional[str] = None
    target_audience: Optional[str] = None
    frequency: Optional[str] = None
    support_type: Optional[str] = None
    contact: Optional[str] = None
    url: Optional[str] = None
    application_start_date: Optional[datetime] = None
    application_end_date: Optional[datetime] = None
    status: Optional[ScholarshipStatus] = None

    @model_validator(mode="after")
    def check_dates(self):
        # Solo validamos si ambas fechas vienen en el mismo payload de update.
        if self.application_start_date and self.application_end_date:
            if self.application_end_date <= self.application_start_date:
                raise ValueError(
                    "La fecha de fin debe ser posterior a la fecha de inicio"
                )
        return self


# --- PERFIL DEL USUARIO AUTENTICADO ---

@router.get(path="/me")
async def get_me(profile: dict = Depends(get_current_user_profile)):
    """Devuelve el perfil del usuario autenticado (incluye su rol)."""
    return profile


# --- CATÁLOGOS (lectura pública para llenar selects del front) ---

@router.get(path="/university-centers")
async def list_university_centers():
    """Lista los centros universitarios."""
    try:
        response = await run_in_threadpool(
            lambda: supabase.table('university_centers')
                .select('id, name, acronym')
                .order('name')
                .execute()
        )
        return response.data
    except Exception:
        logger.exception("Error listing university centers")
        raise HTTPException(status_code=500, detail="Error al obtener centros")


@router.get(path="/scholarship-types")
async def list_scholarship_types():
    """Lista los tipos de beca."""
    try:
        response = await run_in_threadpool(
            lambda: supabase.table('scholarship_types')
                .select('id, name')
                .order('name')
                .execute()
        )
        return response.data
    except Exception:
        logger.exception("Error listing scholarship types")
        raise HTTPException(status_code=500, detail="Error al obtener tipos de beca")


# --- RUTAS DEL CRUD ---

# 0. LISTAR BECAS (Read) - Público
@router.get(path="/scholarships")
async def list_scholarships():
    """Lista todas las becas con su centro universitario y tipo."""
    try:
        response = await run_in_threadpool(
            lambda: supabase.table('scholarships')
                .select('*, university_centers(name, acronym), scholarship_types(name)')
                .order('created_at', desc=True)
                .execute()
        )
        return response.data
    except Exception:
        logger.exception("Error listing scholarships")
        raise HTTPException(status_code=500, detail="Error al obtener becas")


# 1. CREAR BECA (Create) - Admin
@router.post(path="/scholarships")
async def create_scholarship(
    scholarship: ScholarshipCreate,
    profile: dict = Depends(get_current_user_profile)
):
    """Crea una nueva beca. Requiere permisos de admin o campus_admin."""
    verify_admin_or_campus_admin(profile)

    # Verificar que campus_admin solo cree becas de su campus
    verify_campus_ownership(profile, scholarship.university_center_id)

    if not supabase_admin:
        raise HTTPException(status_code=503, detail="Falta Service Key para escritura")

    try:
        # Convertimos el modelo a diccionario y las fechas a string ISO
        data = scholarship.model_dump()
        data['application_start_date'] = data['application_start_date'].isoformat()
        data['application_end_date'] = data['application_end_date'].isoformat()

        response = await run_in_threadpool(
            lambda: supabase_admin.table('scholarships').insert(data).execute()
        )
        return {"status": "success", "message": "Beca creada", "data": response.data}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error creating scholarship")
        raise HTTPException(status_code=400, detail="Error al crear beca")


# 2. ACTUALIZAR BECA (Update) - Admin
@router.put(path="/scholarships/{scholarship_id}")
async def update_scholarship(
    scholarship_id: str,
    scholarship: ScholarshipUpdate,
    profile: dict = Depends(get_current_user_profile)
):
    """Actualiza una beca existente. Requiere permisos de admin o campus_admin."""
    verify_admin_or_campus_admin(profile)

    if not supabase_admin:
        raise HTTPException(status_code=503, detail="Falta Service Key")

    try:
        # Primero verificar que la beca existe y obtener su campus
        existing = await run_in_threadpool(
            lambda: supabase_admin.table('scholarships')
                .select('university_center_id')
                .eq('id', scholarship_id)
                .single()
                .execute()
        )

        if not existing.data:
            raise HTTPException(status_code=404, detail="Beca no encontrada")

        # Verificar permisos de campus
        verify_campus_ownership(profile, existing.data['university_center_id'])

        # Si se está cambiando el campus, verificar permisos para el nuevo campus
        if scholarship.university_center_id:
            verify_campus_ownership(profile, scholarship.university_center_id)

        # Filtramos campos vacíos
        update_data = {
            k: v for k, v in scholarship.model_dump().items() if v is not None
        }

        if not update_data:
            raise HTTPException(status_code=400, detail="No se enviaron datos")

        # Serializar fechas si existen
        if 'application_start_date' in update_data:
            update_data['application_start_date'] = update_data['application_start_date'].isoformat()
        if 'application_end_date' in update_data:
            update_data['application_end_date'] = update_data['application_end_date'].isoformat()

        response = await run_in_threadpool(
            lambda: supabase_admin.table('scholarships')
                .update(update_data)
                .eq('id', scholarship_id)
                .execute()
        )
        if not response.data:
            raise HTTPException(status_code=404, detail="Beca no encontrada")
        return {"status": "success", "message": "Beca actualizada", "data": response.data}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error updating scholarship")
        raise HTTPException(status_code=400, detail="Error al actualizar beca")


# 3. ELIMINAR BECA (Delete) - Admin
@router.delete(path="/scholarships/{scholarship_id}")
async def delete_scholarship(
    scholarship_id: str,
    profile: dict = Depends(get_current_user_profile)
):
    """Elimina una beca. Requiere permisos de admin o campus_admin."""
    verify_admin_or_campus_admin(profile)

    if not supabase_admin:
        raise HTTPException(status_code=503, detail="Falta Service Key")

    try:
        # Verificar que la beca existe y obtener su campus para validar permisos
        existing = await run_in_threadpool(
            lambda: supabase_admin.table('scholarships')
                .select('university_center_id')
                .eq('id', scholarship_id)
                .single()
                .execute()
        )

        if not existing.data:
            raise HTTPException(status_code=404, detail="Beca no encontrada")

        # Verificar permisos de campus
        verify_campus_ownership(profile, existing.data['university_center_id'])

        response = await run_in_threadpool(
            lambda: supabase_admin.table('scholarships')
                .delete()
                .eq('id', scholarship_id)
                .execute()
        )
        if not response.data:
            raise HTTPException(status_code=404, detail="Beca no encontrada (ya eliminada?)")
        return {"status": "success", "message": "Beca eliminada", "data": response.data}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error deleting scholarship")
        raise HTTPException(status_code=400, detail="Error al eliminar beca")
