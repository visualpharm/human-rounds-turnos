"""wa_link.py — the code-less wa.me link to the installation's WhatsApp line.

One builder for the two places that draw the switch to WhatsApp before anyone has written: the chat panel
(`modules.chat.chat_api._handoff_abierto`) and the header button (`ai.ai_health_router`, which rides on
`/api/ai-status`). It lives in `core` so the `ai` package never imports the `chat` module that sits above it.
"""

from urllib.parse import quote

OPENING_TEXT = "Hola, vengo del chat de la web."


def open_link(numero):
    """{"numero","link"} for the configured number, or None when the installation has no WhatsApp line."""
    if not numero:
        return None
    return {"numero": numero, "link": f"https://wa.me/{numero}?text={quote(OPENING_TEXT)}"}
