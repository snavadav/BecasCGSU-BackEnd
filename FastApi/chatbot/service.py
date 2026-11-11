import logging
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool

from core.database import supabase
from core.validators import is_uuid
from .schemas import ChatNode, ChatOption
from . import menu_tree

logger = logging.getLogger(__name__)

# Prefijo para nodos dinámicos de detalle de una beca, ej. "beca_detail:<uuid>"
BECA_DETAIL_PREFIX = "beca_detail:"

# Cuántas becas activas mostrar como máximo en el menú (para no saturar el chat)
MAX_SCHOLARSHIPS_IN_MENU = 8


# --- NODOS ESTÁTICOS (no dependen de la base de datos) ---

def _node_root(page_path: str | None = None) -> ChatNode:
    page_messages = {
        "/becas": "Veo que estás revisando las becas disponibles. Puedo ayudarte a comparar opciones o consultar sus requisitos.",
        "/contacto": "¿Necesitas orientación antes de contactar al área de becas? Puedo resolver dudas frecuentes o mostrarte convocatorias activas.",
    }
    contextual_message = page_messages.get(page_path, menu_tree.WELCOME_MESSAGE)
    return ChatNode(
        id="root",
        message=f"{contextual_message}\n\n¿Qué te gustaría hacer?",
        options=[
            ChatOption(label="🎓 Explorar becas activas", next_node_id="becas_info"),
            ChatOption(label="✨ Ayúdame a elegir una beca", next_node_id="elegir_beca"),
            ChatOption(label="📋 Requisitos y documentación", next_node_id="requisitos"),
            ChatOption(label="🧑‍💼 Contacto con asesores", next_node_id="contacto_asesores"),
        ],
    )


def _node_requisitos() -> ChatNode:
    return ChatNode(
        id="requisitos",
        message=menu_tree.REQUIREMENTS_MESSAGE,
        options=[
            ChatOption(label="🎓 Ver becas activas", next_node_id="becas_info"),
            ChatOption(label="✨ Ayúdame a elegir", next_node_id="elegir_beca"),
            ChatOption(label="⬅️ Volver al menú principal", next_node_id="root"),
        ],
    )


def _node_elegir_beca() -> ChatNode:
    return ChatNode(
        id="elegir_beca",
        message=menu_tree.CHOOSING_HELP_MESSAGE,
        options=[
            ChatOption(label="💰 Busco apoyo económico", next_node_id="becas_monetarias"),
            ChatOption(label="🍽️ Busco apoyo alimentario", next_node_id="becas_alimentarias"),
            ChatOption(label="🎓 Ver todas las becas", next_node_id="becas_info"),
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
                .select('id, title, description, application_start_date, application_end_date, support_type')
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
                .not_.in_('status', ['draft', 'archived'])
                .limit(1)
                .execute()
        )
        return response.data[0] if response.data else None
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


async def _node_becas_by_support(support_type: str, label: str) -> ChatNode:
    scholarships = await _fetch_active_scholarships()
    matching = [
        scholarship for scholarship in scholarships
        if (scholarship.get("support_type") or "").lower() == support_type.lower()
    ]

    if not matching:
        return ChatNode(
            id=f"becas_{support_type.lower()}",
            message=f"Por ahora no encontré becas activas de apoyo {label.lower()}. Puedes revisar todas las convocatorias o consultar a un asesor.",
            options=[
                ChatOption(label="🎓 Ver todas las becas", next_node_id="becas_info"),
                ChatOption(label="🧑‍💼 Contactar a un asesor", next_node_id="contacto_asesores"),
                ChatOption(label="⬅️ Volver al menú principal", next_node_id="root"),
            ],
        )

    return ChatNode(
        id=f"becas_{support_type.lower()}",
        message=f"Encontré {len(matching)} beca(s) con apoyo {label.lower()}. Elige una para conocer los detalles:",
        options=[
            ChatOption(label=scholarship["title"], next_node_id=f"{BECA_DETAIL_PREFIX}{scholarship['id']}")
            for scholarship in matching
        ] + [ChatOption(label="⬅️ Ver todas las becas", next_node_id="becas_info")],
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
        f"💡 Tipo de apoyo: {beca.get('support_type') or 'No especificado'}\n"
        f"💰 Monto: {beca.get('monto') if beca.get('monto') is not None else 'No especificado'}\n"
        f"📅 Fecha límite: {beca.get('application_end_date', 'No especificada')}\n\n"
        f"Requisitos específicos:\n{requirements_text}"
    )

    if beca.get("contact"):
        message += f"\n\n📩 Contacto: {beca['contact']}"
    if beca.get("url"):
        message += f"\n🔗 Más información: {beca['url']}"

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

async def get_node(node_id: str, page_path: str | None = None) -> ChatNode:
    """
    Punto de entrada único: dado un node_id, devuelve el ChatNode
    correspondiente (estático o consultado dinámicamente).
    """
    if node_id == "root":
        return _node_root(page_path)

    if node_id == "requisitos":
        return _node_requisitos()

    if node_id == "elegir_beca":
        return _node_elegir_beca()

    if node_id == "contacto_asesores":
        return _node_contacto_asesores()

    if node_id == "becas_info":
        return await _node_becas_info()

    if node_id == "becas_monetarias":
        return await _node_becas_by_support("Monetaria", "monetario")

    if node_id == "becas_alimentarias":
        return await _node_becas_by_support("Alimentaria", "alimentario")

    if node_id.startswith(BECA_DETAIL_PREFIX):
        scholarship_id = node_id[len(BECA_DETAIL_PREFIX):]
        if not is_uuid(scholarship_id):
            raise HTTPException(status_code=404, detail="Beca no encontrada")
        return await _node_beca_detail(scholarship_id)

    raise HTTPException(status_code=404, detail="Nodo de conversación no existe")


async def get_message_response(message: str, page_path: str | None = None) -> ChatNode:
    """Clasificación simple de intenciones para que el texto libre sea útil."""
    normalized = message.strip().lower()

    if any(word in normalized for word in ("hola", "buenas", "inicio", "menu", "menú")):
        return _node_root(page_path)
    if any(word in normalized for word in ("requisito", "documento", "papel", "curp", "kardex")):
        return _node_requisitos()
    if any(word in normalized for word in ("aliment", "comida")):
        return await _node_becas_by_support("Alimentaria", "alimentario")
    if any(word in normalized for word in ("monto", "dinero", "económ", "econom")):
        return await _node_becas_by_support("Monetaria", "monetario")
    if any(word in normalized for word in ("beca", "fecha", "cierre", "convocatoria", "disponible")):
        return await _node_becas_info()
    if any(word in normalized for word in ("contacto", "asesor", "correo", "teléfono", "telefono")):
        return _node_contacto_asesores()

    return ChatNode(
        id="texto_libre",
        message=menu_tree.FREE_TEXT_FALLBACK_MESSAGE,
        options=_node_root(page_path).options,
    )
