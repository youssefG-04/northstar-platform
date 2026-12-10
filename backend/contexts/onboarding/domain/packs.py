"""Template packs (workflow 2.5; S-02): a starting catalogue for three kinds of agency, from the legacy platform's
services, project workflows, department delivery workflows and positions (HR-PLatform backend/platform_setup.py and
migrations/005_company_platform.sql), with Arabic names. Pure data: the application layer copies a pack into an
organization through each context's own use cases, and everything copied can be edited afterwards.

The legacy's role KPIs are not copied: Northstar has no KPI library yet (performance evaluations come later).
"""

from dataclasses import dataclass

# Job roles, which are also positions: key -> (English, Arabic, skill keys)
ROLES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "account_manager": ("Account Manager", "مدير حسابات العملاء", ("communication", "strategy")),
    "project_manager": ("Project Manager", "مدير مشروع", ("project_management", "communication")),
    "social_media_specialist": (
        "Social Media Specialist", "أخصائي وسائل التواصل الاجتماعي", ("communication", "analytics"),
    ),
    "content_creator": ("Content Creator", "صانع محتوى", ("writing", "strategy")),
    "media_buyer": ("Media Buyer", "مشتري إعلانات", ("advertising", "analytics")),
    "graphic_designer": ("Graphic Designer", "مصمم جرافيك", ("design", "figma")),
    "camera_operator": ("Camera Operator", "مصوّر", ("photography", "video_production")),
    "video_editor": ("Video Editor", "محرر فيديو", ("video_editing", "video_production")),
    "pr_specialist": ("PR Specialist", "أخصائي علاقات عامة", ("media_relations", "communication")),
}  # fmt: skip

SKILLS: dict[str, tuple[str, str, str]] = {  # key -> (English, Arabic, category)
    "communication": ("Communication", "التواصل", "Core"),
    "strategy": ("Strategy", "الاستراتيجية", "Core"),
    "project_management": ("Project management", "إدارة المشاريع", "Core"),
    "analytics": ("Analytics", "التحليلات", "Performance"),
    "advertising": ("Advertising", "الإعلان", "Performance"),
    "writing": ("Writing", "الكتابة", "Content"),
    "design": ("Design", "التصميم", "Creative"),
    "figma": ("Figma", "فيجما", "Creative"),
    "photography": ("Photography", "التصوير الفوتوغرافي", "Production"),
    "video_production": ("Video production", "إنتاج الفيديو", "Production"),
    "video_editing": ("Video editing", "مونتاج الفيديو", "Production"),
    "media_relations": ("Media relations", "العلاقات الإعلامية", "PR"),
}

# Department delivery workflows: the brief fields each kind of deliverable asks for (all required, free text).
DELIVERABLE_TYPES: dict[str, tuple[str, str, tuple[tuple[str, str, str], ...]]] = {
    "content_calendar": ("Content calendar", "خطة المحتوى", (
        ("topics", "Content topics", "موضوعات المحتوى"),
        ("audience", "Channel and audience", "القناة والجمهور"),
        ("publishing", "Approval and publishing plan", "خطة الاعتماد والنشر"),
    )),
    "copy": ("Copy / caption", "نص / تعليق", (
        ("copy", "Copy and captions", "النصوص والتعليقات"),
        ("voice", "Brand voice", "نبرة العلامة"),
        ("cta", "Call to action", "الدعوة إلى الإجراء"),
    )),
    "design_brief": ("Design brief", "موجز التصميم", (
        ("direction", "Creative direction", "التوجه الإبداعي"),
        ("references", "Brand references", "مراجع العلامة"),
        ("formats", "Required dimensions and formats", "المقاسات والصيغ المطلوبة"),
    )),
    "design_draft": ("Design draft", "مسودة تصميم", (
        ("rationale", "Design rationale", "مبررات التصميم"),
        ("compliance", "Brief compliance", "الالتزام بالموجز"),
        ("revisions", "Revision notes", "ملاحظات التعديل"),
    )),
    "campaign_setup": ("Campaign setup", "إعداد الحملة", (
        ("targeting", "Targeting and objective", "الاستهداف والهدف"),
        ("budget", "Budget authorization reference", "مرجع اعتماد الميزانية"),
        ("measurement", "Measurement and optimization plan", "خطة القياس والتحسين"),
    )),
    "campaign_report": ("Campaign report", "تقرير الحملة", (
        ("results", "Results and attribution limits", "النتائج وحدود الإسناد"),
        ("budget", "Budget performance", "أداء الميزانية"),
        ("actions", "Optimization actions", "إجراءات التحسين"),
    )),
    "footage": ("Shoot / footage", "تصوير / لقطات", (
        ("schedule", "Shoot location and schedule", "موقع التصوير وموعده"),
        ("equipment", "Equipment and technical requirements", "المعدات والمتطلبات الفنية"),
        ("shots", "Shot list and footage completeness", "قائمة اللقطات واكتمالها"),
    )),
    "video_edit": ("Video edit", "مونتاج فيديو", (
        ("requirements", "Editing requirements", "متطلبات المونتاج"),
        ("format", "Technical format and duration", "الصيغة الفنية والمدة"),
        ("export", "Revision and export notes", "ملاحظات التعديل والتصدير"),
    )),
    "reel": ("Reel / script", "ريل / سيناريو", (
        ("script", "Script and hook", "السيناريو والافتتاحية"),
        ("references", "Creative references", "مراجع إبداعية"),
        ("production", "Production and editing notes", "ملاحظات الإنتاج والمونتاج"),
    )),
    "pr_coverage": ("PR coverage", "تغطية إعلامية", (
        ("outreach", "Outreach and media relations", "التواصل والعلاقات الإعلامية"),
        ("coverage", "Coverage references", "مراجع التغطية"),
        ("outcomes", "Event or campaign outcomes", "نتائج الفعالية أو الحملة"),
    )),
    "handover": ("Operations handover", "تسليم تشغيلي", (
        ("resources", "Resource coordination", "تنسيق الموارد"),
        ("blockers", "Dependencies and blockers", "الاعتماديات والعوائق"),
        ("handover", "Handover and issue resolution", "التسليم وحل المشكلات"),
    )),
}  # fmt: skip


