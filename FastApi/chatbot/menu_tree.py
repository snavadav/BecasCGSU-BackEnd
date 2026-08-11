"""
Contenido estático del chatbot.

IMPORTANTE: Edita los valores de este archivo con la información real
de tu universidad (contacto de asesores, requisitos generales, etc.).
Más adelante esto se puede mover a la base de datos si prefieren
administrarlo sin tocar código.
"""

# --- Datos de contacto de asesores (EDITAR CON INFO REAL) ---
ADVISOR_CONTACT = { 
    "email": "becas@udg.mx",
    "phone": "+33 3134-2222 ext. 12345",
    "office_hours": "Lunes a viernes, 8:00 a 18:00 hrs",
    "location": "Oficina de Becas, Av. Juárez No. 976, Col. Centro, Guadalajara, Jal.",
}

# --- Requisitos generales aplicables a la mayoría de las becas ---
GENERAL_REQUIREMENTS = [
    "Ser estudiante activo con inscripción vigente",
    "Promedio mínimo según el tipo de beca (consulta cada convocatoria)",
    "Identificación oficial vigente",
    "Comprobante de domicilio",
    "CURP",
    "Historial académico o kardex actualizado",
]

WELCOME_MESSAGE = (
    "¡Hola! 👋 Soy el asistente virtual de becas. "
    "¿En qué puedo ayudarte hoy?"
)

REQUIREMENTS_MESSAGE = (
    "Estos son los requisitos generales que suelen pedirse para aplicar "
    "a una beca. Ten en cuenta que cada convocatoria puede tener "
    "requisitos adicionales específicos:\n\n"
    + "\n".join(f"• {r}" for r in GENERAL_REQUIREMENTS)
    + "\n\nPara ver los requisitos específicos de una beca en particular, "
    "consulta la sección 'Información sobre becas'."
)

CONTACT_MESSAGE = (
    "Puedes ponerte en contacto con un asesor de becas por estos medios:\n\n"
    f"📧 Correo: {ADVISOR_CONTACT['email']}\n"
    f"📞 Teléfono: {ADVISOR_CONTACT['phone']}\n"
    f"🕐 Horario: {ADVISOR_CONTACT['office_hours']}\n"
    f"📍 Ubicación: {ADVISOR_CONTACT['location']}"
)

NO_ACTIVE_SCHOLARSHIPS_MESSAGE = (
    "En este momento no hay becas activas disponibles. "
    "Te invito a volver a consultar más adelante, o contactar a un "
    "asesor si tienes dudas."
)

CHOOSING_HELP_MESSAGE = (
    "Para encontrar una beca adecuada, revisa tres puntos: el público objetivo, "
    "los requisitos y la fecha límite. Puedo mostrarte las convocatorias activas "
    "o guiarte según el tipo de apoyo que buscas."
)

FREE_TEXT_FALLBACK_MESSAGE = (
    "Puedo ayudarte con becas activas, requisitos, fechas de cierre, tipos de apoyo "
    "y contacto con asesores. Prueba escribir, por ejemplo: “¿qué documentos necesito?” "
    "o “quiero apoyo alimentario”."
)
