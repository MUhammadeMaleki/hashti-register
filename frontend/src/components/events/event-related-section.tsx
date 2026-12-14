import type { EventRelatedItem } from "@/lib/events";
import styles from "./event-related-section.module.css";

function safeUrl(value: string): string | null {
  try {
    const url = new URL(value);
    const local = ["localhost", "127.0.0.1"].includes(url.hostname);
    if (url.username || url.password || !(url.protocol === "https:" ||
      (local && url.protocol === "http:"))) return null;
    return url.href;
  } catch { return null; }
}

export function EventRelatedSection({ items }: { items?: EventRelatedItem[] }) {
  const visible = items?.map((item) => ({ item, url: safeUrl(item.url) }))
    .filter((entry): entry is { item: EventRelatedItem; url: string } =>
      Boolean(entry.url && entry.item.title.trim() && entry.item.image_url)) ?? [];
  if (!visible.length) return null;

  return <section className={styles.section} aria-labelledby="event-related-title">
    <span className={styles.label}>بیشتر بخوانید</span>
    <h2 id="event-related-title">مقاله‌های <span>مرتبط</span></h2>
    <div className={styles.grid}>{visible.map(({ item, url }, index) =>
      <a key={item.id} href={url} target="_blank" rel="noopener noreferrer"
        className={`${styles.card} ${index % 3 === 1 ? styles.stagger : ""}`}>
        <div className={`${styles.imageShell} ${styles[`color${item.id % 3}`]}`}>
          <span className={styles.back} aria-hidden="true" />
          <div className={styles.image}>
            <img src={item.image_url!} alt="" loading="lazy" />
          </div>
          <span className={styles.arrow} aria-hidden="true"><svg viewBox="0 0 24 24"
            fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round"
            strokeLinejoin="round"><path d="M19 12H5M11 6l-6 6 6 6" /></svg></span>
        </div>
        <div className={styles.copy}><h3>{item.title}</h3>
          {item.summary && <p>{item.summary}</p>}</div>
      </a>,
    )}</div>
  </section>;
}