@dataclass(frozen=True)
class Step:
    """One step of a service's project template: a phase with one task of the same name."""

    name_en: str
    name_ar: str
    days: int
    role: str
    hours: int


@dataclass(frozen=True)
class ServiceSpec:
    name_en: str
    name_ar: str
    description_en: str
    description_ar: str
    category: str
    unit: str
    effort: tuple[tuple[str, int], ...]  # (role, minutes per unit)
    deliverables: tuple[str, ...]  # deliverable type keys
    steps: tuple[Step, ...]


SERVICES: dict[str, ServiceSpec] = {
    "social_media": ServiceSpec(
        "Social Media Management", "إدارة وسائل التواصل الاجتماعي",
        "Content calendar, publishing and community care", "خطة المحتوى والنشر والتفاعل مع الجمهور",
        "Social", "month",
        (
            ("social_media_specialist", 2400), ("content_creator", 1200), ("graphic_designer", 1200),
            ("account_manager", 300),
        ),
        ("content_calendar", "copy", "design_draft"),
        (
            Step("Strategy", "الاستراتيجية", 3, "account_manager", 4),
            Step("Content calendar", "خطة المحتوى", 3, "social_media_specialist", 6),
            Step("Production", "الإنتاج", 10, "graphic_designer", 20),
            Step("Scheduling", "الجدولة", 2, "social_media_specialist", 4),
            Step("Monthly results", "نتائج الشهر", 2, "social_media_specialist", 4),
        ),
    ),
    "paid_ads": ServiceSpec(
        "Paid Advertising", "الإعلانات المدفوعة",
        "Campaign strategy and optimization; advertising spend accounted separately",
        "استراتيجية الحملات وتحسينها؛ وتُحتسب ميزانية الإعلان منفصلة",
        "Performance", "month",
        (("media_buyer", 1800), ("account_manager", 240)),
        ("campaign_setup", "campaign_report"),
        (
            Step("Brief and objectives", "الموجز والأهداف", 2, "account_manager", 2),
            Step("Budget approval", "اعتماد الميزانية", 2, "account_manager", 1),
            Step("Campaign setup", "إعداد الحملة", 3, "media_buyer", 6),
            Step("Optimization review", "مراجعة التحسين", 14, "media_buyer", 8),
            Step("Results report", "تقرير النتائج", 2, "media_buyer", 4),
        ),
    ),
    "content": ServiceSpec(
        "Content Creation", "صناعة المحتوى",
        "Copywriting, captions and editorial planning", "كتابة النصوص والتعليقات والتخطيط التحريري",
        "Content", "deliverable",
        (("content_creator", 120),),
        ("copy",),
        (
            Step("Content calendar", "خطة المحتوى", 2, "content_creator", 3),
            Step("Copywriting", "كتابة النصوص", 5, "content_creator", 10),
            Step("Client approval", "اعتماد العميل", 3, "account_manager", 1),
            Step("Publishing", "النشر", 2, "content_creator", 2),
        ),
    ),
    "branding": ServiceSpec(
        "Branding & Graphic Design", "الهوية البصرية والتصميم الجرافيكي",
        "Brand strategy, design and assets", "استراتيجية العلامة والتصميم والأصول",
        "Creative", "deliverable",
        (("graphic_designer", 480), ("account_manager", 60)),
        ("design_brief", "design_draft"),
        (
            Step("Design brief", "موجز التصميم", 2, "account_manager", 2),
            Step("Concepts", "الأفكار المبدئية", 5, "graphic_designer", 12),
            Step("Draft review", "مراجعة المسودة", 3, "account_manager", 2),
            Step("Revisions", "التعديلات", 4, "graphic_designer", 8),
            Step("Approved assets", "الأصول المعتمدة", 2, "graphic_designer", 3),
        ),
    ),
    "photography": ServiceSpec(
        "Photography Production", "إنتاج التصوير الفوتوغرافي",
        "Pre-production, shoot and photo delivery", "التحضير والتصوير وتسليم الصور",
        "Production", "day",
        (("camera_operator", 480), ("project_manager", 120)),
        ("footage",),
        (
            Step("Creative brief", "الموجز الإبداعي", 2, "project_manager", 2),
            Step("Shoot schedule", "جدول التصوير", 3, "project_manager", 3),
            Step("Production", "الإنتاج", 2, "camera_operator", 16),
            Step("Image review", "مراجعة الصور", 3, "camera_operator", 6),
            Step("Asset handover", "تسليم الأصول", 1, "project_manager", 1),
        ),
    ),
    "video": ServiceSpec(
        "Video Production", "إنتاج الفيديو",
        "Scripts, production, editing and delivery", "كتابة السيناريو والإنتاج والمونتاج والتسليم",
        "Production", "deliverable",
        (("content_creator", 180), ("camera_operator", 480), ("video_editor", 600), ("project_manager", 120)),
        ("reel", "footage", "video_edit"),
        (
            Step("Script approval", "اعتماد السيناريو", 3, "content_creator", 4),
            Step("Shoot planning", "تخطيط التصوير", 3, "project_manager", 3),
            Step("Footage delivery", "تسليم اللقطات", 3, "camera_operator", 8),
            Step("Edit review", "مراجعة المونتاج", 5, "video_editor", 10),
            Step("Final export", "التصدير النهائي", 1, "video_editor", 2),
        ),
    ),
    "full_digital": ServiceSpec(
        "Full Digital Marketing", "التسويق الرقمي المتكامل",
        "Integrated account delivery", "إدارة متكاملة لحساب العميل",
        "Integrated", "month",
        (
            ("account_manager", 1200), ("social_media_specialist", 2400), ("media_buyer", 1800),
            ("graphic_designer", 1800), ("content_creator", 1800), ("pr_specialist", 600),
        ),
        ("content_calendar", "campaign_report", "pr_coverage", "handover"),
        (
            Step("Discovery", "الاستكشاف", 5, "account_manager", 8),
            Step("Integrated planning", "التخطيط المتكامل", 5, "account_manager", 8),
            Step("Cross-department production", "الإنتاج بين الأقسام", 10, "project_manager", 12),
            Step("Client review", "مراجعة العميل", 3, "account_manager", 2),
            Step("Performance analysis", "تحليل الأداء", 3, "media_buyer", 6),
        ),
    ),
}  # fmt: skip


