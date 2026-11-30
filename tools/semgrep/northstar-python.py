# Fixture for `semgrep --test`: lines after "ruleid" must match; lines after "ok" must not.
import pickle, yaml, requests, httpx, urllib.request, logging
from django.utils.safestring import mark_safe
from django.views.decorators.csrf import csrf_exempt
log = logging.getLogger(__name__)

def tenant(cursor, org):
    # ruleid: ns-tenant-context-session-level
    cursor.execute("SET app.org_id = %s", [org])
    # ruleid: ns-tenant-context-session-level
    cursor.execute("SELECT set_config('app.org_id', %s, false)", [org])
    # ok: ns-tenant-context-session-level
    cursor.execute("SELECT set_config('app.org_id', %s, true)", [org])

def sql(cursor, table, org, Model, qs):
    # ruleid: ns-sql-string-building
    cursor.execute(f"SELECT * FROM {table}")
    # ruleid: ns-sql-string-building
    cursor.execute("SELECT * FROM t WHERE id = %s" % org)
    # ruleid: ns-sql-string-building
    cursor.execute("SELECT * FROM " + table)
    # ruleid: ns-sql-string-building
    cursor.execute("SELECT * FROM {}".format(table))
    # ruleid: ns-sql-string-building
    Model.objects.raw(f"SELECT * FROM x WHERE id={org}")
    # ruleid: ns-sql-string-building
    qs.extra(where=["id = 1"])
    # ruleid: ns-sql-string-building
    cursor.execute(f"UPDATE {table} SET " + ",".join(["a=%s"]) + " WHERE id=%s", [1, org])
    # ok: ns-sql-string-building
    cursor.execute("SELECT * FROM t WHERE id = %s", [org])

# ruleid: ns-bypassrls-usage
MAINT = "CREATE ROLE ns_maint LOGIN BYPASSRLS"

def html(name):
    # ruleid: ns-mark-safe
    return mark_safe("<b>" + name + "</b>")

# ruleid: ns-csrf-exempt
@csrf_exempt
def hook(request):
    return None

def outbound(url):
    # ruleid: ns-outbound-http-without-timeout
    requests.get(url)
    # ruleid: ns-outbound-http-without-timeout
    httpx.post(url, json={})
    # ruleid: ns-outbound-http-without-timeout
    urllib.request.urlopen(url)
    # ok: ns-outbound-http-without-timeout
    requests.get(url, timeout=10)
    # ok: ns-outbound-http-without-timeout
    urllib.request.urlopen(url, timeout=10)

def deser(blob, text):
    # ruleid: ns-unsafe-deserialization
    pickle.loads(blob)
    # ruleid: ns-unsafe-deserialization
    yaml.load(text)
    # ok: ns-unsafe-deserialization
    yaml.load(text, Loader=yaml.SafeLoader)

def logs(user_password, org_id):
    # ruleid: ns-sensitive-logging
    log.info("login failed", user_password)
    # ok: ns-sensitive-logging
    log.info("login failed for org", org_id)

def ai(client, tools, msgs):
    # ruleid: ns-ai-forced-tool-choice
    client.messages.create(model="claude-opus-5-5", max_tokens=1000, tools=tools, tool_choice={"type": "any"}, messages=msgs)
    # ruleid: ns-ai-forced-tool-choice
    client.messages.create(model="claude-opus-5-5", max_tokens=1000, tools=tools, tool_choice={"type": "tool", "name": "x"}, messages=msgs)
    # ok: ns-ai-forced-tool-choice
    client.messages.create(model="claude-opus-5-5", max_tokens=1000, tools=tools, tool_choice={"type": "auto"}, messages=msgs)

# ruleid: ns-debug-enabled
DEBUG = True
