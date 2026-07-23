from fastapi import APIRouter

from .schemas import ChatResponse, ChatSelectRequest
from . import service

router = APIRouter(prefix="/chatbot", tags=["chatbot"])


@router.get("/start", response_model=ChatResponse)
async def start_conversation():
    """
    Inicia la conversación. El frontend llama esto una vez al abrir el chat
    y muestra el mensaje + botones del nodo raíz.
    """
    node = await service.get_node("root")
    return ChatResponse(node=node)


@router.post("/select", response_model=ChatResponse)
async def select_option(payload: ChatSelectRequest):
    """
    El usuario presionó un botón. El frontend manda el `next_node_id`
    de la opción elegida, y aquí devolvemos el siguiente nodo
    (mensaje + nuevos botones).
    """
    node = await service.get_node(payload.node_id)
    return ChatResponse(node=node)