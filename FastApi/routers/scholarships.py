
import logging
from fastapi import APIRouter, HTTPException, Depends, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, model_validator
from typing import Annotated, Optional, List, Literal
from datetime import datetime
from uuid import UUID
from core.database import supabase, supabase_admin  # público para lecturas, admin para escrituras
from core.security import get_current_user_profile
from core.validators import HttpUrlStr, UUIDStr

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


def verify_management_access(profile: dict):
    """Permite consultar el panel a admin, campus_admin y reviewer."""
    if profile.get("role") not in ["admin", "campus_admin", "reviewer"]:
        raise HTTPException(status_code=403, detail="No tienes acceso al panel de gestión")


async def record_scholarship_activity(
    profile: dict,
    action: str,
    scholarship_id: str | None,
    university_center_id: str,
    title: str,
    changed_fields: list[str] | None = None,
):
    """
    Guarda el historial del panel con el actor real. Un fallo de auditoría no
    revierte el CRUD. El trigger log_scholarship_activity omite las escrituras
    de service_role para no duplicar estos registros.
    """
    try:
        await run_in_threadpool(
            lambda: supabase_admin.table("scholarship_activity_log").insert({
                "scholarship_id": scholarship_id,
                "university_center_id": university_center_id,
                "actor_id": profile["id"],
                "action": action,
                "scholarship_title": title,
                "changed_fields": changed_fields or [],
            }).execute()
        )
    except Exception:
        logger.exception("No se pudo registrar la actividad de la beca")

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
# Estados visibles para el público; draft y archived solo los ve el personal.
PublicScholarshipStatus = Literal["active", "closed"]
HIDDEN_STATUSES = ["draft", "archived"]

ShortText = Annotated[str, Field(min_length=1, max_length=300)]
LongText = Annotated[str, Field(min_length=1, max_length=10000)]
OptText = Optional[Annotated[str, Field(max_length=500)]]
RequirementList = Annotated[List[Annotated[str, Field(max_length=1000)]], Field(max_length=100)]


