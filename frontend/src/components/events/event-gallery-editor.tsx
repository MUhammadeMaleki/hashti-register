"use client";

import { useState } from "react";
import { Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { eventsApi, type EventGalleryImage } from "@/lib/events";
import styles from "./event-gallery-editor.module.css";

type UploadStatus = { name: string; state: "pending" | "done" | "failed"; error?: string };

export function EventGalleryEditor({ eventId, initialImages = [], cancelled }: {
  eventId: number; initialImages?: EventGalleryImage[]; cancelled: boolean;
}) {
  const [images, setImages] = useState(initialImages);
  const [statuses, setStatuses] = useState<UploadStatus[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function upload(files: File[]) {
    if (!files.length || busy || cancelled) return;
    setBusy(true); setError(""); setNotice("");
    setStatuses(files.map((file) => ({ name: file.name, state: "pending" })));
    let failed = 0;
    try {
      const uploaded = await eventsApi.uploadGalleryImagesWithProgress(
        eventId, files, (file, completed, _total, uploadError) => {
          if (uploadError) failed += 1;
          setStatuses((previous) => previous.map((item, index) => index === completed - 1 ? {
            name: file.name, state: uploadError ? "failed" : "done",
            error: uploadError ? file.size > 5 * 1024 * 1024 ?
              "حجم فایل بیشتر از ۵ مگابایت است." : errorMessage(uploadError) : undefined,
          } : item));
        },
      );
      if (uploaded.length) setImages(uploaded);
      setNotice(`${(files.length - failed).toLocaleString("fa-IR")} عکس پردازش شد${failed ? `؛ ${failed.toLocaleString("fa-IR")} عکس ناموفق بود.` : "."}`);
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  async function remove(image: EventGalleryImage) {
    if (busy || cancelled || !window.confirm("این عکس از قاب‌های هشتی حذف شود؟")) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await eventsApi.removeGalleryImage(eventId, image.id);
      setImages((previous) => previous.filter((item) => item.id !== image.id));
      setNotice("عکس حذف شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  const completed = statuses.filter((item) => item.state !== "pending").length;
  return <Card title="قاب‌های هشتی"><div className={styles.wrap}>
    <p className={styles.hint}>چند عکس را هم‌زمان انتخاب کنید. قاب و ترتیب نمایش خودکار است؛ تعداد کل عکس‌ها محدود نیست.</p>
    <div className="field"><label htmlFor="event-gallery-files">عکس‌های هشتی</label>
      <input id="event-gallery-files" type="file" multiple
        accept="image/jpeg,image/png,image/webp,image/heic,image/heif"
        disabled={busy || cancelled} onChange={(event) => {
          const selected = Array.from(event.target.files ?? []);
          event.target.value = "";
          if (selected.length) void upload(selected);
        }} />
      <small>JPG، PNG، WebP یا HEIC/HEIF؛ هر عکس حداکثر ۵ مگابایت. انتخاب عکس‌ها بارگذاری را خودکار شروع می‌کند.</small></div>
    {statuses.length > 0 && <div className={styles.progress} role="status" aria-live="polite">
      <p>{completed.toLocaleString("fa-IR")} از {statuses.length.toLocaleString("fa-IR")} بررسی شد</p>
      <progress max={statuses.length} value={completed} />
      <ul>{statuses.map((status, index) => <li key={`${status.name}-${index}`}>
        <span className={styles.fileName}>{status.name}</span>
        <span>{status.state === "done" ? "انجام شد" : status.state === "failed" ?
          `ناموفق: ${status.error}` : "در انتظار…"}</span>
      </li>)}</ul>
    </div>}
    {error && <p className={styles.error} role="alert">{error}</p>}
    {notice && <p className={styles.success} role="status">{notice}</p>}
    {images.length > 0 && <div className={styles.saved}>
      <h3>عکس‌های ثبت‌شده ({images.length.toLocaleString("fa-IR")})</h3>
      <div className={styles.grid}>{images.map((image, index) => <div className={styles.item}
        key={image.id}>
        <img src={image.image_url} alt={`عکس ${index + 1} هشتی`} loading="lazy" />
        <div><span>{(index + 1).toLocaleString("fa-IR")}</span>
          <Button type="button" className="secondary" disabled={busy || cancelled}
            onClick={() => remove(image)}>حذف عکس</Button></div>
      </div>)}</div>
    </div>}
  </div></Card>;
}
