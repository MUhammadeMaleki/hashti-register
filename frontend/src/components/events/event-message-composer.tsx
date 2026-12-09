"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { EventMessageBody } from "@/components/events/event-message-body";
import { errorMessage } from "@/lib/api";
import {
  channelLabel, eventMessagesApi, kindLabel, statusLabel,
  type MessageBatch, type MessageChannel, type MessageOption,
  type MessagePreview, type MessageSelection,
} from "@/lib/event-messages";
import { formatToman, persianDigits } from "@/lib/format";
import type { FinancialRegistration } from "@/lib/registrations";
import styles from "./event-message-composer.module.css";

type Recipient = { row: FinancialRegistration; option: MessageOption };
const channels: MessageChannel[] = ["telegram", "bale", "sms"];

function ColumnCheck({ channel, recipients, choices, onToggle, disabled }: {
  channel: MessageChannel;
  recipients: Recipient[];
  choices: Record<number, MessageChannel[]>;
  onToggle: (channel: MessageChannel, checked: boolean) => void;
  disabled: boolean;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const eligible = recipients.filter(({ option }) => option.channels[channel]);
  const selectedCount = eligible.filter(({ row }) => choices[row.id]?.includes(channel)).length;
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = selectedCount > 0 && selectedCount < eligible.length;
  }, [selectedCount, eligible.length]);
  return <label className={styles.columnHeading}>
    <span>{channelLabel[channel]}</span>
    <input ref={ref} type="checkbox" aria-label={`انتخاب همهٔ موارد فعال ${channelLabel[channel]}`}
      checked={eligible.length > 0 && selectedCount === eligible.length}
      disabled={disabled || eligible.length === 0}
      onChange={(event) => onToggle(channel, event.target.checked)} />
  </label>;
}