class ScholarshipCreate(BaseModel):
    title: ShortText
    description: LongText
    university_center_id: UUIDStr
    scholarship_type_id: Optional[UUIDStr] = None
    requirements: Optional[RequirementList] = []  # JSONB: lo manejamos como lista de textos
    monto: Optional[float] = Field(default=None, ge=0, le=1_000_000_000)
    duracion: OptText = None
    target_audience: OptText = None
    frequency: OptText = None
    support_type: OptText = None
    contact: OptText = None
    url: HttpUrlStr = None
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
    title: Optional[ShortText] = None
    description: Optional[LongText] = None
    university_center_id: Optional[UUIDStr] = None
    scholarship_type_id: Optional[UUIDStr] = None
    requirements: Optional[RequirementList] = None
    monto: Optional[float] = Field(default=None, ge=0, le=1_000_000_000)
    duracion: OptText = None
    target_audience: OptText = None
    frequency: OptText = None
    support_type: OptText = None
    contact: OptText = None
    url: HttpUrlStr = None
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
async def list_scholarships(
    status: Optional[PublicScholarshipStatus] = None,
    scholarship_type_id: Optional[UUID] = None,
    university_center_id: Optional[UUID] = None,
    search: Optional[str] = Query(default=None, max_length=200),
    limit: int = Query(default=9, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """Lista becas aplicando búsqueda, filtros y paginación."""
    try:
        def query_scholarships():
            query = (
                supabase.table('scholarships')
                .select(
                    '*, university_centers(name, acronym), scholarship_types(name)',
                    count='exact',
                )
            )

            # El endpoint es público: nunca devuelve borradores ni archivadas.
            if status:
                query = query.eq('status', status)
            else:
                query = query.not_.in_('status', HIDDEN_STATUSES)
            if scholarship_type_id:
                query = query.eq('scholarship_type_id', str(scholarship_type_id))
            if university_center_id:
                query = query.eq('university_center_id', str(university_center_id))

            normalized_search = search.strip() if search else ''
            if normalized_search:
                # PostgREST permite buscar en varias columnas mediante OR.
                # Se eliminan caracteres con significado estructural para que
                # el texto del usuario no altere la expresión del filtro.
                safe_search = ''.join(
                    character
                    for character in normalized_search
                    if character not in '(),"\\*:'
                )
                if safe_search:
                    pattern = f'%{safe_search}%'
                    query = query.or_(
                        f'title.ilike.{pattern},description.ilike.{pattern}'
                    )

            return (
                query
                .order('created_at', desc=True)
                .range(offset, offset + limit - 1)
                .execute()
            )

        response = await run_in_threadpool(query_scholarships)
        return {
            'items': response.data or [],
            'total': response.count or 0,
        }
    except Exception:
        logger.exception("Error listing scholarships")
        raise HTTPException(status_code=500, detail="Error al obtener becas")


@router.get(path="/management/scholarships")
async def list_management_scholarships(
    profile: dict = Depends(get_current_user_profile),
):
    """Lista becas para el panel, filtrando por centro a subadministradores y revisores."""
    verify_management_access(profile)
    try:
        def query_scholarships():
            query = (
                supabase_admin.table("scholarships")
                .select("*, university_centers(name, acronym), scholarship_types(name)")
                .order("created_at", desc=True)
            )
            if profile.get("role") in ("campus_admin", "reviewer"):
                campus = profile.get("campus")
                if not campus:
                    raise HTTPException(status_code=403, detail="Tu cuenta no tiene centro universitario asignado")
                query = query.eq("university_center_id", campus)
            return query.execute()

        response = await run_in_threadpool(query_scholarships)
        return response.data
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error listing management scholarships")
        raise HTTPException(status_code=500, detail="Error al obtener becas")


@router.get(path="/management/summary")
async def get_management_summary(profile: dict = Depends(get_current_user_profile)):
    """Resumen e historial del alcance permitido para el usuario autenticado."""
    verify_management_access(profile)
    try:
        def fetch_summary():
            scholarships_query = supabase_admin.table("scholarships").select("id, status", count="exact")
            activity_query = (
                supabase_admin.table("scholarship_activity_log")
                .select("id, action, scholarship_title, created_at, actor_id")
                .order("created_at", desc=True)
                .limit(10)
            )
            if profile.get("role") in ("campus_admin", "reviewer"):
                campus = profile.get("campus")
                if not campus:
                    raise HTTPException(status_code=403, detail="Tu cuenta no tiene centro universitario asignado")
                scholarships_query = scholarships_query.eq("university_center_id", campus)
                activity_query = activity_query.eq("university_center_id", campus)
            return scholarships_query.execute(), activity_query.execute()

        scholarships, activity = await run_in_threadpool(fetch_summary)
        items = scholarships.data or []
        return {
            "total": len(items),
            "active": sum(item.get("status") == "active" for item in items),
            "draft": sum(item.get("status") == "draft" for item in items),
            "history": activity.data or [],
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error loading management summary")
        raise HTTPException(status_code=500, detail="Error al obtener el resumen")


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
        created = response.data[0]
        await record_scholarship_activity(
            profile, "created", created["id"], created["university_center_id"], created["title"]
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
    scholarship_id: UUID,
    scholarship: ScholarshipUpdate,
    profile: dict = Depends(get_current_user_profile)
):
    """Actualiza una beca existente. Requiere permisos de admin o campus_admin."""
    scholarship_id = str(scholarship_id)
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
        updated = response.data[0]
        await record_scholarship_activity(
            profile, "updated", updated["id"], updated["university_center_id"], updated["title"],
            changed_fields=sorted(update_data.keys()),
        )
        return {"status": "success", "message": "Beca actualizada", "data": response.data}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error updating scholarship")
        raise HTTPException(status_code=400, detail="Error al actualizar beca")


# 3. ELIMINAR BECA (Delete) - Admin
@router.delete(path="/scholarships/{scholarship_id}")
async def delete_scholarship(
    scholarship_id: UUID,
    profile: dict = Depends(get_current_user_profile)
):
    """Elimina una beca. Requiere permisos de admin o campus_admin."""
    scholarship_id = str(scholarship_id)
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
        deleted = response.data[0]
        await record_scholarship_activity(
            profile, "deleted", scholarship_id, existing.data["university_center_id"], deleted.get("title", "Beca eliminada")
        )
        return {"status": "success", "message": "Beca eliminada", "data": response.data}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error deleting scholarship")
        raise HTTPException(status_code=400, detail="Error al eliminar beca")
