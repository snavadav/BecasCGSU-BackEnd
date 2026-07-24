import logging
from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

from core.database import supabase, supabase_admin

router = APIRouter(prefix="/analytics", tags=["analytics"])
logger = logging.getLogger(__name__)


@router.post("/visit")
async def register_visit():
    """
    Registra una visita al sitio. El frontend llama esto una vez por sesión
    (no en cada clic, para no inflar el conteo artificialmente).
    """
    if not supabase_admin:
        raise HTTPException(status_code=503, detail="Servicio de base de datos no disponible")

    try:
        await run_in_threadpool(
            lambda: supabase_admin.table('page_views').insert({}).execute()
        )
        return {"status": "success"}
    except Exception:
        logger.exception("Error al registrar visita")
        raise HTTPException(status_code=500, detail="Error interno al registrar la visita")


@router.get("/visits")
async def get_total_visits():
    """
    Devuelve el número total de visitas registradas.
    Usa count='exact' (igual que en tus otros endpoints) para obtener el
    total sin tener que traer todas las filas.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Servicio de base de datos no disponible")

    try:
        response = await run_in_threadpool(
            lambda: supabase.table('page_views').select('id', count='exact').execute()
        )
        return {"status": "success", "total_visits": response.count or 0}
    except Exception:
        logger.exception("Error al obtener el total de visitas")
        raise HTTPException(status_code=500, detail="Error interno al obtener las visitas")