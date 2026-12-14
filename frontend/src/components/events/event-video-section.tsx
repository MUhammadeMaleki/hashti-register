import type { EventVideo } from "@/lib/events";
import styles from "./event-video-section.module.css";

function youtubeUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password ||
      !["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"].includes(url.hostname))
      return null;
    return url.href;
  } catch { return null; }
}

function videoDuration(seconds: number): string {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remaining = seconds % 60;
  const raw = hours > 0 ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remaining)
    .padStart(2, "0")}` : `${minutes}:${String(remaining).padStart(2, "0")}`;
  return raw.replace(/\d/g, (digit) => "۰۱۲۳۴۵۶۷۸۹"[Number(digit)]);
}

function PlayIcon() {
  return <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M7 4.5v15l13-7.5z" /></svg>;
}

export function EventVideoSection({ video }: { video?: EventVideo }) {
  const url = youtubeUrl(video?.url ?? null);
  if (!url) return null;
  const title = video?.title?.trim();
  const summary = video?.summary?.trim();
  const duration = video?.duration_seconds;

  return <section className={styles.card} aria-label="ویدئوی هشتی">
    <div className={styles.main}>
      <a href={url} target="_blank" rel="noopener noreferrer" className={styles.thumbnail}
        aria-label={title ? `تماشای ${title} در یوتیوب` : "تماشای ویدئوی هشتی در یوتیوب"}>
        {video?.image_url ? <img src={video.image_url} alt="" /> :
          <span className={styles.placeholder}>تصویر ویدئوی هشتی</span>}
        <span className={styles.playOverlay}><span className={styles.playCircle}>
          <PlayIcon /></span></span>
        {duration !== null && duration !== undefined && <span className={styles.duration}>
          {videoDuration(duration)}</span>}
      </a>
      {(title || summary) && <div className={styles.copy}>
        <p className={styles.kicker}>ویدئو</p>
        {title && <h2>{title}</h2>}
        {summary && <p className={styles.summary}>{summary}</p>}
      </div>}
    </div>
    <div className={styles.stub}>
      <a href={url} target="_blank" rel="noopener noreferrer" className={styles.youtube}>
        <svg viewBox="0 0 26 20" aria-hidden="true"><rect x="1" y="1" width="24" height="18"
          rx="6" fill="#fff" /><path d="M10.5 6l6 4-6 4z" fill="#0e1b2e" /></svg>
        تماشا در یوتیوب</a>
      <span>در تب جدید باز می‌شود</span>
    </div>
  </section>;
}
