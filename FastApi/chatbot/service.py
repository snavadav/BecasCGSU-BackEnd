import logging
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool

from core.database import supabase
from .schemas import ChatNode, ChatOption
from . import menu_tree

logger = logging.getLogger(__name__)

# Prefijo para nodos dinámicos de detalle de una beca, ej. "beca_detail:<uuid>"
BECA_DETAIL_PREFIX = "beca_detail:"

# Cuántas becas activas mostrar como máximo en el menú (para no saturar el chat)
MAX_SCHOLARSHIPS_IN_MENU = 8


# --- NODOS ESTÁTICOS (no dependen de la base de datos) ---

def _node_root() -> ChatNode:
    return ChatNode(
        id="root",
        message=menu_tree.WELCOME_MESSAGE,
        options=[
            ChatOption(label="🎓 Información sobre becas", next_node_id="becas_info"),
            ChatOption(label="📋 Requisitos y documentación", next_node_id="requisitos"),
            ChatOption(label="🔍 Estado de mi solicitud", next_node_id="estado_solicitud"),
            ChatOption(label="🧑‍💼 Contacto con asesores", next_node_id="contacto_asesores"),
        ],
    )


def _node_requisitos() -> ChatNode:
    return ChatNode(
        id="requisitos",
        message=menu_tree.REQUIREMENTS_MESSAGE,
        options=[
            ChatOption(label="🎓 Ver becas disponibles", next_node_id="becas_info"),
            ChatOption(label="⬅️ Volver al menú principal", next_node_id="root"),
        ],
    )


def _node_estado_solicitud() -> ChatNode:
    return ChatNode(
        id="estado_solicitud",
        message=menu_tree.APPLICATION_STATUS_MESSAGE,
        options=[
            ChatOption(label="🧑‍💼 Contactar a un asesor", next_node_id="contacto_asesores"),
            ChatOption(label="⬅️ Volver al menú principal", next_node_id="root"),
        ],
    )


def _node_contacto_asesores() -> ChatNode:
    return ChatNode(
        id="contacto_asesores",
        message=menu_tree.CONTACT_MESSAGE,
        options=[
            ChatOption(label="⬅️ Volver al menú principal", next_node_id="root"),
        ],
        is_final=True,
    )


# --- NODOS DINÁMICOS (consultan la base de datos de becas real) ---

async def _fetch_active_scholarships() -> list:
    """Consulta hasta MAX_SCHOLARSHIPS_IN_MENU becas activas."""
    if not supabase:
        raise HTTPException(status_code=503, detail="Servicio de base de datos no disponible")

    try:
        response = await run_in_threadpool(
            lambda: supabase.table('scholarships')
                .select('id, title, description, application_end_date')
                .eq('status', 'active')
                .limit(MAX_SCHOLARSHIPS_IN_MENU)
                .execute()
        )
        return response.data or []
    except Exception:
        logger.exception("Error al consultar becas activas para el chatbot")
        raise HTTPException(status_code=500, detail="Error interno al consultar becas")


async def _fetch_scholarship_detail(scholarship_id: str) -> dict:
    if not supabase:
        raise HTTPException(status_code=503, detail="Servicio de base de datos no disponible")

    try:
        response = await run_in_threadpool(
            lambda: supabase.table('scholarships')
                .select('*')
                .eq('id', scholarship_id)
                .single()
                .execute()
        )
        return response.data
    except Exception:
        logger.exception("Error al consultar detalle de beca para el chatbot")
        raise HTTPException(status_code=500, detail="Error interno al consultar la beca")


async def _node_becas_info() -> ChatNode:
    scholarships = await _fetch_active_scholarships()

    if not scholarships:
        return ChatNode(
            id="becas_info",
            message=menu_tree.NO_ACTIVE_SCHOLARSHIPS_MESSAGE,
            options=[
                ChatOption(label="🧑‍💼 Contactar a un asesor", next_node_id="contacto_asesores"),
                ChatOption(label="⬅️ Volver al menú principal", next_node_id="root"),
            ],
        )

    options = [
        ChatOption(
            label=s["title"],
            next_node_id=f"{BECA_DETAIL_PREFIX}{s['id']}",
        )
        for s in scholarships
    ]
    options.append(ChatOption(label="⬅️ Volver al menú principal", next_node_id="root"))

    return ChatNode(
        id="becas_info",
        message=f"Encontré {len(scholarships)} beca(s) activa(s). Selecciona una para ver más detalles:",
        options=options,
    )


async def _node_beca_detail(scholarship_id: str) -> ChatNode:
    beca = await _fetch_scholarship_detail(scholarship_id)

    if not beca:
        raise HTTPException(status_code=404, detail="Beca no encontrada")

    requirements = beca.get("requirements") or []
    requirements_text = (
        "\n".join(f"• {r}" for r in requirements)
        if requirements else "Consulta con un asesor para más detalles."
    )

    message = (
        f"📌 {beca['title']}\n\n"
        f"{beca.get('description', '')}\n\n"
        f"📅 Fecha límite: {beca.get('application_end_date', 'No especificada')}\n\n"
        f"Requisitos específicos:\n{requirements_text}"
    )

    return ChatNode(
        id=f"{BECA_DETAIL_PREFIX}{scholarship_id}",
        message=message,
        options=[
            ChatOption(label="⬅️ Ver otras becas", next_node_id="becas_info"),
            ChatOption(label="🏠 Menú principal", next_node_id="root"),
        ],
        is_final=True,
    )


# --- DISPATCHER PRINCIPAL ---

async def get_node(node_id: str) -> ChatNode:
    """
    Punto de entrada único: dado un node_id, devuelve el ChatNode
    correspondiente (estático o consultado dinámicamente).
    """
    if node_id == "root":
        return _node_root()

    if node_id == "requisitos":
        return _node_requisitos()

    if node_id == "estado_solicitud":
        return _node_estado_solicitud()

    if node_id == "contacto_asesores":
        return _node_contacto_asesores()

    if node_id == "becas_info":
        return await _node_becas_info()

    if node_id.startswith(BECA_DETAIL_PREFIX):
        scholarship_id = node_id[len(BECA_DETAIL_PREFIX):]
        return await _node_beca_detail(scholarship_id)

    raise HTTPException(status_code=404, detail=f"Nodo de conversación '{node_id}' no existe")