import type { EventGalleryImage } from "@/lib/events";
import styles from "./event-gallery-section.module.css";

export function EventGallerySection({ images }: { images?: EventGalleryImage[] }) {
  if (!images?.length) return null;
  const total = images.length.toLocaleString("fa-IR");

  return <section className={styles.gallery} aria-labelledby="event-gallery-title">
    <span className={styles.pattern} aria-hidden="true" />
    <span className={styles.ring} aria-hidden="true" />
    <div className={styles.marks} aria-hidden="true">{Array.from({ length: 10 }, (_, index) =>
      <span key={index} />)}</div>
    <div className={styles.header}>
      <span className={styles.logo} aria-hidden="true"><span /></span>
      <div><p>تصاویر رویداد</p><h2 id="event-gallery-title">قاب‌های هشتی</h2></div>
    </div>
    <div className={styles.strip} role="region" aria-label="اسلایدر قاب‌های هشتی"
      tabIndex={0}>
      <div className={styles.row}>
        <span className={styles.line} aria-hidden="true" />
        {images.map((image, index) => {
          const variant = image.id % 3;
          return <div key={image.id} className={`${styles.frame} ${styles[`variant${variant}`]}`}>
            <span className={styles.clip} aria-hidden="true"><span /></span>
            <div className={styles.photo}>
              <img src={image.image_url} loading="lazy"
                alt={`قاب ${String(index + 1).replace(/\d/g, (digit) => "۰۱۲۳۴۵۶۷۸۹"[Number(digit)])} از ${total} هشتی`} />
            </div>
            <div className={styles.frameFooter}>
              <span className={styles.frameMotif} aria-hidden="true" />
              <span>{(index + 1).toLocaleString("fa-IR")} / {total}</span>
            </div>
          </div>;
        })}
      </div>
    </div>
    <div className={styles.footer}>
      <span><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M19 12H5M11 6l-6 6 6 6" /></svg>بکشید تا ورق بزنید</span>
      <span>{total} قاب</span>
    </div>
  </section>;
}
