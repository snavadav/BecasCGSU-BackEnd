from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from core.database import supabase
import re
from repositories.scholarships_repository import create_beca

class BecaCreate(BaseModel):
    nombre: str
    categoria: Optional[str] = None
    centros_universitarios: Optional[str] = None
    descripcion: Optional[str] = None
    publico_objetivo: Optional[str] = None
    requisitos: Optional[str] = None
    periodicidad: Optional[str] = None
    tipo_apoyo: Optional[str] = None
    contacto: Optional[str] = None
    enlace: Optional[str] = None

router = APIRouter()

@router.post("/scholarships", status_code=201)
def add_scholarship(beca: BecaCreate):
    try:
        data_dict = beca.model_dump()
        result = create_beca(data_dict)
        if result:
            return result[0]
        return {"message": "Beca guardada exitosamente"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al guardar la beca: {str(e)}")

def sanitize_search_term(search_term: str) -> str:
    if not search_term:
        return ""
    sanitized = search_term.replace('\\', '\\\\')
    sanitized = sanitized.replace('%', '\\%')
    sanitized = sanitized.replace('_', '\\_')
    sanitized = sanitized.replace('\x00', '')
    max_length = 100
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length]
    return sanitized.strip()

@router.get(path="/scholarships")
async def get_scholarships(
    status: Optional[str] = Query(None, description="Filter by status"),
    search: Optional[str] = Query(None, description="Search in nombre and descripcion"),
    limit: Optional[int] = Query(100, ge=1, le=1000, description="Max results"),
    offset: Optional[int] = Query(0, ge=0, description="Pagination offset")
) -> dict:
    if not supabase:
        raise HTTPException(status_code=503, detail="Servicio de base de datos no disponible")
    try:
        query = supabase.table('becas').select('*', count='exact')
        if search:
            sanitized_search = sanitize_search_term(search)
            if sanitized_search:
                query = query.or_(f'nombre.ilike.%{sanitized_search}%,descripcion.ilike.%{sanitized_search}%')
        query = query.range(offset, offset + limit - 1)
        response = query.execute()
        return {
            "status": "success",
            "data": response.data,
            "count": len(response.data),
            "total": response.count,
            "limit": limit,
            "offset": offset
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error interno al obtener becas: {str(e)}")

@router.get(path="/scholarship-types")
async def get_scholarship_types() -> dict:
    return {"status": "success", "data": []}

@router.get(path="/university-centers")
async def get_university_centers() -> dict:
    return {"status": "success", "data": []}