"""Alert channels: Matrix (preferred), ntfy, or log only."""
from __future__ import annotations

import logging
import os
import uuid
from urllib.parse import quote

import requests

log = logging.getLogger(__name__)


def send(title: str, body: str) -> None:
    sent = False
    hs, token, room = (os.environ.get(k) for k in ("MATRIX_HOMESERVER", "MATRIX_TOKEN", "MATRIX_ROOM_ID"))
    if hs and token and room:
        try:
            url = (
                f"{hs.rstrip('/')}/_matrix/client/v3/rooms/{quote(room, safe='')}"
                f"/send/m.room.message/{uuid.uuid4().hex}"
            )
            r = requests.put(
                url,
                headers={"Authorization": f"Bearer {token}"},
                json={"msgtype": "m.text", "body": f"{title}\n\n{body}"},
                timeout=20,
            )
            r.raise_for_status()
            sent = True
        except Exception as e:  # noqa: BLE001
            log.error("Matrix send failed: %s", e)

    ntfy = os.environ.get("NTFY_URL")  # e.g. https://ntfy.sh/my-secret-topic
    if ntfy:
        try:
            requests.post(ntfy, data=body.encode(), headers={"Title": title}, timeout=20).raise_for_status()
            sent = True
        except Exception as e:  # noqa: BLE001
            log.error("ntfy send failed: %s", e)

    if not sent:
        log.warning("ALERT (no channel configured or all failed): %s | %s", title, body)
