"use client";

import { useEffect, useRef, useState } from "react";
import type { EventReport, ReportBlock, ReportSpan } from "@/lib/events";
import styles from "./event-report-section.module.css";

const speeds = [1, 1.25, 1.5, 2, 0.75];
const waveHeights = [8, 17, 12, 26, 13, 30, 19, 10, 23, 15, 27, 11, 20, 9, 28, 16, 25, 12];

function audioTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "۰۰:۰۰";
  const whole = Math.floor(seconds);
  const value = `${Math.floor(whole / 60).toString().padStart(2, "0")}:${(whole % 60)
    .toString().padStart(2, "0")}`;
  return value.replace(/\d/g, (digit) => "۰۱۲۳۴۵۶۷۸۹"[Number(digit)]);
}

function AudioPlayer({ url }: { url: string }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(0);
  const [speed, setSpeed] = useState(0);
  const [error, setError] = useState("");
  const progress = duration > 0 && Number.isFinite(duration)
    ? Math.min(1, Math.max(0, position / duration)) : 0;
  const filledBars = Math.floor(progress * waveHeights.length);

  useEffect(() => {
    const element = audio.current;
    return () => { element?.pause(); };
  }, [url]);

  async function toggle() {
    if (!audio.current) return;
    setError("");
    if (!audio.current.paused) { audio.current.pause(); return; }
    try { await audio.current.play(); }
    catch { setError("فایل صوتی پخش نشد؛ می‌توانید لینک آن را باز کنید."); }
  }

  function changeSpeed() {
    const next = (speed + 1) % speeds.length;
    setSpeed(next);
    if (audio.current) audio.current.playbackRate = speeds[next];
  }

  function seek(value: number) {
    if (!audio.current || !Number.isFinite(duration) || duration <= 0) return;
    const next = Math.min(duration, Math.max(0, value));
    audio.current.currentTime = next;
    setPosition(next);
  }

  return <div className={styles.audioArea}>
    <audio ref={audio} src={url} preload="metadata" onPlay={() => setPlaying(true)}
      onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)}
      onTimeUpdate={(event) => setPosition(event.currentTarget.currentTime)}
      onLoadedMetadata={(event) => setDuration(event.currentTarget.duration)}
      onError={() => { setPlaying(false); setError("فایل صوتی در دسترس نیست."); }} />
    <div className={styles.audioPill} role="group" aria-label="پخش گزارش صوتی">
      <a href={url} download target="_blank" rel="noopener noreferrer"
        className={styles.download} aria-label="دانلود یا بازکردن فایل صوتی گزارش"
        title="دانلود یا بازکردن فایل صوتی">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M12 4v11M7 11l5 5 5-5M5 20h14" />
        </svg>
      </a>
      <span className={styles.time} aria-label={`زمان پخش ${audioTime(position)} از ${audioTime(duration)}`}>
        {audioTime(position)} / {audioTime(duration)}
      </span>
      <div className={styles.wave} dir="ltr">
        {waveHeights.map((height, index) =>
          <span key={index} aria-hidden="true"
            style={{ height, background: index < filledBars ? "#ff7a00" : "#4f6e8c" }} />
        )}
        <input className={styles.waveSeek} type="range" min="0" max={duration || 0}
          step="0.1" value={Math.min(position, duration || 0)}
          onChange={(event) => seek(Number(event.currentTarget.value))}
          disabled={!Number.isFinite(duration) || duration <= 0}
          aria-label="جلو و عقب بردن گزارش صوتی"
          aria-valuetext={audioTime(position)} dir="ltr" />
      </div>
      <button type="button" className={styles.speed} onClick={changeSpeed}
        aria-label={`سرعت پخش ${speeds[speed]} برابر؛ تغییر سرعت`}>
        {speeds[speed].toLocaleString("fa-IR")}×
      </button>
      <button type="button" className={styles.play} onClick={toggle}
        aria-label={playing ? "توقف گزارش صوتی" : "پخش گزارش صوتی"}>
        {playing ? <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M6 4h4v16H6zM14 4h4v16h-4z" /></svg> :
          <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path d="M7 4.5v15l13-7.5z" /></svg>}
      </button>
    </div>
    {error && <p className={styles.audioError} role="status">{error}</p>}
  </div>;
}

function SpanText({ span }: { span: ReportSpan }) {
  let text: React.ReactNode = span.text;
  if (span.marks.includes("bold")) text = <strong>{text}</strong>;
  if (span.marks.includes("highlight")) text = <mark>{text}</mark>;
  return <>{text}</>;
}

function Block({ block, headingNumber }: { block: ReportBlock; headingNumber: number }) {
  const content = block.content.map((span, index) => <SpanText key={index} span={span} />);
  if (block.type === "heading") return <h3 className={styles.heading}>
    <span className={styles.headingNumber} aria-hidden="true">
      {headingNumber.toLocaleString("fa-IR")}</span>{content}</h3>;
  if (block.type === "quote") return <blockquote className={styles.quote}>
    <span className={styles.quoteMark} aria-hidden="true">”</span>{content}</blockquote>;
  return <p className={styles.paragraph}>{content}</p>;
}

export function EventReportSection({ eventNumber, report }: {
  eventNumber: number; report?: EventReport;
}) {
  const title = report?.title?.trim();
  const audioUrl = report?.audio_url?.trim();
  const blocks = report?.document?.blocks.filter((block) =>
    block.content.some((span) => span.text.trim())) ?? [];
  const hasText = blocks.length > 0;
  const hasHeader = Boolean(title || audioUrl);
  if (!hasHeader && !hasText) return null;
  let headingNumber = 0;

  return <section className={`${styles.report} ${hasText ? styles.withText : ""}`}
    aria-label={`گزارش هشتی ${eventNumber.toLocaleString("fa-IR")}`}>
    <span className={styles.tape} aria-hidden="true" />
    {hasHeader && <div className={styles.header}>
      {title && <div className={styles.titleArea}>
        <span className={styles.badge}>گزارش هشتی {eventNumber.toLocaleString("fa-IR")}</span>
        <h2>{title}</h2>
      </div>}
      {audioUrl && <AudioPlayer url={audioUrl} />}
    </div>}
    {hasHeader && hasText && <div className={styles.divider} aria-hidden="true" />}
    {hasText && <div className={styles.textShell}>
      <div className={styles.scroll} role="region" aria-label="متن گزارش، قابل اسکرول" tabIndex={0}>
        <div className={styles.text}>{blocks.map((block, index) => <Block key={index}
          block={block} headingNumber={block.type === "heading" ? ++headingNumber : 0} />)}</div>
      </div>
      <div className={styles.fade} aria-hidden="true" />
    </div>}
  </section>;
}
