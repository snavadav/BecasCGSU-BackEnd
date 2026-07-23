"""
Interfaz base para proveedores de IA.

Esto NO está conectado todavía a ninguna API. Es solo el "contrato" que
cualquier proveedor de IA (Claude, OpenAI, etc.) deberá cumplir cuando
lo agreguen a futuro. Así, el resto del código (por ejemplo el chatbot)
puede usar `AIProvider` sin importar qué API haya detrás.

CÓMO SE USARÁ A FUTURO (ejemplo, no funcional aún):

    from ai.base import get_ai_provider

    provider = get_ai_provider()
    respuesta = await provider.generate_reply(
        user_message="¿Qué becas hay para ingeniería?",
        context={"becas_activas": [...]}
    )
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class AIProvider(ABC):
    """Contrato que debe cumplir cualquier proveedor de IA."""

    @abstractmethod
    async def generate_reply(
        self,
        user_message: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Genera una respuesta en lenguaje natural dado el mensaje del
        usuario y contexto adicional (ej. becas activas, historial, etc.)
        """
        raise NotImplementedError


class NotConfiguredAIProvider(AIProvider):
    """
    Proveedor "placeholder" que se usa mientras no se conecte una IA real.
    Lanza un error claro si algo intenta usarlo antes de tiempo.
    """

    async def generate_reply(
        self,
        user_message: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> str:
        raise NotImplementedError(
            "Todavía no hay un proveedor de IA configurado. "
            "Implementa una subclase de AIProvider (ej. ClaudeProvider, "
            "OpenAIProvider) y actualiza get_ai_provider() en ai/base.py."
        )


# --- FACTORY ---
# Cuando conecten una IA real, aquí es donde se decide cuál usar
# (por ejemplo leyendo una variable de entorno AI_PROVIDER=claude|openai).

def get_ai_provider() -> AIProvider:
    """
    Devuelve la instancia del proveedor de IA configurado.
    Por ahora siempre devuelve el placeholder.

    Ejemplo de cómo se vería a futuro:

        import os
        provider_name = os.getenv("AI_PROVIDER", "none")

        if provider_name == "claude":
            from ai.claude_provider import ClaudeProvider
            return ClaudeProvider()

        if provider_name == "openai":
            from ai.openai_provider import OpenAIProvider
            return OpenAIProvider()

        return NotConfiguredAIProvider()
    """
    return NotConfiguredAIProvider()