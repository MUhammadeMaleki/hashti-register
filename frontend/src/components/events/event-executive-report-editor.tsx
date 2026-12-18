"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import {
  eventsApi,
  type ExecutiveQuality,
  type ExecutiveReport,
  type ExecutiveReportItem,
} from "@/lib/events";
import styles from "./event-executive-report-editor.module.css";

const sections: Array<[keyof ExecutiveReport, string]> = [
  ["media_execution", "اجرای رسانه"],
  ["media_playback", "پخش رسانه"],
  ["participants_quality", "کیفیت هشتی‌نشین‌ها"],
  ["conversation_quality", "کیفیت گفت‌وگو"],
  ["cafe_quality", "کیفیت کافه"],
  ["facilitation_quality", "کیفیت تسهیلگری"],
];

const qualityOptions: Array<[ExecutiveQuality, string]> = [
  ["very_good", "خیلی خوب"],
  ["good", "خوب"],
  ["average", "متوسط"],
  ["bad", "بد"],
  ["very_bad", "خیلی بد"],
];

const LEGACY_QUALITY_MAP: Record<string, ExecutiveQuality> = {
  desirable: "good",
  undesirable: "bad",
};

const blankItem = (): ExecutiveReportItem => ({ text: "", quality: null });
const blankReport = (): ExecutiveReport => ({
  media_execution: blankItem(),
  media_playback: blankItem(),
  participants_quality: blankItem(),
  conversation_quality: blankItem(),
  cafe_quality: blankItem(),
  facilitation_quality: blankItem(),
});

function normalizeReport(raw?: Partial<ExecutiveReport> | null): ExecutiveReport {
  const base = blankReport();
  if (!raw) return base;
  for (const [key] of sections) {
    const item = raw[key];
    if (!item) continue;
    const rawQ = item.quality as string | null | undefined;
    const mappedQ = rawQ ? ((LEGACY_QUALITY_MAP[rawQ] ?? rawQ) as ExecutiveQuality) : null;
    base[key] = { text: item.text ?? "", quality: mappedQ };
  }
  return base;
}

export function EventExecutiveReportEditor({ eventId, initialReport, cancelled }: {
  eventId: number; initialReport?: ExecutiveReport | null; cancelled: boolean;
}) {
  const [report, setReport] = useState<ExecutiveReport>(() => normalizeReport(initialReport));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    setReport(normalizeReport(initialReport));
    setMessage(""); setError("");
  }, [eventId, initialReport]);

  function change(key: keyof ExecutiveReport, patch: Partial<ExecutiveReportItem>) {
    setReport((previous) => ({ ...previous, [key]: { ...previous[key], ...patch } }));
    setMessage("");
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || cancelled) return;
    setBusy(true); setMessage(""); setError("");
    try {
      const saved = await eventsApi.saveExecutiveReport(eventId, report);
      setReport(normalizeReport(saved));
      setMessage("گزارش اجرایی ذخیره شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  return <Card title="گزارش اجرایی هشتی"><form className={styles.form} onSubmit={save}>
    <p className={styles.hint}>این گزارش فقط برای دبیران و مدیران است و در صفحهٔ عمومی هشتی نمایش داده نمی‌شود.</p>
    <div className={styles.sections}>{sections.map(([key, title]) =>
      <section className={styles.section} key={key} aria-labelledby={`executive-${key}`}>
        <h3 id={`executive-${key}`}>{title}</h3>
        <div className={styles.fields}>
          <div className="field"><label htmlFor={`executive-text-${key}`}>توضیحات</label>
            <textarea id={`executive-text-${key}`} rows={4} maxLength={5000}
              value={report[key].text} disabled={busy || cancelled}
              onChange={(event) => change(key, { text: event.target.value })} /></div>
          <div className="field"><label htmlFor={`executive-quality-${key}`}>کیفیت</label>
            <select id={`executive-quality-${key}`} value={report[key].quality ?? ""}
              disabled={busy || cancelled} onChange={(event) => change(key, {
                quality: (event.target.value || null) as ExecutiveReportItem["quality"],
              })}>
              <option value="">انتخاب نشده</option>
              {qualityOptions.map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select></div>
        </div>
      </section>)}</div>
    {error && <p className={styles.error} role="alert">{error}</p>}
    {message && <p className={styles.success} role="status">{message}</p>}
    <Button className="primary" type="submit" disabled={busy || cancelled}>
      {busy ? "در حال ذخیره…" : "ذخیره"}</Button>
  </form></Card>;
}
