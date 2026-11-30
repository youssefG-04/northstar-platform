from decimal import Decimal, ROUND_HALF_UP
from weasyprint import HTML, __version__
AR = str.maketrans('0123456789,.', '٠١٢٣٤٥٦٧٨٩٬٫')
def money(minor, digits='arab'):
    s = f"{(Decimal(minor) / 100).quantize(Decimal('0.01'), ROUND_HALF_UP):,.2f}"
    return s.translate(AR) if digits == 'arab' else s
lines = [("إدارة حسابات Instagram و TikTok — شهر نوفمبر", 1, 4500000),
         ("تصوير منتجات (Product shoot) — ٢ يوم", 2, 1250000),
         ("Media buying fee — Meta Ads (10% of spend)", 1, 870000)]
sub = sum(q * p for _, q, p in lines); vat = int((Decimal(sub) * Decimal('0.14')).quantize(Decimal('1'), ROUND_HALF_UP))
rows = ''.join(f"<tr><td>{d}</td><td class=n>{str(q).translate(AR)}</td><td class=n>{money(p)}</td><td class=n>{money(q*p)}</td></tr>" for d, q, p in lines)
html = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 18mm; @bottom-center {{ content: "صفحة " counter(page, arabic-indic) " من " counter(pages, arabic-indic); font-family: 'Noto Naskh Arabic'; font-size: 9pt; }} }}
body {{ font-family: 'Noto Naskh Arabic', 'Noto Sans', sans-serif; font-size: 11pt; }}
h1 {{ margin: 0; font-size: 20pt; }} .en {{ font-family: 'Noto Sans'; direction: ltr; unicode-bidi: isolate; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 8mm; }} th, td {{ border-bottom: 1px solid #ccc; padding: 2mm; text-align: start; }}
td.n, th.n {{ text-align: end; white-space: nowrap; }} .tot td {{ font-weight: bold; }} .meta {{ display: flex; justify-content: space-between; }}
bdi {{ unicode-bidi: isolate; }}
</style></head><body>
<div class=meta><div><h1>فاتورة ضريبية</h1><div class=en>Tax invoice</div></div>
<div>رقم الفاتورة: <bdi dir=ltr>INV-2026-0042</bdi><br>التاريخ: {'٢٠٢٦/١١/٣٠'}<br>الرقم الضريبي: <bdi dir=ltr>123-456-789</bdi></div></div>
<p><b>من:</b> نورث ستار للتسويق الرقمي ش.ذ.م.م <span class=en>(Northstar Digital LLC)</span><br>
<b>إلى:</b> شركة النيل للأغذية <span class=en>(Nile Foods S.A.E.)</span></p>
<table><thead><tr><th>البيان</th><th class=n>الكمية</th><th class=n>سعر الوحدة (ج.م)</th><th class=n>الإجمالي (ج.م)</th></tr></thead><tbody>{rows}
<tr class=tot><td colspan=3>الإجمالي قبل الضريبة</td><td class=n>{money(sub)}</td></tr>
<tr><td colspan=3>ضريبة القيمة المضافة ١٤٪</td><td class=n>{money(vat)}</td></tr>
<tr class=tot><td colspan=3>الإجمالي المستحق <span class=en>(EGP {money(sub+vat,'latn')})</span></td><td class=n>{money(sub+vat)}</td></tr></tbody></table>
<p>شروط السداد: خلال ٣٠ يومًا من تاريخ الفاتورة. <span class=en>Payment terms: net 30.</span></p></body></html>"""
HTML(string=html).write_pdf('invoice.pdf')
print('weasyprint', __version__, 'subtotal', sub, 'vat', vat, 'total', sub + vat)
