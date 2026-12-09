"""Tesseract, the open-source text reader, run on this server (S1.11 part 3). Free; nothing leaves the server.

It reads a receipt's text when no model does. The backend image installs it with its Arabic and English data
(backend/Dockerfile); `NS_AI_OCR_COMMAND` names the program, and empty turns it off. The picture goes in on stdin, so
nothing is written to disk. A missing program, a failure or a timeout gives no text: the person types the fields.
"""

import logging
import shutil
import subprocess

from django.conf import settings

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 30
LANGUAGES = "ara+eng"


def available() -> bool:
    command = settings.NS_AI_OCR_COMMAND
    return bool(command) and shutil.which(command) is not None


def read_text(data: bytes) -> str:
    command = settings.NS_AI_OCR_COMMAND
    program = shutil.which(command) if command else None
    if program is None:
        return ""
    try:
        done = subprocess.run(  # noqa: S603 (a fixed program and fixed arguments; the picture is on stdin)
            [program, "stdin", "stdout", "-l", LANGUAGES, "--psm", "4"],
            input=data,
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("ai.ocr failed: %s", type(exc).__name__)
        return ""
    if done.returncode != 0:
        log.warning("ai.ocr failed: exit %s", done.returncode)
        return ""
    return done.stdout.decode("utf-8", errors="replace")
