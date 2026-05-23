"""SessionKey — 6-field composite session identifier.

Authoritative definition from docs/design/概要设计/关于session_key的模型.md §1.
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal


@dataclass(frozen=True)
class SessionKey:
    """Six-field composite key uniquely identifying a session.

    Fields:
        adapter_name: Platform adapter name ("telegram", "discord").
        room_id: Chat/room ID. For direct chats this equals user_id.
        sub_room: Sub-room identifier (Telegram topic_id, Discord channel_id).
        user_id: Sender user ID. None for group chats.
        role_id: Bot role from L6 config, e.g. "work_assistant".
        type: Session type — determines semantics of other fields.
    """

    adapter_name: str
    room_id: str
    sub_room: str | None
    user_id: str | None
    role_id: str
    type: Literal["direct", "group", "topic", "channel"]

    def to_path(self) -> PurePosixPath:
        """Serialize to a safe filesystem path component.

        Encoding rules:
        - Each field is URL-encoded via urllib.parse.quote(safe='')
        - None fields encode as '_'
        - Fields joined by '/'

        Example:
            SessionKey("telegram", "-100123", None, None, "work", "group")
            → PurePosixPath("telegram/-100123/_/_/work/group")
        """
        parts: list[str] = []
        for value in (
            self.adapter_name,
            self.room_id,
            self.sub_room,
            self.user_id,
            self.role_id,
            self.type,
        ):
            if value is None:
                parts.append("_")
            else:
                parts.append(urllib.parse.quote(str(value), safe=""))
        return PurePosixPath("/".join(parts))

    def to_key(self) -> str:
        """Serialize to a flat dictionary key string.

        Same encoding as to_path() but uses ':' as separator.
        Used for L0 _session_roots index and message queue routing.

        Example:
            SessionKey("telegram", "-100123", None, None, "work", "group")
            → "telegram:-100123:_:_:work:group"
        """
        parts: list[str] = []
        for value in (
            self.adapter_name,
            self.room_id,
            self.sub_room,
            self.user_id,
            self.role_id,
            self.type,
        ):
            if value is None:
                parts.append("_")
            else:
                parts.append(urllib.parse.quote(str(value), safe=""))
        return ":".join(parts)

    def __repr__(self) -> str:
        return f"SessionKey({self.to_key()})"
