from django.apps import AppConfig


class OnboardingConfig(AppConfig):
    """The onboarding wizard and template packs (S1.12 part 4; S-02, workflow 2.5). It reaches other contexts only
    through their application layers and nothing depends on it."""

    name = "contexts.onboarding"
    label = "onboarding"
    verbose_name = "Onboarding"
