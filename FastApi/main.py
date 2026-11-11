import logging

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr, Field

from core import config
from core.database import new_auth_client, supabase, supabase_admin
from core.rate_limit import RateLimiter, client_ip
from core.security import security_scheme
from routers import scholarships
from routers import admin
from chatbot.router import router as chatbot_router
from routers import analytics

logger = logging.getLogger(__name__)

app = FastAPI(
    title="API de Becas CGSU",
    description="API backend para gestión de becas y autenticación.",
    version="1.1.0",
    docs_url="/docs" if config.ENABLE_DOCS else None,
    redoc_url="/redoc" if config.ENABLE_DOCS else None,
    openapi_url="/openapi.json" if config.ENABLE_DOCS else None,
)

# El frontend autentica con el header Authorization (no con cookies), por lo que
# no se necesitan credenciales CORS. Los orígenes se configuran con CORS_ORIGINS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)

_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if not request.url.path.startswith(_DOCS_PATHS):
        # La API solo devuelve JSON; Swagger UI necesita scripts de un CDN.
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        response.headers.setdefault("Cache-Control", "no-store")
    return response


app.include_router(analytics.router)
app.include_router(chatbot_router)
app.include_router(scholarships.router)
app.include_router(admin.router)
# Nota: repositories/scholarships_repository.py definía rutas duplicadas de
# /scholarships que quedaban ocultas por routers/scholarships.py; ya no se monta.

login_ip_limiter = RateLimiter(config.LOGIN_MAX_ATTEMPTS * 4, config.LOGIN_WINDOW_SECONDS)
login_account_limiter = RateLimiter(config.LOGIN_MAX_ATTEMPTS, config.LOGIN_WINDOW_SECONDS)
register_limiter = RateLimiter(config.REGISTER_MAX_ATTEMPTS, config.REGISTER_WINDOW_SECONDS)


class UserCredentials(BaseModel):
    """
    Modelo para recibir email y password. El email no se valida como EmailStr:
    la pantalla de login pide "Código" y cualquier valor inválido debe recibir
    el mismo 401 genérico (un 422 con detalle rompe la UI y da pistas).
    """
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class RegisterCredentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


@app.get(path= "/")
def read_root():
    return {
        "status": "online",
        "message": "Bienvenido a la API de Becas CGSU."
    }

@app.post(path= "/register")
async def register_user(credentials: RegisterCredentials, request: Request):
    """
    Registra un usuario nuevo en Supabase Auth (siempre con rol student).
    """
    register_limiter.hit(client_ip(request))
    auth_client = new_auth_client()
    if not auth_client:
        raise HTTPException(status_code=503, detail="Servicio no disponible")

    try:
        await run_in_threadpool(lambda: auth_client.auth.sign_up({
            "email": credentials.email,
            "password": credentials.password
        }))
    except Exception:
        logger.exception("Error en el registro")
        raise HTTPException(status_code=400, detail="No se pudo completar el registro")

    # Respuesta idéntica exista o no la cuenta, para no permitir enumerar correos.
    return {
        "status": "success",
        "message": "Si los datos son válidos, recibirás un correo para confirmar tu cuenta.",
    }


@app.post(path= "/login")
async def login_user(credentials: UserCredentials, request: Request):
    """
    Inicia sesión y devuelve el token de acceso.
    """
    account_key = credentials.email.lower()
    login_ip_limiter.hit(client_ip(request))
    login_account_limiter.hit(account_key)

    auth_client = new_auth_client()
    if not auth_client:
        raise HTTPException(status_code=503, detail="Servicio no disponible")

    try:
        response = await run_in_threadpool(lambda: auth_client.auth.sign_in_with_password({
            "email": credentials.email,
            "password": credentials.password
        }))
        session = response.session
    except Exception:
        session = None

    if not session:
        # Mensaje único: no revela si el correo existe o si falta confirmarlo.
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos")

    login_account_limiter.reset(account_key)
    # Solo lo que el frontend necesita; el refresh_token no sale del backend.
    return {
        "access_token": session.access_token,
        "token_type": session.token_type,
        "expires_in": session.expires_in,
        "expires_at": session.expires_at,
    }


@app.post(path="/logout")
async def logout_user(credentials: HTTPAuthorizationCredentials = Depends(security_scheme)):
    """Revoca la sesión en Supabase para que el token deje de ser aceptado."""
    if not supabase_admin:
        raise HTTPException(status_code=503, detail="Servicio no disponible")
    try:
        await run_in_threadpool(
            lambda: supabase_admin.auth.admin.sign_out(credentials.credentials, "local")
        )
    except Exception:
        # Token ya inválido o expirado: el resultado es el mismo para el cliente.
        logger.info("Logout con token inválido o expirado")
    return {"status": "success"}
