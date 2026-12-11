"""Per-test memory of the WhatsApp message ids already received (`whatsapp_chat._marcar_vistos`).

A repeat inside one test is deduplicated as in production, and no test sees the ids that another test's
fixtures used. The table `whatsapp_seen` itself is tested in test_whatsapp_webhook_job.py.
"""
from unittest.mock import patch


def isolate(case):
    from app.modules.chat import whatsapp_chat
    seen = set()

    def mark(ids):
        new = {i for i in ids if i and i not in seen}
        seen.update(new)
        return new

    case.enterContext(patch.object(whatsapp_chat, "_marcar_vistos", side_effect=mark))
