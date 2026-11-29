"""Parse historical events from the public Excel template."""

import re
from datetime import date, datetime, time
from io import BytesIO

from fastapi import HTTPException
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from persiantools.jdatetime import JalaliDate

from app.services.import_files import MAX_ROWS, checked_workbook

HEADERS = (
    "شماره رویداد",
    "عنوان",
    "تاریخ",
    "ساعت",
    "توضیحات",
    "نام مکان",
    "آدرس مکان",
    "هزینه ورودی",
    "یادداشت عمومی",
    "وضعیت ثبت‌نام",
)
KEYS = (
    "event_number",
    "title",
    "event_date",
    "start_time",
    "description",
    "location_name",
    "location_address",
    "entry_fee",
    "public_note",
    "registration_status",
)


def template_bytes() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "آرشیو رویدادها"
    sheet.sheet_view.rightToLeft = True
    sheet.sheet_view.showGridLines = False
    sheet.append(list(HEADERS))
    sheet.freeze_panes = "A2"
    widths = (17, 32, 19, 13, 40, 24, 40, 18, 40, 19)
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[chr(64 + index)].width = width
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor="173650")
        cell.font = Font(name="Arial", bold=True, color="FFFFFF")
        cell.alignment = Alignment(horizontal="center")
    sheet.column_dimensions["C"].number_format = "yyyy-mm-dd"
    sheet.column_dimensions["D"].number_format = "hh:mm"
    result = BytesIO()
    book.save(result)
    return result.getvalue()


def _header(value: object) -> str:
    return " ".join(str(value or "").strip().replace("ي", "ی").replace("ك", "ک").split())


def _text(value: object, limit: int | None = None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if limit is not None and len(text) > limit:
        raise ValueError("طول متن بیش از حد مجاز است")
    return text or None


def _integer(value: object, label: str, *, default: int | None = None) -> int:
    if value is None or str(value).strip() == "":
        if default is not None:
            return default
        raise ValueError(f"{label} الزامی است")
    if isinstance(value, bool) or not str(value).strip().isdigit():
        raise ValueError(f"{label} باید عدد صحیح باشد")
    number = int(value)
    if number < (1 if label == "شماره رویداد" else 0):
        raise ValueError(f"{label} نامعتبر است")
    return number


def _date(value: object) -> date | None:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, datetime):
        result = value.date()
    elif isinstance(value, date):
        result = value
    elif isinstance(value, str):
        text = value.strip().translate(
            str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        )
        match = re.fullmatch(r"([0-9]{4})[-/]([0-9]{1,2})[-/]([0-9]{1,2})", text)
        if not match:
            raise ValueError("تاریخ باید شمسی YYYY/MM/DD یا میلادی YYYY-MM-DD باشد")
        year, month, day = map(int, match.groups())
        try:
            if 1300 <= year <= 1500:
                result = JalaliDate(year, month, day).to_gregorian()
            elif 1900 <= year <= 2200:
                result = date(year, month, day)
            else:
                raise ValueError
        except ValueError:
            raise ValueError(
                "تاریخ نامعتبر است؛ شمسی YYYY/MM/DD یا میلادی YYYY-MM-DD بنویسید"
            ) from None
    else:
        raise ValueError("تاریخ نامعتبر است")
    if result.year < 1900 or result.year > 2200:
        raise ValueError("تاریخ نامعتبر است؛ شمسی YYYY/MM/DD یا میلادی YYYY-MM-DD بنویسید")
    return result


def _time(value: object) -> time | None:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, datetime):
        return value.time().replace(microsecond=0)
    if isinstance(value, time):
        return value.replace(microsecond=0)
    if isinstance(value, str):
        try:
            return time.fromisoformat(value.strip())
        except ValueError:
            pass
    raise ValueError("ساعت باید به‌شکل HH:MM باشد")


def _status(value: object) -> str:
    text = _text(value)
    if text in {None, "بسته", "closed"}:
        return "closed"
    if text in {"باز", "open"}:
        return "open"
    raise ValueError("وضعیت ثبت‌نام باید باز یا بسته باشد")


def parse_workbook(content: bytes) -> tuple[list[dict], list[dict], int]:
    book = checked_workbook(content)
    try:
        sheet = book.active
        if sheet is None:
            raise HTTPException(422, "invalid_import_file")
        iterator = sheet.iter_rows(values_only=False)
        header_row = next(iterator, None)
        if header_row is None:
            raise HTTPException(422, "invalid_import_columns")
        names = [_header(cell.value) for cell in header_row]
        if (
            "شماره رویداد" not in names
            or len([name for name in names if name]) != len(set(name for name in names if name))
            or any(name and name not in HEADERS for name in names)
        ):
            raise HTTPException(422, "invalid_import_columns")
        positions = {KEYS[HEADERS.index(name)]: index for index, name in enumerate(names) if name}
        unnamed = [index for index, name in enumerate(names) if not name]
        candidates, errors, seen = [], [], {}
        count = 0
        for row_number, cells in enumerate(iterator, 2):
            if all(cell.value is None or str(cell.value).strip() == "" for cell in cells):
                continue
            count += 1
            if count > MAX_ROWS:
                raise HTTPException(422, "invalid_import_size")
            try:
                if any(cell.data_type == "f" for cell in cells):
                    raise ValueError("فرمول در فایل ورودی مجاز نیست")
                if any(index < len(cells) and cells[index].value is not None for index in unnamed):
                    raise ValueError("ستون بدون عنوان داده دارد")
                values = {
                    key: cells[index].value if index < len(cells) else None
                    for key, index in positions.items()
                }
                number = _integer(values.get("event_number"), "شماره رویداد")
                if number in seen:
                    raise ValueError(f"شماره رویداد در ردیف {seen[number]} تکرار شده است")
                title = _text(values.get("title"), 255) or f"هشتی {number}"
                event_date = _date(values.get("event_date"))
                start_time = _time(values.get("start_time"))
                location_name = _text(values.get("location_name"), 200)
                location_address = _text(values.get("location_address"))
                candidate = {
                    "row": row_number,
                    "event_number": number,
                    "title": title,
                    "event_date": event_date,
                    "start_time": start_time,
                    "description": _text(values.get("description")),
                    "location_name": location_name,
                    "location_address": location_address,
                    "entry_fee": _integer(values.get("entry_fee"), "هزینه ورودی", default=0),
                    "public_note": _text(values.get("public_note")),
                    "registration_status": _status(values.get("registration_status")),
                }
                candidates.append(candidate)
                seen[number] = row_number
            except ValueError as error:
                errors.append({"row": row_number, "reason": str(error)})
        return candidates, errors, count
    finally:
        book.close()


