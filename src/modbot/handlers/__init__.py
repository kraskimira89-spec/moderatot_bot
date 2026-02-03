"""Обработчики событий бота."""
from modbot.handlers.consent import consent_router
from modbot.handlers.moderator import private_router, router as moderator_router

__all__ = ["consent_router", "moderator_router", "private_router"]
