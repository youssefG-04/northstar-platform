"""RFC 9457 Problem Details with stable codes and EN/AR titles (API_SPECIFICATION §4; DoD-3).

Raise Problem(...) anywhere below the API layer; the composition root renders it as application/problem+json.
Titles are product text: the Arabic strings need native review before release (ACCEPTANCE_CRITERIA, Localization).
"""

import json
from typing import Any

from django.http import HttpRequest, HttpResponse

TITLES: dict[str, tuple[int, str, str]] = {
    # code: (status, English title, Arabic title)
    "auth.unauthenticated": (401, "Sign in to continue.", "سجّل الدخول للمتابعة."),
    "auth.no_organization": (401, "Choose an organization to continue.", "اختر مؤسسة للمتابعة."),
    "auth.session_expired": (401, "Your session has expired. Sign in again.", "انتهت جلستك. سجّل الدخول مرة أخرى."),
    "auth.mfa_required": (
        403,
        "Set up two-factor authentication to continue.",
        "فعّل التحقق بخطوتين للمتابعة.",
    ),
    "auth.step_up_required": (403, "Confirm it is you to continue.", "أكّد هويتك للمتابعة."),
    "auth.csrf_failed": (
        403,
        "The request could not be verified. Reload and try again.",
        "تعذّر التحقق من الطلب. أعد التحميل وحاول مرة أخرى.",
    ),
    "policy.forbidden": (403, "You do not have permission to do this.", "ليست لديك صلاحية للقيام بذلك."),
    "policy.sod_violation": (
        403,
        "This action breaks a separation-of-duties rule.",
        "هذا الإجراء يخالف قاعدة الفصل بين المهام.",
    ),
    "policy.class_required": (
        403,
        "This information requires additional access.",
        "تتطلب هذه المعلومات صلاحية إضافية.",
    ),
    "not_found": (404, "Not found.", "غير موجود."),
    "approvals.no_approver": (
        422,
        "Nobody can approve this request. Ask an administrator to set up the approval chain.",
        "لا يوجد من يمكنه اعتماد هذا الطلب. اطلب من المسؤول إعداد سلسلة الاعتماد.",
    ),
    "conflict.duplicate": (409, "This already exists.", "هذا موجود بالفعل."),
    "conflict.in_use": (409, "This is still in use.", "هذا العنصر ما زال قيد الاستخدام."),
    "conflict.version_mismatch": (
        412,
        "Someone changed this since you opened it. Reload to see the latest version.",
        "عدّل شخص آخر هذا العنصر بعد أن فتحته. أعد التحميل لرؤية أحدث نسخة.",
    ),
    "conflict.precondition_required": (
        428,
        "This change needs the version you are editing (If-Match).",
        "يتطلب هذا التعديل رقم النسخة التي تعدّلها (If-Match).",
    ),
    "idempotency.key_required": (
        428,
        "This request needs an Idempotency-Key header.",
        "يتطلب هذا الطلب ترويسة Idempotency-Key.",
    ),
    "idempotency.key_reused": (
        422,
        "This Idempotency-Key was already used for a different request.",
        "استُخدم مفتاح Idempotency-Key هذا من قبل لطلب مختلف.",
    ),
    "state.invalid_transition": (
        409,
        "This action is not possible in the current state.",
        "هذا الإجراء غير ممكن في الحالة الحالية.",
    ),
    "state.confirmation_required": (
        409,
        "Please confirm this action.",
        "يُرجى تأكيد هذا الإجراء.",
    ),
    "ai.off": (
        409,
        "The AI assistant is off for this organization. The Owner can turn it on in Settings.",
        "مساعد الذكاء الاصطناعي متوقف في هذه المؤسسة. يمكن للمالك تشغيله من الإعدادات.",
    ),
    "entitlement.not_in_plan": (
        403,
        "This is not included in your organization's plan.",
        "هذه الميزة غير مشمولة في خطة مؤسستك.",
    ),
    "entitlement.limit_reached": (
        403,
        "Your organization's plan has no room for this. Ask the Owner to change the plan.",
        "لا تتسع خطة مؤسستك لهذا. اطلب من المالك تغيير الخطة.",
    ),
    "ai.owner_only": (
        403,
        "Only the Owner decides whether and where AI runs.",
        "المالك وحده يقرر تشغيل الذكاء الاصطناعي ومكان تشغيله.",
    ),
    "ai.over_cap": (
        429,
        "This month's limit of AI questions is reached.",
        "بلغت المؤسسة حد أسئلة الذكاء الاصطناعي لهذا الشهر.",
    ),
    "export.too_soon": (
        429,
        "An export was prepared less than an hour ago. Download it, or prepare another later.",
        "تم تجهيز نسخة من البيانات قبل أقل من ساعة. نزّلها، أو جهّز نسخة أخرى لاحقًا.",
    ),
    "ai.busy": (
        429,
        "The assistant is answering other questions from your organization. Try again in a moment.",
        "المساعد يجيب الآن عن أسئلة أخرى من مؤسستك. حاول مرة أخرى بعد قليل.",
    ),
    "ai.proposal_decided": (
        409,
        "This proposal was already confirmed or dismissed.",
        "تم تأكيد هذا الاقتراح أو رفضه من قبل.",
    ),
    "ai.proposal_expired": (
        409,
        "This proposal expired after 24 hours. Ask again to prepare it with current data.",
        "انتهت صلاحية هذا الاقتراح بعد ٢٤ ساعة. اسأل مرة أخرى لإعداده ببيانات حالية.",
    ),
    "validation.invalid": (422, "Some fields are invalid.", "بعض الحقول غير صالحة."),
    "rate_limited": (429, "Too many attempts. Try again later.", "محاولات كثيرة جدًا. حاول لاحقًا."),
    "internal": (500, "Something went wrong.", "حدث خطأ ما."),
    "busy": (503, "That took too long. Try again in a moment.", "استغرق ذلك وقتًا طويلًا. حاول مرة أخرى بعد قليل."),
}


class Problem(Exception):
    def __init__(
        self,
        code: str,
        detail: str = "",
        *,
        status: int | None = None,
        errors: list[dict[str, str]] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        if code not in TITLES:
            raise ValueError(f"unknown problem code {code!r}")
        super().__init__(detail or code)
        self.code = code
        self.status = status or TITLES[code][0]
        self.detail = detail
        self.errors = errors or []
        self.extra = extra or {}


def _language(request: HttpRequest) -> str:
    header = request.headers.get("Accept-Language", "")
    return "ar" if header.strip().lower().startswith("ar") else "en"


def problem_response(request: HttpRequest, problem: Problem) -> HttpResponse:
    _, title_en, title_ar = TITLES[problem.code]
    body: dict[str, Any] = {
        "type": f"https://docs.northstar.invalid/errors/{problem.code}",
        "title": title_ar if _language(request) == "ar" else title_en,
        "status": problem.status,
        "code": problem.code,
        **({"detail": problem.detail} if problem.detail else {}),
        **({"errors": problem.errors} if problem.errors else {}),
        **problem.extra,
    }
    request_id = request.headers.get("X-Request-ID")
    if request_id:
        body["request_id"] = request_id[:64]
    response = HttpResponse(
        json.dumps(body, ensure_ascii=False), status=problem.status, content_type="application/problem+json"
    )
    response["Content-Language"] = _language(request)
    return response
