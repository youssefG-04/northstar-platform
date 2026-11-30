"""AI operating-cost model for one reference tenant (45 staff, 30 clients, 40 active projects).
Prices: Claude API first-party list prices fetched 2026-11-30 (platform.claude.com/docs/en/about-claude/pricing).
USD per million tokens: (base input, 5-min cache write, cache read, output). Batch = 50% off input and output.
All volumes are ASSUMPTIONS to be replaced by measured usage from pilots (ai_usage table). Run: python3 cost_model.py"""
PRICES = {  # model: (input, cache_write_5m, cache_read, output)
    'opus-5.5':   (4.00, 5.00, 0.20, 20.00),
    'sonnet-5.5': (2.00, 2.50, 0.10, 10.00),
    'haiku-5.5':  (0.10, 0.125, 0.01, 0.50),   # prompts <= 100k tokens
}
# feature: (requests/month, cached-prefix tokens, uncached input tokens, output tokens incl. thinking, cache-write share, batchable)
FEATURES = {
    'F1 AI assistant (900 conversations x ~3 model calls)': (2700, 8000, 6000, 1800, 0.10, False),
    'F2 Proposal drafting':                                  (30,   8000, 20000, 4000, 0.50, False),
    'F3 Client report narrative (30 clients, month-end)':     (30,   6000, 30000, 6000, 1.00, True),
    'F10 Client communication drafts':                        (200,  4000, 4000, 1200, 0.20, False),
    'F11 Task breakdown from briefs':                         (40,   6000, 6000, 3000, 0.50, False),
    'F15 Document intake extraction (300 docs)':              (300,  3000, 5000, 1500, 0.05, True),
    'F4 Risk explanations (weekly x 40 projects)':            (160,  4000, 5000, 800,  0.05, True),
    'F8 Scope-creep classification (R3, 300 requests)':       (300,  3000, 3000, 400,  0.05, True),
}
def cost(model, f):
    n, cached, uncached, out, write_share, batch = f
    i, w, r, o = PRICES[model]
    disc = 0.5 if batch else 1.0
    m = 1e6
    c = n * (cached * (write_share * w + (1 - write_share) * r) + uncached * i) / m * disc + n * out * o / m * disc
    return c
def table(model_for):
    total = 0
    for name, f in FEATURES.items():
        c = cost(model_for(name), f); total += c
        print(f'  {name:58s} {model_for(name):10s} ${c:8.2f}')
    print(f'  {"TOTAL per tenant per month":58s} {"":10s} ${total:8.2f}')
    return total
print('Scenario A - all features on Claude Opus 5.5 (default model):')
a = table(lambda n: 'opus-5.5')
print('\nScenario B - OPTION (needs an eval + owner decision): Sonnet 5.5 for drafts/explanations, Haiku 5.5 for extraction & classification:')
def pick(n):
    if n.startswith(('F15', 'F8')): return 'haiku-5.5'
    if n.startswith(('F10', 'F4', 'F11')): return 'sonnet-5.5'
    return 'opus-5.5'
b = table(pick)
print(f'\nScenario A heavy usage (x3 volumes): ${a*3:.2f}/month')
seats = 45
print(f'Per seat: A ${a/seats:.2f}/seat/month · heavy ${3*a/seats:.2f} · B ${b/seats:.2f}')