@dataclass(frozen=True)
class Pack:
    key: str
    name_en: str
    name_ar: str
    description_en: str
    description_ar: str
    services: tuple[str, ...]


PACKS: dict[str, Pack] = {
    p.key: p
    for p in (
        Pack(
            "social", "Social and performance agency", "وكالة تواصل اجتماعي وأداء",
            "Social media management, paid advertising and content.",
            "إدارة وسائل التواصل الاجتماعي والإعلانات المدفوعة والمحتوى.",
            ("social_media", "paid_ads", "content"),
        ),
        Pack(
            "creative", "Creative and production studio", "استوديو إبداع وإنتاج",
            "Branding and design, photography, video and content.",
            "الهوية البصرية والتصميم والتصوير والفيديو والمحتوى.",
            ("branding", "photography", "video", "content"),
        ),
        Pack(
            "full", "Full-service agency", "وكالة متكاملة الخدمات",
            "Every service of the other two packs, and integrated digital marketing.",
            "كل خدمات الحزمتين الأخريين، والتسويق الرقمي المتكامل.",
            ("social_media", "paid_ads", "content", "branding", "photography", "video", "full_digital"),
        ),
    )
}  # fmt: skip


@dataclass(frozen=True)
class Contents:
    """Everything a pack copies, in the order it must be created (skills before positions, roles before services)."""

    skills: tuple[str, ...]
    roles: tuple[str, ...]
    deliverable_types: tuple[str, ...]
    services: tuple[str, ...]


def contents(key: str) -> Contents:
    pack = PACKS[key]
    services = [SERVICES[s] for s in pack.services]
    roles = list(dict.fromkeys(r for s in services for r in (*(e[0] for e in s.effort), *(st.role for st in s.steps))))
    skills = list(dict.fromkeys(k for r in roles for k in ROLES[r][2]))
    types = list(dict.fromkeys(d for s in services for d in s.deliverables))
    return Contents(tuple(skills), tuple(roles), tuple(types), pack.services)


def template_phases(service: ServiceSpec) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The project template of a service: one phase per step, its task starting when the step before ends, and a
    milestone at the end of the last step."""
    phases: list[dict[str, object]] = []
    offset = 0
    for step in service.steps:
        task = {
            "title_en": step.name_en, "title_ar": step.name_ar, "offset_days": offset, "duration_days": step.days,
            "estimate_minutes": step.hours * 60, "role": step.role,
        }  # fmt: skip
        phases.append({"name_en": step.name_en, "name_ar": step.name_ar, "tasks": [task]})
        offset += step.days
    last = service.steps[-1]
    milestones: list[dict[str, object]] = [{"title_en": last.name_en, "title_ar": last.name_ar, "offset_days": offset}]
    return phases, milestones