export function EventMessageComposer({ eventId, selected, includeFinance, onDismiss, onQueued }: {
  eventId: number;
  selected: Recipient[];
  includeFinance: boolean;
  onDismiss: () => void;
  onQueued: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [choices, setChoices] = useState<Record<number, MessageChannel[]>>({});
  const [text, setText] = useState("");
  const [loadingTemplate, setLoadingTemplate] = useState(includeFinance);
  const [preview, setPreview] = useState<MessagePreview | null>(null);
  const [batch, setBatch] = useState<MessageBatch | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [ackUnknown, setAckUnknown] = useState(false);
  const kind = includeFinance ? "bill" : "custom";
  const selections: MessageSelection[] = selected.flatMap(({ row }) =>
    (choices[row.id] ?? []).map((channel) => ({ registration_id: row.id, channel, kind })));
  const recipientCount = selected.filter(({ row }) => (choices[row.id] ?? []).length > 0).length;
  const counts = Object.fromEntries(channels.map((channel) =>
    [channel, selections.filter((item) => item.channel === channel).length])) as Record<MessageChannel, number>;
  const unknownHistory = includeFinance && selected.some(({ row }) =>
    (choices[row.id] ?? []).length > 0 && row.last_bill_message?.status === "unknown");

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);
  useEffect(() => {
    if (!includeFinance) return;
    let active = true;
    eventMessagesApi.templates(eventId).then((templates) => {
      if (active) setText(templates.shared.bill);
    }).catch((caught) => { if (active) setError(errorMessage(caught)); })
      .finally(() => { if (active) setLoadingTemplate(false); });
    return () => { active = false; };
  }, [eventId, includeFinance]);

  function toggleOne(id: number, channel: MessageChannel, checked: boolean) {
    setChoices((current) => ({ ...current, [id]: checked
      ? [...(current[id] ?? []), channel]
      : (current[id] ?? []).filter((item) => item !== channel),
    }));
    setPreview(null); setAckUnknown(false); setError("");
  }

  function toggleColumn(channel: MessageChannel, checked: boolean) {
    setChoices((current) => {
      const next = { ...current };
      for (const { row, option } of selected) {
        if (!option.channels[channel]) continue;
        const existing = next[row.id] ?? [];
        next[row.id] = checked
          ? existing.includes(channel) ? existing : [...existing, channel]
          : existing.filter((item) => item !== channel);
      }
      return next;
    });
    setPreview(null); setAckUnknown(false); setError("");
  }

  async function makePreview() {
    if (!text.trim() || selections.length === 0 || busy) return;
    setBusy(true); setError("");
    try { setPreview(await eventMessagesApi.previewEditable(eventId, selections, text)); }
    catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  async function confirm() {
    if (!preview || busy || (unknownHistory && !ackUnknown)) return;
    setBusy(true); setError("");
    try {
      const result = await eventMessagesApi.confirm(eventId, preview.batch_id);
      setBatch(result); setPreview(null); onQueued();
    } catch (caught) {
      setPreview(null);
      setError(errorMessage(caught));
    } finally { setBusy(false); }
  }

  async function refreshBatch() {
    if (!batch) return;
    setBusy(true); setError("");
    try { setBatch(await eventMessagesApi.batch(eventId, batch.batch_id)); }
    catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  return <dialog ref={dialogRef} dir="rtl" className={styles.dialog} onClose={onDismiss}
    aria-label="ارسال پیام به هشتی‌نشین‌ها">
    <div className={styles.heading}>
      <div><small>{includeFinance ? "همراه با صورت‌حساب" : "پیام آزاد"}</small>
        <h2>ارسال پیام</h2>
        <p>بستر هر هشتی‌نشین را انتخاب کنید؛ می‌توانید برای یک نفر چند بستر را تیک بزنید.</p></div>
      <button type="button" className={styles.close} aria-label="بستن پنجره"
        onClick={() => dialogRef.current?.close()}>×</button>
    </div>
    {error && <p className="alert error" role="alert">{error}</p>}
    {batch ? <section className={styles.result} aria-label="نتیجهٔ نوبت ارسال">
      <div className={styles.resultHead}><div><h3>پیام‌ها در صف ارسال قرار گرفتند</h3>
        <p>«ارسال‌شده» به معنی خوانده‌شدن پیام نیست.</p></div>
        <Button type="button" className="secondary" disabled={busy}
          onClick={refreshBatch}>تازه‌سازی وضعیت</Button></div>
      <div className={styles.resultList}>{batch.deliveries.map((delivery) => {
        const recipient = selected.find(({ row }) => row.id === delivery.registration_id);
        return <div key={delivery.id} className={styles.resultItem}>
          <strong>{recipient ? `${recipient.row.first_name} ${recipient.row.last_name}` : "هشتی‌نشین"}</strong>
          <span>{channelLabel[delivery.channel]}</span>
          <b>{statusLabel[delivery.status] ?? delivery.status}</b>
        </div>;
      })}</div>
    </section> : <>
      <div className={styles.recipientHead}><div><h3>گیرنده‌ها و بستر ارسال</h3>
        <p>گزینه‌های خاموش برای آن هشتی‌نشین در دسترس نیستند.</p></div>
        <span>{persianDigits(String(selected.length))} هشتی‌نشین انتخاب‌شده</span></div>
      <div className={styles.recipientScroll}><table className={styles.recipientTable}>
        <thead><tr><th>هشتی‌نشین</th>{channels.map((channel) => <th key={channel}>
          <ColumnCheck channel={channel} recipients={selected} choices={choices}
            onToggle={toggleColumn} disabled={busy} />
        </th>)}</tr></thead>
        <tbody>{selected.map(({ row, option }) => <tr key={row.id}>
          <td><strong>{row.first_name} {row.last_name}</strong>
            <small dir="ltr">{persianDigits(row.phone)}</small>
            {includeFinance && <small>بدهی: {formatToman(row.debt)}</small>}</td>
          {channels.map((channel) => <td key={channel}>
            <input type="checkbox" className={styles.rowCheck}
              aria-label={`${channelLabel[channel]} برای ${row.first_name} ${row.last_name}`}
              title={option.channels[channel] ? channelLabel[channel] : "این بستر در دسترس نیست"}
              checked={Boolean(choices[row.id]?.includes(channel))}
              disabled={busy || !option.channels[channel]}
              onChange={(event) => toggleOne(row.id, channel, event.target.checked)} />
          </td>)}</tr>)}</tbody>
      </table></div>
      <div className={styles.editorHead}><div><h3>متن مشترک پیام</h3>
        <p>{includeFinance ? "خلاصهٔ مالی هر نفر هنگام ارسال جایگزین می‌شود." :
          "متن دلخواه یا لینک نظرسنجی را اینجا بنویسید."}</p></div>
        <span>{persianDigits(String(text.length))} / ۸۰۰</span></div>
      <textarea className={styles.editor} dir="rtl" rows={6} maxLength={800}
        aria-label="متن مشترک پیام" placeholder={includeFinance ? "در حال دریافت متن پیشنهادی…" :
          "مثلاً: سلام {نام}، خوشحال می‌شویم نظرت را دربارهٔ «{هشتی}» بدانیم…"}
        value={text} disabled={busy || loadingTemplate}
        onChange={(event) => { setText(event.target.value); setPreview(null); setError(""); }} />
      <p className={styles.tokenHint}>متغیرهای قابل استفاده: {"{نام}"}، {"{هشتی}"}
        {includeFinance && <>، {"{خلاصه_مالی}"}، {"{بدهی}"}، {"{لینک_پرداخت}"}</>}.
        لینک دلخواه را هم می‌توانید مستقیم در متن بگذارید. برای بولد کردن در ربات‌ها از **متن** استفاده کنید.</p>
      <div className={styles.summary}>
        <strong>{persianDigits(String(recipientCount))} نفر · {persianDigits(String(selections.length))} ارسال</strong>
        {channels.map((channel) => <span key={channel}>
          {channelLabel[channel]}: {persianDigits(String(counts[channel]))}</span>)}
      </div>
      {selections.length > recipientCount && <p className={styles.duplicateNote}>
        بعضی افراد بیش از یک بستر دارند و پیام را چند بار دریافت می‌کنند.</p>}
      <div className={styles.actions}><Button type="button" className="secondary"
        onClick={() => dialogRef.current?.close()}>انصراف</Button>
        <Button type="button" disabled={busy || loadingTemplate || !text.trim() || !selections.length}
          onClick={makePreview}>{busy ? "در حال بررسی…" : "بررسی پیام‌ها"}</Button></div>
      {preview && <section className={styles.preview} aria-label="پیش‌نمایش پیام‌ها">
        <div className={styles.previewHead}><h3>پیش‌نمایش نهایی</h3>
          <span>{persianDigits(String(preview.items.length))} پیام در {persianDigits(String(recipientCount))} نفر</span></div>
        <div className={styles.previewList}>{preview.items.map((item) => <details
          key={`${item.registration_id}:${item.channel}`} open={preview.items.length === 1}>
          <summary>{item.guest_name} · {kindLabel[item.kind]} · {channelLabel[item.channel]}</summary>
          <pre dir="rtl"><EventMessageBody text={item.body_text} /></pre>
          {item.sms_multipart_warning && <small>این پیامک ممکن است چندبخشی و پرهزینه‌تر باشد.</small>}
        </details>)}</div>
        {unknownHistory && <label className={styles.warningCheck}>
          <input type="checkbox" checked={ackUnknown}
            onChange={(event) => setAckUnknown(event.target.checked)} />
          می‌دانم وضعیت پیام قبلیِ دست‌کم یک نفر نامشخص است و ممکن است پیام تکراری دریافت کند.
        </label>}
        <div className={styles.actions}><Button type="button"
          disabled={busy || (unknownHistory && !ackUnknown) ||
            Date.now() >= Date.parse(preview.expires_at)} onClick={confirm}>
          تأیید و ارسال</Button></div>
      </section>}
    </>}
  </dialog>;
}
