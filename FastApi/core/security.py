from fastapi import HTTPException, Header
from core.database import supabase_admin
import logging

# Se crea una sola vez cuando se carga el módulo
logger = logging.getLogger(__name__)


async def get_current_user_profile(authorization: str = Header(None)):
    """
    Valida el token JWT enviado en el encabezado Authorization
    y devuelve el perfil del usuario desde Supabase.
    """

    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Falta el token de autenticación"
        )

    try:
        token = authorization.replace("Bearer ", "")

        user_response = supabase_admin.auth.get_user(token)
        user_id = user_response.user.id

        profile_response = (
            supabase_admin
            .table("profiles")
            .select("*")
            .eq("id", user_id)
            .single()
            .execute()
        )

        if not profile_response.data:
            raise HTTPException(
                status_code=404,
                detail="Perfil de usuario no encontrado"
            )

        return profile_response.data

    # Si ya es un HTTPException, simplemente lo volvemos a lanzar
    except HTTPException:
        raise

    # Cualquier otro error inesperado
    except Exception:
        logger.exception("Error al obtener el perfil del usuario")

        raise HTTPException(
            status_code=500,
            detail="Error interno del servidor"
        )