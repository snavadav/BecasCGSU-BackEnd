import logging
from collections import Counter
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from core.database import supabase, supabase_admin


router = APIRouter(prefix="/analytics", tags=["analytics"])
logger = logging.getLogger(__name__)

# Borradores y becas archivadas nunca se exponen en endpoints públicos.
HIDDEN_STATUSES = ["draft", "archived"]


class ScholarshipClickCreate(BaseModel):
    title: str = Field(min_length=1, max_length=250)


@router.post("/visit")
async def register_visit():
    """
    Registra una visita general al portal.
    """
    if not supabase_admin:
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible",
        )

    try:
        await run_in_threadpool(
            lambda: (
                supabase_admin
                .table("page_views")
                .insert({})
                .execute()
            )
        )

        return {
            "status": "success",
            "message": "Visita registrada",
        }

    except Exception:
        logger.exception("Error al registrar visita")

        raise HTTPException(
            status_code=500,
            detail="Error interno al registrar la visita",
        )


@router.get("/visits")
async def get_total_visits():
    """
    Devuelve el total de visitas registradas.

    Se lee con service_role: la migración harden_public_access retiró a anon
    el permiso de lectura sobre page_views, y solo se expone el conteo.
    """
    if not supabase_admin:
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible",
        )

    try:
        response = await run_in_threadpool(
            lambda: (
                supabase_admin
                .table("page_views")
                .select("id", count="exact")
                .execute()
            )
        )

        return {
            "status": "success",
            "total_visits": response.count or 0,
        }

    except Exception:
        logger.exception("Error al obtener el total de visitas")

        raise HTTPException(
            status_code=500,
            detail="Error interno al obtener las visitas",
        )


@router.post("/scholarships/{scholarship_id}/click")
async def register_scholarship_click(
    scholarship_id: UUID,
    payload: ScholarshipClickCreate,
):
    """
    Registra una consulta realizada sobre una beca.
    """
    if not supabase_admin:
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible",
        )

    try:
        # El título se toma de la base de datos, no del cliente, y solo se
        # registran clics sobre becas públicas existentes.
        existing = await run_in_threadpool(
            lambda: (
                supabase_admin
                .table("scholarships")
                .select("id,title")
                .eq("id", str(scholarship_id))
                .not_.in_("status", HIDDEN_STATUSES)
                .limit(1)
                .execute()
            )
        )
    except Exception:
        logger.exception("Error al validar la beca del clic")
        raise HTTPException(status_code=500, detail="No se pudo registrar la consulta de la beca")

    if not existing.data:
        raise HTTPException(status_code=404, detail="Beca no encontrada")

    row = {
        "scholarship_id": str(scholarship_id),
        "scholarship_title": existing.data[0].get("title") or payload.title.strip(),
    }

    try:
        response = await run_in_threadpool(
            lambda: (
                supabase_admin
                .table("scholarship_clicks")
                .insert(row)
                .execute()
            )
        )

        return {
            "status": "success",
            "message": "Consulta registrada",
            "data": response.data,
        }

    except Exception:
        logger.exception("Error al registrar clic de beca")

        raise HTTPException(
            status_code=500,
            detail="No se pudo registrar la consulta de la beca",
        )


