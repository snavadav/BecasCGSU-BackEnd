import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from core.database import supabase


router = APIRouter()
logger = logging.getLogger(__name__)


def sanitize_search_term(search_term: str) -> str:
    """
    Limpia el texto antes de enviarlo al filtro de Supabase.
    """

    if not search_term:
        return ""

    sanitized = search_term.strip()
    sanitized = sanitized.replace("\\", "\\\\")
    sanitized = sanitized.replace("%", "\\%")
    sanitized = sanitized.replace("_", "\\_")
    sanitized = sanitized.replace("\x00", "")

    return sanitized[:150]


@router.get("/scholarships")
async def get_scholarships(
    status: Optional[str] = Query(
        default=None,
        description="Filter by status",
    ),
    search: Optional[str] = Query(
        default=None,
        description="Search in title and description",
    ),
    scholarship_type_id: Optional[str] = Query(
        default=None,
        description="Filter by scholarship type",
    ),
    university_center_id: Optional[str] = Query(
        default=None,
        description="Filter by university center",
    ),
    limit: int = Query(
        default=100,
        ge=1,
        le=1000,
        description="Max results",
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Pagination offset",
    ),
) -> dict:
    """
    Obtiene las becas desde la tabla principal `scholarships`.
    """

    if not supabase:
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible",
        )

    try:
        query = (
            supabase
            .table("scholarships")
            .select("*", count="exact")
        )

        if search:
            sanitized_search = sanitize_search_term(search)

            if sanitized_search:
                query = query.or_(
                    f"title.ilike.%{sanitized_search}%,"
                    f"description.ilike.%{sanitized_search}%"
                )

        if status:
            query = query.eq(
                "status",
                status,
            )

        if scholarship_type_id:
            query = query.eq(
                "scholarship_type_id",
                scholarship_type_id,
            )

        if university_center_id:
            query = query.eq(
                "university_center_id",
                university_center_id,
            )

        query = query.order(
            "created_at",
            desc=True,
        )

        query = query.range(
            offset,
            offset + limit - 1,
        )

        response = await run_in_threadpool(
            query.execute,
        )

        data = response.data or []

        return {
            "status": "success",
            "data": data,
            "count": len(data),
            "total": response.count or 0,
            "limit": limit,
            "offset": offset,
        }

    except Exception as error:
        logger.exception(
            "Error al obtener becas",
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Error interno al obtener becas: "
                f"{str(error)}"
            ),
        )


@router.get("/scholarship-types")
async def get_scholarship_types() -> dict:
    """
    Obtiene los tipos de beca reales.
    """

    if not supabase:
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible",
        )

    try:
        response = await run_in_threadpool(
            lambda: (
                supabase
                .table("scholarship_types")
                .select("*")
                .order("name")
                .execute()
            )
        )

        return {
            "status": "success",
            "data": response.data or [],
        }

    except Exception as error:
        logger.exception(
            "Error al obtener tipos de beca",
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Error interno al obtener tipos de beca: "
                f"{str(error)}"
            ),
        )


@router.get("/university-centers")
async def get_university_centers() -> dict:
    """
    Obtiene los centros universitarios reales.
    """

    if not supabase:
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible",
        )

    try:
        response = await run_in_threadpool(
            lambda: (
                supabase
                .table("university_centers")
                .select("*")
                .order("name")
                .execute()
            )
        )

        return {
            "status": "success",
            "data": response.data or [],
        }

    except Exception as error:
        logger.exception(
            "Error al obtener centros universitarios",
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Error interno al obtener centros universitarios: "
                f"{str(error)}"
            ),
        )