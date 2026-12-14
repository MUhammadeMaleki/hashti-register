"use client";

import { useState, type FormEvent } from "react";
import { Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { eventsApi, type EventRelatedItem } from "@/lib/events";
import styles from "./event-related-editor.module.css";

type Draft = { title: string; summary: string; url: string };
const emptyDraft: Draft = { title: "", summary: "", url: "" };

function validUrl(value: string): boolean {
  try {
    const url = new URL(value);
    const local = ["localhost", "127.0.0.1"].includes(url.hostname);
    return !url.username && !url.password && (url.protocol === "https:" ||
      (local && url.protocol === "http:"));
  } catch { return false; }
}

export function EventRelatedEditor({ eventId, initialItems = [], cancelled }: {
  eventId: number; initialItems?: EventRelatedItem[]; cancelled: boolean;
}) {
  const [items, setItems] = useState(initialItems);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  function openNew() {
    setEditingId(null); setDraft(emptyDraft); setFile(null);
    setFormOpen(true); setError(""); setNotice("");
  }

  function openEdit(item: EventRelatedItem) {
    setEditingId(item.id);
    setDraft({ title: item.title, summary: item.summary ?? "", url: item.url });
    setFile(null); setFormOpen(true); setError(""); setNotice("");
  }

  function upsert(item: EventRelatedItem) {
    setItems((previous) => previous.some((current) => current.id === item.id) ?
      previous.map((current) => current.id === item.id ? item : current) : [...previous, item]);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || cancelled) return;
    const title = draft.title.trim();
    const url = draft.url.trim();
    if (!title) { setError("عنوان مطلب را وارد کنید."); return; }
    if (!validUrl(url)) { setError("لینک مطلب باید HTTPS و معتبر باشد."); return; }
    if (file && file.size > 5 * 1024 * 1024) {
      setError("حجم عکس باید حداکثر ۵ مگابایت باشد."); return;
    }
    setBusy(true); setError(""); setNotice("");
    try {
      const body = { title, summary: draft.summary.trim() || null, url };
      let item = editingId === null ? await eventsApi.addRelated(eventId, body) :
        await eventsApi.updateRelated(eventId, editingId, body);
      upsert(item);
      setEditingId(item.id);
      if (file) {
        try {
          item = await eventsApi.uploadRelatedImage(eventId, item.id, file);
          upsert(item); setFile(null);
        } catch (caught) {
          setError(`متن و لینک ذخیره شد، اما عکس بارگذاری نشد: ${errorMessage(caught)}. دوباره عکس را انتخاب و ذخیره کنید.`);
          return;
        }
      }
      setFormOpen(false); setNotice("مطلب ذخیره شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  async function remove(item: EventRelatedItem) {
    if (busy || cancelled || !window.confirm(`مطلب «${item.title}» حذف شود؟`)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await eventsApi.removeRelated(eventId, item.id);
      setItems((previous) => previous.filter((current) => current.id !== item.id));
      if (editingId === item.id) { setFormOpen(false); setEditingId(null); }
      setNotice("مطلب حذف شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  async function removeImage(item: EventRelatedItem) {
    if (busy || cancelled || !window.confirm("عکس این مطلب حذف شود؟")) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await eventsApi.removeRelatedImage(eventId, item.id);
      upsert({ ...item, image_url: null }); setNotice("عکس مطلب حذف شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  const editingItem = items.find((item) => item.id === editingId);
  return <Card><div className={styles.heading}><h2>بیشتر بخوانید</h2>
    <Button type="button" className={`secondary ${styles.addButton}`} disabled={busy || cancelled}
      aria-label="اضافه کردن محتوا" title="اضافه کردن محتوا"
      onClick={openNew}>+</Button></div><div className={styles.wrap}>
    <p className={styles.hint}>برای این هشتی هر تعداد مطلب خواستید معرفی کنید. مطلبِ بدون عکس تا تکمیل تصویر در صفحهٔ عمومی نشان داده نمی‌شود.</p>
    {formOpen && <form className={styles.form} onSubmit={save}>
      <h3>{editingId === null ? "مطلب تازه" : "ویرایش مطلب"}</h3>
      <div className="field"><label htmlFor="related-title">عنوان</label>
        <input id="related-title" maxLength={255} required value={draft.title}
          disabled={busy || cancelled} onChange={(event) => setDraft((previous) => ({
            ...previous, title: event.target.value,
          }))} /></div>
      <div className="field"><label htmlFor="related-summary">توضیح مختصر</label>
        <textarea id="related-summary" rows={3} maxLength={2000} value={draft.summary}
          disabled={busy || cancelled} onChange={(event) => setDraft((previous) => ({
            ...previous, summary: event.target.value,
          }))} /></div>
      <div className="field"><label htmlFor="related-url">لینک مطلب</label>
        <input id="related-url" type="url" maxLength={2048} required dir="ltr"
          placeholder="https://example.com/article" value={draft.url}
          disabled={busy || cancelled} onChange={(event) => setDraft((previous) => ({
            ...previous, url: event.target.value,
          }))} /></div>
      <div className="field"><label htmlFor="related-image">عکس</label>
        <input id="related-image" type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif"
          disabled={busy || cancelled} onChange={(event) => {
            setFile(event.target.files?.[0] ?? null); event.target.value = "";
          }} />
        <small>تا ۵ مگابایت؛ عکس داخل قاب طاقی نمایش داده می‌شود.</small></div>
      {editingItem?.image_url && <div className={styles.currentImage}>
        <img src={editingItem.image_url} alt={`عکس ${editingItem.title}`} />
        <Button type="button" className="secondary" disabled={busy || cancelled}
          onClick={() => removeImage(editingItem)}>حذف عکس فعلی</Button>
      </div>}
      {file && <p className={styles.hint}>عکس انتخاب‌شده: {file.name}</p>}
      <div className={styles.actions}>
        <Button type="submit" className="primary" disabled={busy || cancelled}>
          {busy ? "در حال ذخیره…" : "ذخیره مطلب"}</Button>
        <Button type="button" className="secondary" disabled={busy}
          onClick={() => { setFormOpen(false); setError(""); }}>انصراف</Button>
      </div>
    </form>}
    {error && <p className={styles.error} role="alert">{error}</p>}
    {notice && <p className={styles.success} role="status">{notice}</p>}
    {items.length > 0 && <div className={styles.list}>{items.map((item) => <div key={item.id}
      className={styles.item}>
      <div className={styles.thumb}>{item.image_url ?
        <img src={item.image_url} alt="" loading="lazy" /> : <span>بدون عکس</span>}</div>
      <div className={styles.itemText}><h3>{item.title}</h3>
        {!item.image_url && <span className={styles.pending}>در انتظار عکس؛ منتشر نشده</span>}
        {item.summary && <p>{item.summary}</p>}
        <small dir="ltr">{item.url}</small></div>
      <div className={styles.itemActions}>
        <Button type="button" className="secondary" disabled={busy || cancelled}
          onClick={() => openEdit(item)}>ویرایش</Button>
        <Button type="button" className="secondary" disabled={busy || cancelled}
          onClick={() => remove(item)}>حذف</Button>
      </div>
    </div>)}</div>}
  </div></Card>;
}