def preview_import(session, content: bytes, actor, settings) -> dict:
    import time

    from app.repositories import events as events_repo
    from app.services.import_files import preview_token

    candidates, errors, total = parse_workbook(content)
    numbers = [item["event_number"] for item in candidates]
    existing = events_repo.existing_event_numbers(session, numbers)
    for item in candidates:
        if item["event_number"] in existing:
            errors.append({"row": item["row"], "reason": "شماره رویداد از قبل ثبت شده است"})
    valid = [item for item in candidates if item["event_number"] not in existing]
    expiry = int(time.time()) + 30 * 60
    return {
        "total": total,
        "valid_count": len(valid),
        "error_count": len(errors),
        "preview_rows": valid[:100],
        "errors": sorted(errors, key=lambda item: item["row"]),
        "preview_token": preview_token(content, actor, settings, expiry),
    }


def confirm_import(session, content: bytes, token: str, actor, settings) -> dict:
    from sqlalchemy.exc import IntegrityError

    from app.models import AuditLog, Event, Location
    from app.repositories import events as events_repo
    from app.services.event_numbers import lock_numbers
    from app.services.import_files import verify_preview_token

    verify_preview_token(token, content, actor, settings)
    candidates, errors, total = parse_workbook(content)
    imported = 0
    with session.begin():
        lock_numbers(session)
        locations = {
            (row.title.casefold(), row.address.casefold()): row.id
            for row in events_repo.all_locations(session)
        }
        for item in candidates:
            if events_repo.event_number_exists(session, item["event_number"]):
                errors.append({"row": item["row"], "reason": "شماره رویداد از قبل ثبت شده است"})
                continue
            name, address = item["location_name"], item["location_address"]
            location_key = (name.casefold(), address.casefold()) if name and address else None
            location_id = locations.get(location_key) if location_key else None
            created_location_id = None
            try:
                with session.begin_nested():
                    if location_key and location_id is None:
                        location = Location(title=name, address=address)
                        events_repo.add_location(session, location)
                        events_repo.flush(session)
                        location_id = location.id
                        created_location_id = location.id
                        events_repo.add(
                            session,
                            AuditLog(
                                actor_type="user",
                                actor_id=actor.id,
                                action="location.imported",
                                entity_type="location",
                                entity_id=location.id,
                                after_json={"title": name, "address": address},
                            ),
                        )
                    exact = bool(location_id and item["event_date"] and item["start_time"])
                    place = " - ".join(part for part in (name, address) if part) or None
                    mode = "exact" if exact else "approximate" if place else "tba"
                    time_mode = (
                        "exact"
                        if item["event_date"] and item["start_time"]
                        else "approximate"
                        if item["start_time"]
                        else "tba"
                    )
                    event = Event(
                        event_number=item["event_number"],
                        title=item["title"],
                        event_date=item["event_date"],
                        start_time=item["start_time"],
                        description=item["description"],
                        location_id=location_id,
                        time_mode=time_mode,
                        location_mode=mode,
                        location_text=None if exact else place,
                        time_text=(
                            item["start_time"].strftime("%H:%M")
                            if time_mode == "approximate"
                            else None
                        ),
                        entry_fee=item["entry_fee"],
                        public_note=item["public_note"],
                        registration_status=item["registration_status"],
                        is_historical_import=True,
                    )
                    events_repo.add_event(session, event)
                    events_repo.flush(session)
                    events_repo.add(
                        session,
                        AuditLog(
                            actor_type="user",
                            actor_id=actor.id,
                            action="event.imported",
                            entity_type="event",
                            entity_id=event.id,
                            after_json={
                                "event_number": event.event_number,
                                "source_row": item["row"],
                            },
                        ),
                    )
                    events_repo.flush(session)
                if location_key and created_location_id:
                    locations[location_key] = created_location_id
                imported += 1
            except IntegrityError:
                errors.append({"row": item["row"], "reason": "شماره رویداد از قبل ثبت شده است"})
    return {
        "total": total,
        "imported_count": imported,
        "error_count": len(errors),
        "errors": sorted(errors, key=lambda item: item["row"]),
    }
