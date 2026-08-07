from fastapi import HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from core.database import supabase_admin
import logging

# Se crea una sola vez cuando se carga el módulo
logger = logging.getLogger(__name__)

# Esquema de seguridad Bearer: hace que Swagger muestre el botón "Authorize"
# y extrae/valida el header Authorization automáticamente
security_scheme = HTTPBearer()


async def get_current_user_profile(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme)
):
    """
    Valida el token JWT enviado en el encabezado Authorization
    y devuelve el perfil del usuario desde Supabase.
    """

    try:
        # HTTPBearer ya quitó el prefijo "Bearer "; esto es el token limpio
        token = credentials.credentials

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

        if not profile_response.data.get("is_active", True):
            raise HTTPException(
                status_code=403,
                detail="Tu cuenta ha sido desactivada. Contacta a un administrador.",
            )

        return profile_response.data

    # Si ya es un HTTPException, simplemente lo volvemos a lanzar
    except HTTPException:
        raise

    # Cualquier otro error inesperado
    except Exception:
        logger.exception("Error al obtener el perfil del usuario")

        raise HTTPException(
            status_code=401,
            detail="Token inválido o expirado"
        )
