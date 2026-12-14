"use client";

import { useState, type FormEvent } from "react";
import { Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { eventsApi, type EventVideo } from "@/lib/events";
import { latinDigits, persianDigits } from "@/lib/format";
import styles from "./event-video-editor.module.css";

function displayDuration(value: number | null): string {
  if (value === null) return "";
  const hours = Math.floor(value / 3600);
  const minutes = Math.floor((value % 3600) / 60);
  const seconds = value % 60;
  return persianDigits(hours > 0 ? `${hours}:${String(minutes).padStart(2, "0")}:${String(seconds)
    .padStart(2, "0")}` : `${minutes}:${String(seconds).padStart(2, "0")}`);
}

function parseDuration(value: string): number | null | undefined {
  const trimmed = latinDigits(value.trim());
  if (!trimmed) return null;
  const parts = trimmed.split(":");
  if (parts.length < 2 || parts.length > 3 || parts.some((part) => !/^\d{1,3}$/.test(part)))
    return undefined;
  const numbers = parts.map(Number);
  if (numbers.slice(1).some((part) => part > 59)) return undefined;
  const seconds = numbers.reduce((sum, part) => sum * 60 + part, 0);
  return seconds <= 864000 ? seconds : undefined;
}

function validYouTube(value: string): boolean {
  if (!value) return true;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password &&
      ["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"].includes(url.hostname);
  } catch { return false; }
}

export function EventVideoEditor({ eventId, initialVideo, cancelled }: {
  eventId: number; initialVideo?: EventVideo; cancelled: boolean;
}) {
  const [title, setTitle] = useState(initialVideo?.title ?? "");
  const [summary, setSummary] = useState(initialVideo?.summary ?? "");
  const [url, setUrl] = useState(initialVideo?.url ?? "");
  const [duration, setDuration] = useState(displayDuration(initialVideo?.duration_seconds ?? null));
  const [imageUrl, setImageUrl] = useState(initialVideo?.image_url ?? null);
  const [uploadingName, setUploadingName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || cancelled) return;
    const seconds = parseDuration(duration);
    if (seconds === undefined) { setError("مدت ویدئو را به شکل دقیقه:ثانیه یا ساعت:دقیقه:ثانیه بنویسید."); return; }
    if (!validYouTube(url.trim())) { setError("لینک ویدئو باید HTTPS و متعلق به یوتیوب باشد."); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      const saved = await eventsApi.saveVideo(eventId, {
        title: title.trim() || null, summary: summary.trim() || null,
        duration_seconds: seconds, url: url.trim() || null,
      });
      setTitle(saved.title ?? ""); setSummary(saved.summary ?? "");
      setUrl(saved.url ?? ""); setDuration(displayDuration(saved.duration_seconds));
      setNotice("اطلاعات ویدئو ذخیره شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  async function upload(file: File) {
    if (busy || cancelled) return;
    if (file.size > 5 * 1024 * 1024) { setError("حجم تصویر نباید بیشتر از ۵ مگابایت باشد."); return; }
    setUploadingName(file.name);
    setBusy(true); setError(""); setNotice("");
    try {
      const saved = await eventsApi.uploadVideoImage(eventId, file);
      setImageUrl(saved.image_url ? `${saved.image_url}?v=${Date.now()}` : null);
      setNotice("تصویر ویدئو بارگذاری شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); setUploadingName(""); }
  }

  async function removeImage() {
    if (busy || cancelled) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await eventsApi.removeVideoImage(eventId);
      setImageUrl(null); setNotice("تصویر ویدئو حذف شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  return <Card title="ویدئوی هشتی"><div className={styles.wrap}>
    <p className={styles.hint}>این بخش پس از برگزاری تکمیل می‌شود. بدون لینک یوتیوب، کارت ویدئو در صفحهٔ هشتی نمایش داده نمی‌شود.</p>
    <form className={styles.form} onSubmit={save}>
      <div className="field"><label htmlFor="event-video-title">عنوان ویدئو</label>
        <input id="event-video-title" maxLength={255} value={title} disabled={busy || cancelled}
          onChange={(event) => setTitle(event.target.value)} /></div>
      <div className="field"><label htmlFor="event-video-summary">خلاصه</label>
        <textarea id="event-video-summary" maxLength={2000} rows={3} value={summary}
          disabled={busy || cancelled} onChange={(event) => setSummary(event.target.value)} /></div>
      <div className={styles.row}>
        <div className="field"><label htmlFor="event-video-duration">مدت ویدئو</label>
          <input id="event-video-duration" inputMode="text" dir="ltr"
            placeholder="۱۲:۳۰ یا ۱:۱۲:۳۰" value={duration} disabled={busy || cancelled}
            onChange={(event) => setDuration(event.target.value)} /></div>
        <div className="field"><label htmlFor="event-video-url">لینک یوتیوب</label>
          <input id="event-video-url" type="url" maxLength={2048} dir="ltr"
            placeholder="https://www.youtube.com/watch?v=..." value={url}
            disabled={busy || cancelled} onChange={(event) => setUrl(event.target.value)} /></div>
      </div>
      <div className={styles.imageArea}>
      <div className="field"><label htmlFor="event-video-image">تصویر بندانگشتی افقی ویدئو</label>
        <input id="event-video-image" type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif"
          disabled={busy || cancelled} onChange={(event) => {
            const selected = event.target.files?.[0];
            event.target.value = "";
            if (selected) void upload(selected);
          }} />
        <small>JPG، PNG، WebP یا HEIC/HEIF؛ حداکثر ۵ مگابایت. پس از انتخاب، تصویر خودکار بارگذاری می‌شود و به‌صورت ۱۶:۹ نمایش داده می‌شود.</small></div>
      {uploadingName && <p className={styles.uploading} role="status">در حال بارگذاری «{uploadingName}»…</p>}
      {imageUrl && <div className={styles.preview}><img src={imageUrl} alt="تصویر ویدئوی هشتی" />
        <Button type="button" className="secondary" disabled={busy || cancelled}
          onClick={removeImage}>حذف تصویر</Button></div>}
      </div>
      <Button className="primary" type="submit" disabled={busy || cancelled}>
        {busy ? "لطفاً صبر کنید…" : "ذخیره"}</Button>
    </form>
    {error && <p className={styles.error} role="alert">{error}</p>}
    {notice && <p className={styles.success} role="status">{notice}</p>}
  </div></Card>;
}
