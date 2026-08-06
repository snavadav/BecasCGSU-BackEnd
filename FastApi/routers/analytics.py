import logging
from collections import Counter
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from core.database import supabase, supabase_admin


router = APIRouter(
    prefix="/analytics",
    tags=["analytics"],
)

logger = logging.getLogger(__name__)


class ScholarshipClickCreate(BaseModel):
    """
    Datos requeridos para registrar que una beca fue consultada.
    """

    title: str = Field(
        min_length=1,
        max_length=250,
    )


def normalize_scholarship(
    scholarship: dict[str, Any],
    click_counts: Counter,
    historical_titles: dict[str, str],
) -> dict[str, Any]:
    """
    Normaliza los datos de una beca para que el frontend reciba
    siempre los campos id, title y views.
    """

    scholarship_id = str(
        scholarship.get("id") or ""
    )

    scholarship_title = (
        scholarship.get("title")
        or historical_titles.get(scholarship_id)
        or "Beca sin nombre"
    )

    return {
        **scholarship,
        "id": scholarship_id,
        "title": scholarship_title,
        "views": click_counts.get(
            scholarship_id,
            0,
        ),
    }


async def get_scholarship_clicks() -> list[dict[str, Any]]:
    """
    Obtiene los clics registrados.

    Si la tabla scholarship_clicks todavía no existe o no es
    accesible, devuelve una lista vacía para no detener el ranking.
    """

    try:
        response = await run_in_threadpool(
            lambda: (
                supabase
                .table("scholarship_clicks")
                .select(
                    "scholarship_id,scholarship_title"
                )
                .execute()
            )
        )

        return response.data or []

    except Exception as error:
        logger.warning(
            "No fue posible consultar scholarship_clicks. "
            "El ranking continuará con cero consultas. Error: %s",
            error,
        )

        return []


async def get_scholarships() -> list[dict[str, Any]]:
    """
    Obtiene las becas.

    Primero intenta traer las relaciones con tipo de beca y centro
    universitario. Si Supabase no encuentra esas relaciones, hace
    una segunda consulta únicamente a la tabla scholarships.
    """

    try:
        response = await run_in_threadpool(
            lambda: (
                supabase
                .table("scholarships")
                .select(
                    (
                        "*,"
                        "scholarship_types("
                        "id,name"
                        "),"
                        "university_centers("
                        "id,name,acronym"
                        ")"
                    )
                )
                .execute()
            )
        )

        return response.data or []

    except Exception as relation_error:
        logger.warning(
            "No fue posible consultar las relaciones de scholarships. "
            "Se realizará una consulta simple. Error: %s",
            relation_error,
        )

    try:
        response = await run_in_threadpool(
            lambda: (
                supabase
                .table("scholarships")
                .select("*")
                .execute()
            )
        )

        return response.data or []

    except Exception:
        logger.exception(
            "Error al consultar la tabla scholarships"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "No se pudieron obtener las becas "
                "desde la base de datos"
            ),
        )


@router.post("/visit")
async def register_visit():
    """
    Registra una visita general al portal.
    """

    if not supabase_admin:
        raise HTTPException(
            status_code=503,
            detail=(
                "Servicio de base de datos "
                "no disponible"
            ),
        )

    try:
        response = await run_in_threadpool(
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
            "data": response.data or [],
        }

    except Exception:
        logger.exception(
            "Error al registrar visita"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Error interno al registrar "
                "la visita"
            ),
        )


@router.get("/visits")
async def get_total_visits():
    """
    Devuelve el total de visitas registradas.
    """

    if not supabase:
        raise HTTPException(
            status_code=503,
            detail=(
                "Servicio de base de datos "
                "no disponible"
            ),
        )

    try:
        response = await run_in_threadpool(
            lambda: (
                supabase
                .table("page_views")
                .select(
                    "id",
                    count="exact",
                )
                .execute()
            )
        )

        return {
            "status": "success",
            "total_visits": response.count or 0,
        }

    except Exception:
        logger.exception(
            "Error al obtener el total de visitas"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Error interno al obtener "
                "las visitas"
            ),
        )


@router.post(
    "/scholarships/{scholarship_id}/click"
)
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
            detail=(
                "Servicio de base de datos "
                "no disponible"
            ),
        )

    title = payload.title.strip()

    if not title:
        raise HTTPException(
            status_code=400,
            detail=(
                "El título de la beca "
                "es obligatorio"
            ),
        )

    row = {
        "scholarship_id": str(scholarship_id),
        "scholarship_title": title,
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
            "data": response.data or [],
        }

    except Exception:
        logger.exception(
            "Error al registrar clic de beca"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "No se pudo registrar la consulta "
                "de la beca"
            ),
        )


@router.get("/scholarships/ranking")
async def get_scholarship_ranking(
    limit: int = Query(
        default=5,
        ge=1,
        le=20,
    ),
):
    """
    Obtiene las becas más y menos consultadas.

    El ranking continúa funcionando aunque todavía no existan
    registros en scholarship_clicks.

    Cada elemento conserva todos los datos reales de la beca para
    que el frontend pueda abrir su modal informativo.
    """

    if not supabase:
        raise HTTPException(
            status_code=503,
            detail=(
                "Servicio de base de datos "
                "no disponible"
            ),
        )

    try:
        clicks = await get_scholarship_clicks()
        scholarships = await get_scholarships()

        click_counts = Counter()

        historical_titles: dict[str, str] = {}

        for click in clicks:
            scholarship_id = click.get(
                "scholarship_id"
            )

            if not scholarship_id:
                continue

            normalized_id = str(
                scholarship_id
            )

            click_counts[normalized_id] += 1

            scholarship_title = click.get(
                "scholarship_title"
            )

            if scholarship_title:
                historical_titles[
                    normalized_id
                ] = scholarship_title

        ranking = [
            normalize_scholarship(
                scholarship=scholarship,
                click_counts=click_counts,
                historical_titles=historical_titles,
            )
            for scholarship in scholarships
            if scholarship.get("id")
        ]

        existing_ids = {
            str(scholarship.get("id"))
            for scholarship in scholarships
            if scholarship.get("id")
        }

        # Conserva registros históricos aunque la beca haya
        # sido eliminada de la tabla principal.
        for scholarship_id, views in click_counts.items():
            if scholarship_id in existing_ids:
                continue

            ranking.append(
                {
                    "id": scholarship_id,
                    "title": historical_titles.get(
                        scholarship_id,
                        "Beca no disponible",
                    ),
                    "views": views,
                    "status": "archived",
                    "scholarship_types": None,
                    "university_centers": None,
                }
            )

        most_viewed = sorted(
            ranking,
            key=lambda item: (
                -int(item.get("views", 0)),
                str(
                    item.get(
                        "title",
                        "Beca sin nombre",
                    )
                ).lower(),
            ),
        )[:limit]

        least_viewed = sorted(
            ranking,
            key=lambda item: (
                int(item.get("views", 0)),
                str(
                    item.get(
                        "title",
                        "Beca sin nombre",
                    )
                ).lower(),
            ),
        )[:limit]

        return {
            "status": "success",
            "most_viewed": most_viewed,
            "least_viewed": least_viewed,
            "total_scholarships": len(ranking),
            "total_clicks": sum(
                click_counts.values()
            ),
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "Error inesperado al obtener "
            "ranking de becas"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "No se pudo obtener el ranking "
                "de becas"
            ),
        )