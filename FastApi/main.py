from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.database import supabase
from routers import scholarships
from routers import admin
from repositories import scholarships_repository
from chatbot.router import router as chatbot_router
from routers import analytics


app = FastAPI(
    title="API de Becas CGSU",
    description="API backend para gestión de becas y autenticación.",
    version="1.1.0"
)
app.include_router(analytics.router)
app.include_router(chatbot_router)

origins = [
    "http://localhost",
    "http://localhost:3000",
    "http://localhost:5173",
    "https://becascgsuback.vercel.app", 
]

from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # tu URL de Vite en dev
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(scholarships.router)

app.include_router(admin.router)
app.include_router(scholarships_repository.router)



class UserCredentials(BaseModel):
    """Modelo para recibir email y password"""
    email: str
    password: str


@app.get(path= "/")
def read_root():
    return {
        "status": "online", 
        "message": "Bienvenido a la API de Becas CGSU. Visita /docs para ver la documentación y probar los endpoints."
    }

@app.post(path= "/register")
async def register_user(credentials: UserCredentials):
    """
    Registra un usuario nuevo en Supabase Auth.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Base de datos no disponible (Revisa variables de entorno)")

    try:
      
        response = supabase.auth.sign_up({
            "email": credentials.email,
            "password": credentials.password
        })

        
        if response.user is None and response.session is None:
             raise HTTPException(status_code=400, detail="No se pudo registrar. Es posible que el usuario ya exista.")
        
        return {
            "status": "success", 
            "message": "Usuario registrado correctamente", 
            "user_id": response.user.id # type: ignore
        }

    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error en el registro: {str(e)}")


@app.post(path= "/login")
async def login_user(credentials: UserCredentials):
    """
    Inicia sesión y devuelve el token de acceso (session).
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Base de datos no disponible")

    try:
       
        response = supabase.auth.sign_in_with_password({
            "email": credentials.email,
            "password": credentials.password
        })

        if not response.session:
            raise HTTPException(status_code=401, detail="Credenciales inválidas (Email o contraseña incorrectos)")
            
        return response.session

    except Exception as e:
       
        raise HTTPException(status_code=401, detail=f"Error al iniciar sesión: {str(e)}")