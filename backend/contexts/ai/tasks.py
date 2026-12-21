"""Celery discovers tasks only in each app's ``tasks`` module: the assistant's job lives beside the code it runs."""

from .application.assistant import answer_question

__all__ = ["answer_question"]
