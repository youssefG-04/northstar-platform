"""WCAG 2.x contrast check for DESIGN_SYSTEM.md colour tokens. Run: python3 contrast_check.py (exit 1 on any failure).
Keep this list in sync with the token tables; every text/UI pair the system allows must appear here."""
import sys
def lum(h):
    h = h.lstrip('#'); r, g, b = [int(h[i:i+2], 16) / 255 for i in (0, 2, 4)]
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
def ratio(a, b):
    hi, lo = sorted([lum(a), lum(b)], reverse=True); return (hi + 0.05) / (lo + 0.05)
PAIRS = [  # (name, foreground, background, minimum) — 4.5 text, 3.0 UI boundaries / large text
 ('L text.primary/surface', '#18181B', '#FFFFFF', 4.5), ('L text.primary/page', '#18181B', '#F7F7F5', 4.5),
 ('L text.secondary/surface', '#52514E', '#FFFFFF', 4.5), ('L text.secondary/subtle', '#52514E', '#F1F0EC', 4.5),
 ('L text.muted/surface', '#6B6A65', '#FFFFFF', 4.5), ('L text.muted/page', '#6B6A65', '#F7F7F5', 4.5),
 ('L border.input/surface', '#8A8880', '#FFFFFF', 3.0),
 ('L on-brand/brand.primary', '#FFFFFF', '#5B47D6', 4.5), ('L on-brand/brand.hover', '#FFFFFF', '#4B39BF', 4.5),
 ('L brand.text/surface', '#4B39BF', '#FFFFFF', 4.5), ('L brand.text/brand.subtle', '#4B39BF', '#EEEBFC', 4.5),
 ('L focus/surface', '#5B47D6', '#FFFFFF', 3.0), ('L focus/page', '#5B47D6', '#F7F7F5', 3.0),
 ('L success.text/success.bg', '#0F6B33', '#E7F5EC', 4.5), ('L warning.text/warning.bg', '#7A4E00', '#FFF4DB', 4.5),
 ('L danger.text/danger.bg', '#B42318', '#FDECEA', 4.5), ('L info.text/info.bg', '#1F5FAD', '#E8F1FC', 4.5),
 ('L on-danger/danger.solid', '#FFFFFF', '#C4321F', 4.5), ('L danger.text/surface', '#B42318', '#FFFFFF', 4.5),
 ('D text.primary/surface', '#F0EFEC', '#1A1A19', 4.5), ('D text.secondary/surface', '#C3C2B7', '#1A1A19', 4.5),
 ('D text.muted/surface', '#9A998F', '#1A1A19', 4.5), ('D text.muted/page', '#9A998F', '#0F0F0E', 4.5),
 ('D text.muted/subtle', '#9A998F', '#242422', 4.5), ('D border.input/surface', '#6E6D66', '#1A1A19', 3.0),
 ('D on-brand/brand.primary', '#0F0F0E', '#9A8CF2', 4.5), ('D brand.text/surface', '#B3A8F7', '#1A1A19', 4.5),
 ('D focus/surface', '#9A8CF2', '#1A1A19', 3.0),
 ('D success.text/surface', '#4CC27A', '#1A1A19', 4.5), ('D warning.text/surface', '#F0B429', '#1A1A19', 4.5),
 ('D danger.text/surface', '#F4796E', '#1A1A19', 4.5), ('D info.text/surface', '#74AEF2', '#1A1A19', 4.5),
 ('D success.text/success.bg', '#4CC27A', '#11291A', 4.5), ('D danger.text/danger.bg', '#F4796E', '#331614', 4.5),
 ('D warning.text/warning.bg', '#F0B429', '#2E2309', 4.5), ('D info.text/info.bg', '#74AEF2', '#10223A', 4.5),
]
fails = 0
for name, fg, bg, minimum in PAIRS:
    r = ratio(fg, bg); ok = r >= minimum; fails += not ok
    print(f"{'PASS' if ok else 'FAIL'} {r:5.2f} (min {minimum}) {name}")
print(f'{len(PAIRS) - fails}/{len(PAIRS)} pairs pass'); sys.exit(1 if fails else 0)
