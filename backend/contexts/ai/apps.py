from django.apps import AppConfig


class AiConfig(AppConfig):
    """The AI assistant (S1.11, FR-AI-01..03; ADR-0015, ADR-0045): scoped read tools, answers with sources, usage
    metering and caps, off until an Owner turns it on."""

    name = "contexts.ai"
    label = "ai"
    verbose_name = "AI"

    def ready(self) -> None:
        from . import jobs  # noqa: F401 - the retention job
