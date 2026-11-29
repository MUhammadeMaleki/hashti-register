from typing import Literal

from app.schemas.base import StrictBody


class AttendanceBody(StrictBody):
    attendance: Literal["pending", "present", "absent_kept", "absent_forfeited"]
