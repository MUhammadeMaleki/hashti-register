"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError, errorMessage } from "@/lib/api";
import {
  availableChannels, channelLabel, eventMessagesApi, kindLabel,
  statusLabel, type MessageBatch, type MessageChannel, type MessageDelivery,
  type MessageKind, type MessageOption, type MessagePreview, type MessageSelection,
  type MessageTemplateDefaults,
} from "@/lib/event-messages";
import { formatToman, persianDigits } from "@/lib/format";
import type { FinancialRegistration } from "@/lib/registrations";
import { Button, Card } from "@/components/ui";
import { EventMessageBody } from "@/components/events/event-message-body";
import styles from "./event-message-panel.module.css";

type SelectedRow = {
  row: FinancialRegistration; option: MessageOption; choice: MessageSelection;
};
type LegacyMessageKind = Exclude<MessageKind, "custom">;

const when = (value: string | null) => value
  ? new Date(value).toLocaleString("fa-IR") : "—";

function statusText(status: string) {
  return statusLabel[status] ?? status;
}

function hasUnknownHistory(selected: SelectedRow[]) {
  return selected.some(({ row, choice }) =>
    (choice.kind !== "survey" && row.last_bill_message?.status === "unknown") ||
    (choice.kind !== "bill" && row.last_survey_message?.status === "unknown"));
}

const requiredTokens: Record<LegacyMessageKind, string[]> = {
  bill: ["{نام}", "{هشتی}", "{خلاصه_مالی}", "{بدهی}", "{لینک_پرداخت}"],
  survey: ["{نام}", "{هشتی}", "{لینک_نظرسنجی}"],
  combined: ["{نام}", "{هشتی}", "{خلاصه_مالی}", "{بدهی}",
    "{لینک_پرداخت}", "{لینک_نظرسنجی}"],
};

