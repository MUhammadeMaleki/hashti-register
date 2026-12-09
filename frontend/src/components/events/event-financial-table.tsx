"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { EventFinanceDialog } from "@/components/events/event-finance-dialog";
import { EventMessageHistory } from "@/components/events/event-message-panel";
import { EventMessageComposer } from "@/components/events/event-message-composer";
import { EventOrders } from "@/components/events/event-orders";
import { Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import {
  availableChannels, eventMessagesApi, kindLabel, statusLabel,
  type MessageOption,
} from "@/lib/event-messages";
import { formatToman, persianDigits } from "@/lib/format";
import { registrationsApi, type EventMessageSummary, type FinancialRegistration } from "@/lib/registrations";
import styles from "./event-financial-table.module.css";

function MessageSummary({ label, item, guestName, onHistory }: {
  label: string;
  item: EventMessageSummary | null;
  guestName: string;
  onHistory: () => void;
}) {
  return <div className={styles.messageSummary}>
    <small>{label}</small>
    <div className={styles.messageStatusLine}>
      <strong className={item?.status === "failed" || item?.status === "unknown"
        ? styles.messageProblem : ""}>{item ? statusLabel[item.status] ?? item.status : "ارسال نشده"}</strong>
      <button type="button" className={styles.historyButton} aria-haspopup="dialog"
        aria-label={`تاریخچهٔ پیام‌های ${guestName}`} title="تاریخچهٔ پیام‌ها" onClick={onHistory}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </svg>
      </button>
    </div>
    {item?.value_changed && <small className={styles.messageChanged}>مبلغ یا لینک تغییر کرده</small>}
  </div>;
}

export function EventFinancialTable({ eventId, cancelled, refresh, onChanged }: {
  eventId: number; cancelled: boolean; refresh: number; onChanged: () => void;
}) {
  const [rows, setRows] = useState<FinancialRegistration[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [options, setOptions] = useState<Record<number, MessageOption>>({});
  const [selected, setSelected] = useState<Record<number, boolean>>({});
  const [includeFinance, setIncludeFinance] = useState(false);
  const [composerRows, setComposerRows] = useState<Array<{
    row: FinancialRegistration; option: MessageOption;
  }> | null>(null);
  const [ordersId, setOrdersId] = useState<number | null>(null);
  const [financeId, setFinanceId] = useState<number | null>(null);
  const [historyId, setHistoryId] = useState<number | null>(null);
  const ordersRow = rows.find((row) => row.id === ordersId);
  const financeRow = rows.find((row) => row.id === financeId);
  const historyRow = rows.find((row) => row.id === historyId);
  const selectable = rows.filter((row) => options[row.id] &&
    availableChannels(options[row.id]).length > 0);
  const selectedRows = rows.filter((row) => selected[row.id] && options[row.id])
    .map((row) => ({ row, option: options[row.id] }));

  useEffect(() => {
    let active = true;
    setLoading(true);
    setSelected({}); setOptions({});
    registrationsApi.financialList(eventId, offset, "all", "bill").then(async (page) => {
      if (!active) return;
      if (offset > 0 && offset >= page.total) {
        setOffset(Math.max(0, Math.ceil(page.total / 50) - 1) * 50);
        return;
      }
      const available = page.items.length
        ? await eventMessagesApi.options(eventId, page.items.map((row) => row.id))
        : null;
      if (!active) return;
      setRows(page.items); setTotal(page.total);
      setOptions(Object.fromEntries((available?.items ?? []).map((item) =>
        [item.registration_id, item])));
      setError("");
    }).catch((caught) => { if (active) setError(errorMessage(caught)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [eventId, offset, refresh, revision]);

  function toggleSelected(row: FinancialRegistration) {
    setSelected((current) => {
      const next = { ...current };
      if (next[row.id]) delete next[row.id];
      else next[row.id] = true;
      return next;
    });
  }

  function togglePage() {
    const allSelected = selectable.length > 0 &&
      selectable.every((row) => selected[row.id]);
    setSelected((current) => {
      const next = { ...current };
      for (const row of selectable) {
        if (allSelected) delete next[row.id];
        else next[row.id] = true;
      }
      return next;
    });
  }

  return <div className={styles.panel}><Card title="مالی و صورتحساب">
    <p className="muted">فقط هشتی‌نشین‌های حاضر یا غایبِ با هزینه در این جدول هستند.
      بدهی همین هشتی با موجودی مشترک کیف پول فرق دارد؛ ثبت رسید هم به‌معنی تسویه نیست.</p>
    {error && <p className="alert error" role="alert">{error}</p>}
    {loading && <p role="status">در حال دریافت اطلاعات مالی…</p>}
    <div className={`table-scroll ${styles.tableScroll}`}><table className={styles.table}>
      <thead><tr><th><label className={styles.selectLabel}><input type="checkbox"
        aria-label="انتخاب همهٔ افراد قابل ارسال در همین صفحه"
        checked={selectable.length > 0 && selectable.every((row) => Boolean(selected[row.id]))}
        disabled={cancelled || loading || selectable.length === 0}
        onChange={togglePage} />انتخاب</label></th>
        <th>هشتی‌نشین</th><th>حضور</th><th>هزینهٔ فعال</th><th>تخفیف</th>
        <th>تسویه</th><th className={styles.debtHeading}>بدهی این هشتی</th>
        <th className={styles.walletHeading}>موجودی کیف پول</th><th>رسید همین هشتی</th>
        <th className={styles.actionHeading}>آخرین پیام‌ها</th>
        <th className={styles.actionHeading}>سفارش‌ها</th>
        <th className={styles.actionHeading}>امور مالی</th></tr></thead>
      <tbody>{rows.map((row) => <tr key={row.id}>
        <td><input type="checkbox" aria-label={`انتخاب ${row.first_name} ${row.last_name} برای پیام`}
          checked={Boolean(selected[row.id])} disabled={cancelled || loading ||
            !options[row.id] || availableChannels(options[row.id]).length === 0}
          title={!options[row.id] || availableChannels(options[row.id]).length === 0
            ? "بستر فعالی برای این نفر در دسترس نیست" : undefined}
          onChange={() => toggleSelected(row)} /></td>
        <td className={styles.identityCell}>
          <Link className={`text-link ${styles.guestName}`} href={`/panel/guests/${row.guest_id}`}>
            {row.first_name} {row.last_name}</Link>
        </td>
        <td>{row.attendance === "present" ? "حاضر" : "غایب، با هزینه"}</td>
        <td>{formatToman(row.active_charge_total)}</td>
        <td>{formatToman(row.active_discounts)}</td>
        <td>{formatToman(row.active_settlements)}</td>
        <td><strong className={styles.debtValue}>{formatToman(row.debt)}</strong></td>
        <td><strong className={styles.walletValue}>{formatToman(row.wallet_balance)}</strong></td>
        <td>{row.event_payments.length ? <div className="event-payment-list">
          {row.event_payments.map((payment) => <Link key={payment.id}
            href={`/panel/payments?receipt=${payment.id}`} className={`event-payment-tag is-${payment.status}`}
            title="رسید مرتبط با این هشتی؛ به‌معنی تسویهٔ بدهی نیست">
            {formatToman(payment.amount)} · {payment.status === "pending" ? "در انتظار بررسی" :
              payment.status === "approved" ? "تأییدشده" : "ردشده"}</Link>)}
        </div> : <span className="muted">رسیدی ثبت نشده</span>}</td>
        <td className={styles.actionCell}><div className={styles.messageCell}>
          <MessageSummary label={row.last_message ? kindLabel[row.last_message.kind] : "آخرین پیام"}
            item={row.last_message} guestName={`${row.first_name} ${row.last_name}`}
            onHistory={() => setHistoryId(row.id)} />
        </div></td>
        <td className={styles.actionCell}><Button type="button"
          className={`${styles.actionButton} secondary`} aria-haspopup="dialog"
          onClick={() => setOrdersId(row.id)}>مشاهده و ثبت</Button></td>
        <td className={styles.actionCell}><Button type="button"
          className={`${styles.actionButton} ${styles.financeButton} secondary`} aria-haspopup="dialog"
          disabled={cancelled || row.debt + row.active_settlements + row.active_discounts <= 0}
          onClick={() => setFinanceId(row.id)}>امور مالی</Button></td>
      </tr>)}</tbody>
    </table></div>
    {!loading && rows.length === 0 && !error &&
      <p className="muted">هنوز هشتی‌نشینی با هزینه یا حضور ثبت‌شده در این جدول نیست.</p>}
    <div className="pagination">
      {offset > 0 && <Button type="button" className="secondary"
        onClick={() => setOffset(Math.max(0, offset - 50))}>قبلی</Button>}
      {offset + 50 < total && <Button type="button" className="secondary"
        onClick={() => setOffset(offset + 50)}>بعدی</Button>}
    </div>
    <div className={styles.sendBar}>
      <label className={styles.financeToggle}><input type="checkbox" checked={includeFinance}
        disabled={cancelled} onChange={(event) => setIncludeFinance(event.target.checked)} />
        همراه با صورت‌حساب</label>
      <Button type="button" className={styles.sendButton}
        disabled={cancelled || loading || selectedRows.length === 0}
        onClick={() => setComposerRows(selectedRows)}>ارسال پیام</Button>
    </div>
  </Card>
    {composerRows && <EventMessageComposer eventId={eventId} selected={composerRows}
      includeFinance={includeFinance} onDismiss={() => setComposerRows(null)}
      onQueued={() => setRevision((value) => value + 1)} />}
    {ordersRow && <EventOrders row={ordersRow} cancelled={cancelled} refresh={refresh}
      onChanged={onChanged} onDismiss={() => setOrdersId(null)} />}
    {financeRow && !cancelled && <EventFinanceDialog row={financeRow} revision={refresh}
      onChanged={onChanged} onDismiss={() => setFinanceId(null)} />}
    {historyRow && <EventMessageHistory eventId={eventId} row={historyRow}
      onDismiss={() => setHistoryId(null)} />}
  </div>;
}
