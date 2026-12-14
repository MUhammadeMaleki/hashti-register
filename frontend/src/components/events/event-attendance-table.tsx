"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { Button, Card } from "@/components/ui";
import { SourceBadge } from "@/components/source-badge";
import { errorMessage } from "@/lib/api";
import { formatToman, persianDigits } from "@/lib/format";
import { registrationsApi, type Attendance, type EventRegistration } from "@/lib/registrations";
import styles from "./event-attendance-table.module.css";

const labels: Record<Attendance, string> = {
  pending: "نامشخص", present: "حاضر", absent_kept: "غایب، بدون هزینه",
  absent_forfeited: "غایب، با هزینه",
};

export function EventAttendanceTable({ eventId, cancelled, registrationOpen, refresh, onChanged, children }: {
  eventId: number; cancelled: boolean; registrationOpen: boolean; refresh: number;
  onChanged: () => void; children?: ReactNode;
}) {
  const [rows, setRows] = useState<EventRegistration[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    registrationsApi.eventList(eventId, offset).then((page) => {
      if (!active) return;
      if (offset > 0 && offset >= page.total) {
        setOffset(Math.max(0, Math.ceil(page.total / 50) - 1) * 50);
        return;
      }
      setRows(page.items); setTotal(page.total); setError("");
    }).catch((caught) => { if (active) setError(errorMessage(caught)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [eventId, offset, refresh, revision]);

  async function change(registrationId: number, attendance: Attendance) {
    if (busyId !== null) return;
    setBusyId(registrationId); setError(""); setNotice("");
    try {
      await registrationsApi.setAttendance(registrationId, attendance, crypto.randomUUID());
      setNotice("وضعیت حضور ذخیره شد.");
      onChanged();
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusyId(null); }
  }

  async function changeRegistration(row: EventRegistration) {
    if (busyId !== null) return;
    const reactivate = row.status === "cancelled";
    if (!reactivate && !window.confirm(
      `ثبت‌نام ${row.first_name} ${row.last_name} لغو شود و تسویه‌هایش برگردد؟`
    )) return;
    setBusyId(row.id); setError(""); setNotice("");
    try {
      if (reactivate) {
        await registrationsApi.reactivate(row.id);
        setNotice("همان ثبت‌نام با حضور نامشخص دوباره فعال شد؛ هزینه‌ای ایجاد نشد.");
      } else {
        const result = await registrationsApi.cancel(row.id);
        setNotice(`${formatToman(result.refunded_total)} به کیف پول هشتی‌نشین برگشت داده شد.`);
      }
      onChanged();
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusyId(null); }
  }

  return <div className={styles.panel}><Card title="هشتی‌نشین‌ها و حضور">
    {children}
    <p className="muted">تغییر حضور ممکن است هزینهٔ ورودی ایجاد کند یا اعتبار تسویه‌شده را برگرداند.</p>
    {error && <p className="alert error" role="alert">{error}</p>}
    {notice && <p className="alert success" role="status">{notice}</p>}
    {loading && <p role="status">در حال دریافت مهمان‌ها…</p>}
    <div className={`table-scroll ${styles.tableScroll}`}><table className={styles.table}><thead><tr><th>هشتی‌نشین</th><th>موبایل</th>
      <th>ثبت‌نام</th><th>حضور</th><th>عملیات ثبت‌نام</th></tr></thead><tbody>
      {rows.map((row) => <tr key={row.id}>
        <td><Link className={`text-link ${styles.guestName}`} href={`/panel/guests/${row.guest_id}`}>
          {row.first_name} {row.last_name}</Link></td><td dir="ltr">{persianDigits(row.phone)}</td>
        <td>{row.status === "active" ? "فعال" : "لغوشده"} <SourceBadge kind="registration" source={row.source} /></td>
        <td><select className={styles.attendanceSelect} aria-label={`حضور ${row.first_name} ${row.last_name}`}
          value={row.attendance} disabled={cancelled || row.status !== "active" || busyId !== null}
          onChange={(event) => change(row.id, event.target.value as Attendance)}>
          {row.attendance === "pending" && <option value="pending">{labels.pending}</option>}
          <option value="present">{labels.present}</option>
          <option value="absent_kept">{labels.absent_kept}</option>
          <option value="absent_forfeited">{labels.absent_forfeited}</option>
        </select></td>
        <td><div className={styles.actions}>{row.status === "active" ? <Button type="button" className="danger-button"
          disabled={cancelled || busyId !== null} onClick={() => changeRegistration(row)}>
          لغو ثبت‌نام</Button> : <Button type="button" className="secondary"
          disabled={cancelled || !registrationOpen || busyId !== null}
          onClick={() => changeRegistration(row)}>فعال‌سازی مجدد</Button>}</div></td>
      </tr>)}</tbody></table></div>
    {!loading && rows.length === 0 && <p className="muted">هنوز هشتی‌نشینی ثبت‌نام نکرده است.</p>}
    <div className="pagination"><span>{total.toLocaleString("fa-IR")} ثبت‌نام</span>
      {offset > 0 && <Button type="button" className="secondary" onClick={() => {
        setLoading(true); setOffset(Math.max(0, offset - 50)); }}>قبلی</Button>}
      {offset + 50 < total && <Button type="button" className="secondary" onClick={() => {
        setLoading(true); setOffset(offset + 50); }}>بعدی</Button>}
      <Button type="button" className="secondary" onClick={() => {
        setLoading(true); setRevision((value) => value + 1); }}>تازه‌سازی</Button></div>
  </Card></div>;
}
