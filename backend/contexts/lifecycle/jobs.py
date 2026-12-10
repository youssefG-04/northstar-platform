"""Daily: delete the exports kept past their time (kernel/schedule.py)."""

from kernel.schedule import daily

from .application.exports import expire

daily("lifecycle.expire_exports")(expire)