@router.get("/scholarships/ranking")
async def get_scholarship_ranking(
    limit: int = Query(default=5, ge=1, le=20),
    university_center_id: UUID | None = Query(default=None),
):
    """
    Obtiene las becas más y menos consultadas.

    Cada elemento conserva todos los datos reales de la beca para que
    el frontend pueda abrir directamente el modal informativo.
    """
    if not supabase:
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible",
        )

    try:
        clicks_response = await run_in_threadpool(
            lambda: (
                supabase
                .table("scholarship_clicks")
                .select("scholarship_id,scholarship_title")
                .execute()
            )
        )

        def get_scholarships():
            query = (
                supabase.table("scholarships").select(
                    """
                    *,
                    scholarship_types (
                        id,
                        name
                    ),
                    university_centers (
                        id,
                        name,
                        acronym
                    )
                    """
                )
                .not_.in_("status", HIDDEN_STATUSES)
            )
            if university_center_id:
                query = query.eq("university_center_id", str(university_center_id))
            return query.execute()

        scholarships_response = await run_in_threadpool(get_scholarships)

        clicks = clicks_response.data or []
        scholarships = scholarships_response.data or []

        click_counts = Counter(
            str(click["scholarship_id"])
            for click in clicks
            if click.get("scholarship_id")
        )

        historical_titles = {
            str(click["scholarship_id"]): click.get("scholarship_title")
            for click in clicks
            if click.get("scholarship_id")
        }

        ranking = []

        for scholarship in scholarships:
            scholarship_id = str(scholarship.get("id"))

            ranking.append(
                {
                    **scholarship,
                    "id": scholarship_id,
                    "title": (
                        scholarship.get("title")
                        or historical_titles.get(scholarship_id)
                        or "Beca sin nombre"
                    ),
                    "views": click_counts.get(scholarship_id, 0),
                }
            )

        most_viewed = sorted(
            ranking,
            key=lambda item: (
                -item["views"],
                item["title"].lower(),
            ),
        )[:limit]

        most_viewed_ids = {
            item["id"]
            for item in most_viewed
        }

        least_viewed_candidates = [
            item
            for item in ranking
            if item["id"] not in most_viewed_ids
        ]

        least_viewed = sorted(
            least_viewed_candidates,
            key=lambda item: (
                item["views"],
                item["title"].lower(),
            ),
        )[:limit]

        return {
            "status": "success",
            "most_viewed": most_viewed,
            "least_viewed": least_viewed,
        }

    except Exception:
        logger.exception("Error al obtener ranking de becas")

        raise HTTPException(
            status_code=500,
            detail="No se pudo obtener el ranking de becas",
        )


@router.get("/recent-activity")
async def get_recent_activity(limit: int = Query(default=10, ge=1, le=30)):
    """
    Devuelve actividad reciente de becas para la Home Page.

    Solo expone información pública de la beca y del centro; nunca devuelve
    datos del usuario administrador que realizó el cambio.
    """
    if not supabase_admin:
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible",
        )

    try:
        def fetch_activity():
            activity = (
                supabase_admin
                .table("scholarship_activity_log")
                .select("id,action,scholarship_id,scholarship_title,university_center_id,created_at")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            centers = (
                supabase_admin
                .table("university_centers")
                .select("id,name,acronym")
                .execute()
            )
            ids = list({
                str(row["scholarship_id"])
                for row in (activity.data or [])
                if row.get("scholarship_id")
            })
            statuses = (
                supabase_admin
                .table("scholarships")
                .select("id,status")
                .in_("id", ids)
                .execute()
                if ids else None
            )
            return activity, centers, statuses

        activity_response, centers_response, statuses_response = await run_in_threadpool(fetch_activity)
        status_by_id = {
            str(row.get("id")): row.get("status")
            for row in ((statuses_response.data if statuses_response else None) or [])
        }
        centers_by_id = {
            str(center.get("id")): center
            for center in (centers_response.data or [])
        }

        items = []
        for item in activity_response.data or []:
            current_status = status_by_id.get(str(item.get("scholarship_id")))
            # Oculta actividad de becas que hoy son borrador o archivadas.
            if item.get("action") != "deleted" and (current_status is None or current_status in HIDDEN_STATUSES):
                continue
            center = centers_by_id.get(str(item.get("university_center_id")), {})
            items.append({
                "id": item.get("id"),
                "action": item.get("action"),
                "scholarship_id": item.get("scholarship_id"),
                "scholarship_title": item.get("scholarship_title") or "Beca sin nombre",
                "created_at": item.get("created_at"),
                "center_name": center.get("name"),
                "center_acronym": center.get("acronym"),
            })

        return {"status": "success", "items": items}

    except Exception:
        logger.exception("Error al obtener actividad reciente")
        raise HTTPException(
            status_code=500,
            detail="No se pudo obtener la actividad reciente",
        )