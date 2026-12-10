"""Daily: close the support accesses whose time is over (kernel/schedule.py). Requests are refused from that moment
by the session check; this closes the membership and records the end."""

from kernel.schedule import daily

from .support import end_due

daily("iam.end_support_access")(end_due)
