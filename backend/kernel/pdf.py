"""PDF rendering (user decision, S1.4: WeasyPrint). HTML and CSS in, PDF out, with HarfBuzz shaping, so Arabic is
stored in reading order and text extraction gives correct words and digits (R-6).

Fonts are bundled (Noto Sans and Noto Sans Arabic, SIL OFL; kernel/assets/fonts) so output is identical on every
machine and never depends on system fonts. WeasyPrint needs the Pango system library: apt on servers and CI,
Homebrew on macOS (see `_load`).
"""

import functools
import os
import sys
from pathlib import Path
from typing import Any

FONTS = Path(__file__).resolve().parent / "assets" / "fonts"

_SANS, _ARABIC = (FONTS / "NotoSans.ttf").as_uri(), (FONTS / "NotoSansArabic.ttf").as_uri()
FONT_FACES = f"""
@font-face {{ font-family: "Northstar Sans"; src: url("{_SANS}"); font-weight: 100 900; }}
@font-face {{ font-family: "Northstar Arabic"; src: url("{_ARABIC}"); font-weight: 100 900; }}
"""


@functools.cache
def _load() -> Any:
    """Import WeasyPrint. On macOS, Python launched through `uv run` does not see DYLD_* variables, so when the
    usual library lookup fails, leaf names are resolved against Homebrew's library directory (development only;
    Linux servers find the libraries normally)."""
    if sys.platform == "darwin":
        import cffi

        prefix = os.environ.get("HOMEBREW_PREFIX", "/opt/homebrew")
        original = cffi.FFI.dlopen

        def dlopen(self: Any, name: Any, flags: int = 0) -> Any:
            try:
                return original(self, name, flags)
            except OSError:
                for candidate in (f"{name}", f"{name}.dylib", f"lib{name}.dylib"):
                    path = Path(prefix) / "lib" / candidate
                    if path.exists():
                        return original(self, str(path), flags)
                raise

        cffi.FFI.dlopen = dlopen
        try:
            import weasyprint
        finally:
            cffi.FFI.dlopen = original
        return weasyprint
    import weasyprint

    return weasyprint


def render(html: str) -> bytes:
    """Render a complete HTML document (its CSS should use the "Northstar Sans" and "Northstar Arabic" families)."""
    weasyprint = _load()
    document = weasyprint.HTML(string=html, base_url=str(FONTS))
    pdf: bytes = document.write_pdf(stylesheets=[weasyprint.CSS(string=FONT_FACES)])
    return pdf