export function EventMessagePanel({ eventId, cancelled, selected, surveyUrl, surveyDomain,
  messageKind, onKindChange, onChoiceChange, onQueued, onSurveyChanged }: {
  eventId: number; cancelled: boolean; selected: SelectedRow[];
  surveyUrl: string | null; surveyDomain: string | null;
  messageKind: LegacyMessageKind; onKindChange: (kind: LegacyMessageKind) => void;
  onChoiceChange: (id: number, patch: Partial<Pick<MessageSelection, "kind" | "channel">>) => void;
  onQueued: () => void; onSurveyChanged: () => void;
}) {
  const [templates, setTemplates] = useState<MessageTemplateDefaults | null>(null);
  const [surveyDraft, setSurveyDraft] = useState(surveyUrl ?? "");
  const [preview, setPreview] = useState<MessagePreview | null>(null);
  const [batch, setBatch] = useState<MessageBatch | null>(null);
  const [previewNames, setPreviewNames] = useState<Record<number, string>>({});
  const [templateDrafts, setTemplateDrafts] = useState<Partial<Record<LegacyMessageKind, string>>>({});
  const [previewTemplate, setPreviewTemplate] = useState("");
  const [templateIssue, setTemplateIssue] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [ackUnknown, setAckUnknown] = useState(false);
  const selectionKey = selected.map(({ choice }) =>
    `${choice.registration_id}:${choice.kind}:${choice.channel}`).join("|");

  useEffect(() => { setSurveyDraft(surveyUrl ?? ""); }, [surveyUrl]);
  useEffect(() => {
    let active = true;
    eventMessagesApi.templates(eventId).then((value) => {
      if (active) setTemplates(value);
    }).catch((caught) => { if (active) setError(errorMessage(caught)); });
    return () => { active = false; };
  }, [eventId]);
  useEffect(() => {
    setPreview(null); setAckUnknown(false); setTemplateIssue(false);
  }, [selectionKey]);

  const unknownHistory = hasUnknownHistory(selected);
  const templateText = templateDrafts[messageKind] ?? templates?.shared?.[messageKind] ?? "";
  const previewDirty = Boolean(preview && templateText !== previewTemplate);

  async function saveSurvey() {
    setBusy(true); setError(""); setNotice("");
    try {
      await eventMessagesApi.updateSurveyLink(eventId, surveyDraft.trim() || null);
      setPreview(null);
      setNotice("لینک نظرسنجی ذخیره شد؛ گزینه‌های ارسال تازه‌سازی شدند.");
      onSurveyChanged();
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  async function makePreview() {
    if (!templates || selected.length === 0) return;
    setBusy(true); setError(""); setNotice(""); setBatch(null);
    try {
      const result = await eventMessagesApi.preview(eventId,
        selected.map(({ choice }) => choice), templates, templateText);
      setPreview(result);
      setTemplateIssue(false);
      setPreviewTemplate(templateText);
      setPreviewNames(Object.fromEntries(result.items.map((item) =>
        [item.registration_id, item.guest_name])));
    } catch (caught) {
      setTemplateIssue(caught instanceof ApiError && caught.status === 422 &&
        (caught.code.startsWith("message_template_") || caught.code === "survey_payment_claim" ||
          caught.code === "message_too_long" || caught.code === "request_failed"));
      setError(errorMessage(caught));
    }
    finally { setBusy(false); }
  }

  async function confirm() {
    if (!preview || previewDirty || (unknownHistory && !ackUnknown)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await eventMessagesApi.confirm(eventId, preview.batch_id);
      setBatch(result); setPreview(null);
      setNotice("نوبت تأیید و در صف قرار گرفت. نتیجهٔ واقعی را با تازه‌سازی وضعیت ببینید.");
      onQueued();
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) {
        setPreview(null);
        setError("اطلاعات مالی، کانال یا لینک تغییر کرده یا پیش‌نمایش منقضی شده است. پیش‌نمایش تازه بگیرید.");
      } else setError(errorMessage(caught));
    } finally { setBusy(false); }
  }

  async function refreshBatch() {
    if (!batch) return;
    setBusy(true); setError("");
    try { setBatch(await eventMessagesApi.batch(eventId, batch.batch_id)); }
    catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  function renderTemplateEditor() {
    return <div className={styles.templateEditorBox}>
      <div className={styles.templateEditorHead}>
        <strong>متن مشترک پیام</strong>
        <Button type="button" className="secondary" disabled={busy || cancelled || !templates}
          onClick={() => {
            setTemplateDrafts((current) => ({
              ...current, [messageKind]: templates?.shared?.[messageKind] ?? "",
            }));
            setError("");
          }}>بازگردانی متن پیش‌فرض</Button>
      </div>
      <label className={styles.sharedEditor}>ویرایش الگو
        <textarea dir="rtl" rows={8} disabled={busy || cancelled} maxLength={800}
          value={templateText} onChange={(event) => setTemplateDrafts((current) => ({
            ...current, [messageKind]: event.target.value,
          }))} />
      </label>
      <p className={styles.tokenHint}>متغیرهای لازم، هرکدام یک‌بار: {requiredTokens[messageKind].join("، ")}. نام، مبلغ و لینک هر نفر در پیش‌نمایش جایگزین می‌شوند.</p>
    </div>;
  }

  return <Card title="پیام‌رسانی این هشتی">
    <div className={styles.surveyBox}>
      <div><h3>لینک نظرسنجی</h3>
        <p className="muted">فقط لینک بیرونیِ HTTPS؛ پاسخ‌ها فعلاً داخل سامانه ثبت نمی‌شوند.</p></div>
      <div className={styles.surveyControls}>
        <label htmlFor="event-survey-url">نشانی فرم نظرسنجی</label>
        <div className={styles.surveyInputRow}>
          <input id="event-survey-url" type="url" dir="ltr" value={surveyDraft}
            placeholder="https://…" disabled={cancelled || busy}
            onChange={(event) => setSurveyDraft(event.target.value)} />
          <Button type="button" className="secondary" disabled={cancelled || busy ||
            surveyDraft.trim() === (surveyUrl ?? "")}
            onClick={saveSurvey}>ذخیرهٔ لینک</Button>
        </div>
        {surveyDomain && <small>دامنهٔ فعلی: <b dir="ltr">{surveyDomain}</b></small>}
      </div>
    </div>

    <div className={styles.sectionHead}>
      <div><h3>گیرندگان همین صفحه</h3><p className="muted">
        {persianDigits(String(selected.length))} نفر انتخاب شده‌اند. نوع و متن پیام برای همه یکی است؛ بستر هر نفر جدا انتخاب می‌شود.
      </p></div>
    </div>
    <div className={styles.messageSetup}>
      <label>نوع پیام برای همهٔ گیرندگان
        <select value={messageKind} disabled={busy || cancelled}
          onChange={(event) => onKindChange(event.target.value as LegacyMessageKind)}>
          <option value="bill">صورتحساب</option>
          <option value="survey">نظرسنجی</option>
          <option value="combined">صورتحساب و نظرسنجی</option>
        </select>
      </label>
      <p>با تغییر نوع، افرادِ فاقد شرایط آن از انتخاب خارج می‌شوند.</p>
    </div>
    {selected.length === 0 ? <p className={styles.empty}>
      از ستون «انتخاب» در جدول مالی، هشتی‌نشین‌های همین صفحه را انتخاب کنید.
    </p> : <div className={styles.selectedList}>{selected.map(({ row, option, choice }) =>
      <div key={row.id} className={styles.selectedRow}>
        <strong>{row.first_name} {row.last_name}</strong>
        <span className={styles.selectedDebt}>بدهی: {formatToman(row.debt)}</span>
        <label>بستر<select value={choice.channel} disabled={busy}
          onChange={(event) => onChoiceChange(row.id,
            { channel: event.target.value as MessageChannel })}>
          {availableChannels(option).map((channel) =>
            <option key={channel} value={channel}>{channelLabel[channel]}</option>)}
        </select></label>
      </div>)}</div>}

    {error && <p className="alert error" role="alert">{error}</p>}
    {templateIssue && !preview && selected.length > 0 && renderTemplateEditor()}
    {notice && <p className="alert success" role="status">{notice}</p>}
    {selected.length > 0 && <div className={styles.actions}>
      <Button type="button" disabled={cancelled || busy || !templates}
        onClick={() => makePreview()}>{busy ? "در حال بررسی…" :
          previewDirty ? "اعمال و بررسی ویرایش‌ها" : preview ? "ساخت پیش‌نمایش تازه" :
          "ساخت پیش‌نمایش پیام‌ها"}</Button>
    </div>}

    {preview && <section className={styles.preview} aria-label="پیش‌نمایش پیام‌ها">
      <div className={styles.sectionHead}><div><h3>پیش‌نمایش نهایی</h3>
        <p className="muted">تا {when(preview.expires_at)} معتبر است. الگوی مشترک را ویرایش و سپس پیش‌نمایش تازه بسازید.</p></div>
        <div className={styles.counts}>
          {(["telegram", "bale", "sms"] as const).map((channel) =>
            <span key={channel}>{channelLabel[channel]}: {persianDigits(String(preview.channel_counts[channel]))}</span>)}
        </div>
      </div>
      {renderTemplateEditor()}
      {previewDirty && <div className={styles.actions}>
        <Button type="button" disabled={busy || cancelled}
          onClick={() => makePreview()}>اعمال و بررسی ویرایش‌ها</Button>
      </div>}
      <div className={styles.previewList}>{preview.items.map((item) => <details
        key={item.registration_id} className={styles.previewItem} open={preview.items.length === 1}>
        <summary>{item.guest_name} · {kindLabel[item.kind]} · {channelLabel[item.channel]}
          {item.finance && <span>بدهی {formatToman(item.finance.debt)}</span>}</summary>
        <pre dir="rtl"><EventMessageBody text={item.body_text} /></pre>
        {item.sms_multipart_warning && <small className={styles.warning}>
          پیامک ممکن است {persianDigits(String(item.sms_segments_estimate ?? 0))} بخش و هزینهٔ بیشتر داشته باشد.
        </small>}
      </details>)}</div>
      {unknownHistory && <label className={styles.acknowledge}>
        <input type="checkbox" checked={ackUnknown}
          onChange={(event) => setAckUnknown(event.target.checked)} />
        می‌دانم نتیجهٔ پیام قبلیِ دست‌کم یک نفر نامشخص است و ارسال دوباره ممکن است پیام تکراری بسازد.
      </label>}
      {previewDirty && <p className={styles.editWarning}>الگو تغییر کرده است؛ پیش از تأیید، «اعمال و بررسی ویرایش‌ها» را بزنید.</p>}
      <div className={styles.actions}><Button type="button" disabled={busy || previewDirty ||
        (unknownHistory && !ackUnknown) || Date.now() >= Date.parse(preview.expires_at)}
        onClick={confirm}>تأیید و قرار دادن در صف</Button></div>
    </section>}

    {batch && <section className={styles.result} aria-label="نتیجهٔ نوبت ارسال">
      <div className={styles.sectionHead}><div><h3>نوبت شمارهٔ {persianDigits(String(batch.batch_id))}</h3>
        <p className="muted">وضعیت هر نفر مستقل ثبت می‌شود؛ «ارسال‌شده» به معنی خوانده‌شدن نیست.</p></div>
        <Button type="button" className="secondary" disabled={busy}
          onClick={refreshBatch}>تازه‌سازی وضعیت</Button></div>
      <div className={styles.resultList}>{batch.deliveries.map((delivery) =>
        <div key={delivery.id} className={styles.resultRow}>
          <strong>{previewNames[delivery.registration_id] ??
            `هشتی‌نشین ${persianDigits(String(delivery.registration_id))}`}</strong>
          <span>{kindLabel[delivery.kind]} · {channelLabel[delivery.channel]}</span>
          <span className={styles.status} data-status={delivery.status}>
            {statusText(delivery.status)}</span>
          {delivery.last_error && <small>کد خطا: {persianDigits(delivery.last_error)}</small>}
        </div>)}</div>
    </section>}
  </Card>;
}

export function EventMessageHistory({ eventId, row, onDismiss }: {
  eventId: number; row: FinancialRegistration; onDismiss: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [items, setItems] = useState<MessageDelivery[]>([]);
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);
  useEffect(() => {
    let active = true;
    setLoading(true);
    eventMessagesApi.history(eventId, row.id, offset).then((result) => {
      if (active) { setItems(result.items); setError(""); }
    }).catch((caught) => { if (active) setError(errorMessage(caught)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [eventId, row.id, offset, revision]);
  return <dialog ref={dialogRef} className={styles.historyDialog} dir="rtl"
    onClose={onDismiss} aria-label={`تاریخچهٔ پیام‌های ${row.first_name} ${row.last_name}`}>
    <div className={styles.sectionHead}><div><h3>تاریخچهٔ پیام‌های {row.first_name} {row.last_name}</h3>
      <p className="muted">متن، مبلغ و نتیجهٔ هر ارسال، تصویر همان زمان هستند.</p></div>
      <button type="button" className={styles.close} aria-label="بستن"
        onClick={() => dialogRef.current?.close()}>×</button></div>
    {error && <p className="alert error" role="alert">{error}</p>}
    {loading && <p role="status">در حال دریافت تاریخچه…</p>}
    {!loading && items.length === 0 && !error && <p className="muted">پیامی ثبت نشده است.</p>}
    <div className={styles.historyList}>{items.map((item) =>
      <details key={item.id} className={styles.historyItem}>
        <summary><strong>{kindLabel[item.kind]} · {channelLabel[item.channel]}</strong>
          <span>{statusText(item.status)} · {when(item.created_at)}</span></summary>
        <div className={styles.historyBody}>
          {item.finance_snapshot && <p>بدهی ثبت‌شده: {formatToman(item.finance_snapshot.debt)}</p>}
          {item.sms_destination && <p>مقصد پیامک: {persianDigits(item.sms_destination)}</p>}
          <pre dir="rtl"><EventMessageBody text={item.body_text} /></pre>
          {item.provider_message_id && <p>شناسهٔ سرویس: {persianDigits(item.provider_message_id)}</p>}
          {item.last_error && <p>کد خطا: {persianDigits(item.last_error)}</p>}
          {item.attempts.map((attempt) => <small key={attempt.attempt_number}>
            تلاش {persianDigits(String(attempt.attempt_number))}: {statusText(attempt.outcome)}، {when(attempt.started_at)}
          </small>)}
        </div>
      </details>)}</div>
    <div className={styles.actions}>
      {offset > 0 && <Button type="button" className="secondary"
        onClick={() => setOffset(Math.max(0, offset - 50))}>قبلی</Button>}
      {items.length === 50 && <Button type="button" className="secondary"
        onClick={() => setOffset(offset + 50)}>بعدی</Button>}
      <Button type="button" className="secondary" disabled={loading}
        onClick={() => setRevision((value) => value + 1)}>تازه‌سازی</Button>
    </div>
  </dialog>;
}
