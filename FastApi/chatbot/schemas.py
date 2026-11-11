from pydantic import BaseModel, Field
from typing import List, Optional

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


class ChatOption(BaseModel):
    """Una opción de botón que el usuario puede presionar."""
    label: str          # Texto del botón, ej. "Ver becas activas"
    next_node_id: str   # A qué nodo lleva si se presiona, ej. "becas_info"


class ChatNode(BaseModel):
    """
    Un 'paso' del árbol de decisión: un mensaje del bot + las opciones
    que el usuario puede elegir a continuación.
    """
    id: str
    message: str
    options: List[ChatOption] = []
    # Si es True, el frontend sabe que no hay más opciones (fin de una rama)
    is_final: bool = False


class ChatSelectRequest(BaseModel):
    """Lo que manda el frontend cuando el usuario presiona un botón."""
    node_id: str = Field(min_length=1, max_length=100)
    page_path: Optional[str] = Field(default=None, max_length=200)


class ChatMessageRequest(BaseModel):
    """Mensaje escrito por el usuario y el contexto de la página actual."""
    message: str = Field(min_length=1, max_length=1000)
    page_path: Optional[str] = Field(default=None, max_length=200)


class ChatResponse(BaseModel):
    """Respuesta estándar de cualquier endpoint del chatbot."""
    status: str = "success"
    node: ChatNode
