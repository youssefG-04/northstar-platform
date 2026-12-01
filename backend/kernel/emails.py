"""Templated, bilingual e-mail (BACKEND_ARCHITECTURE §9; DESIGN_SYSTEM §10).

A template is four files under templates/email/, for lang in {en, ar}:
<name>.<lang>.subject.txt, <name>.<lang>.txt, <name>.<lang>.body.html, and <name>.<lang>.html (the layout wrapper).
language="both" sends one message in both languages (when the recipient's language is unknown, e.g. invitations).
Arabic HTML is rendered with dir="rtl".
"""

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

Language = Literal["en", "ar", "both"]


def _render(name: str, language: str, context: Mapping[str, Any]) -> tuple[str, str, str]:
    """Subject and text are plain templates; the HTML body (<name>.<lang>.body.html, auto-escaped) is wrapped in
    the shared layout by <name>.<lang>.html."""
    base = f"email/{name}.{language}"
    values = dict(context)
    subject = render_to_string(f"{base}.subject.txt", values).strip().replace("\n", " ")
    values["body_template"] = f"{base}.body.html"  # included by the layout, auto-escaped like every template
    return subject, render_to_string(f"{base}.txt", values), render_to_string(f"{base}.html", values)


def send_templated(to: Sequence[str], name: str, context: Mapping[str, Any], language: Language) -> None:
    if language == "both":
        en, ar = _render(name, "en", context), _render(name, "ar", context)
        subject = f"{en[0]} | {ar[0]}"
        text = f"{en[1]}\n\n----\n\n{ar[1]}"
        html = f'<div lang="en" dir="ltr">{en[2]}</div><hr><div lang="ar" dir="rtl">{ar[2]}</div>'
    else:
        subject, text, html = _render(name, language, context)
    message = EmailMultiAlternatives(subject=subject, body=text, to=list(to))
    message.attach_alternative(html, "text/html")
    message.send()
