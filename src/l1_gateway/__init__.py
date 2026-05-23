"""L1 — Multi-Channel Gateway.

Platform adapters (Telegram, Discord), message normalization, SessionKey construction.
v1: Stubbed adapters — no real SDK integration.
"""

from .adapter import BaseAdapter, TelegramAdapter, DiscordAdapter

__all__ = ["BaseAdapter", "TelegramAdapter", "DiscordAdapter"]
