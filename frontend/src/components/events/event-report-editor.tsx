"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { eventsApi, type EventReport, type ReportBlock, type ReportDocument,
  type ReportSpan } from "@/lib/events";
import styles from "./event-report-editor.module.css";

const emptyReport: EventReport = { title: null, document: null, audio_url: null };

function renderDocument(root: HTMLElement, document: ReportDocument | null) {
  root.replaceChildren();
  for (const block of document?.blocks ?? []) {
    const element = window.document.createElement(
      block.type === "heading" ? "h3" : block.type === "quote" ? "blockquote" : "p",
    );
    for (const span of block.content) {
      let node: Node = window.document.createTextNode(span.text);
      for (const mark of span.marks) {
        const wrapper = window.document.createElement(mark === "bold" ? "strong" : "mark");
        wrapper.appendChild(node);
        node = wrapper;
      }
      element.appendChild(node);
    }
    root.appendChild(element);
  }
}

function blockType(element: HTMLElement): ReportBlock["type"] {
  if (/^H[1-6]$/.test(element.tagName)) return "heading";
  if (element.tagName === "BLOCKQUOTE") return "quote";
  return "paragraph";
}

function readDocument(root: HTMLElement): ReportDocument {
  const blocks: ReportBlock[] = [];
  const pushBlock = (element: HTMLElement) => {
    const content: ReportSpan[] = [];
    const walk = (node: Node, bold: boolean, highlight: boolean) => {
      if (node.nodeType === Node.TEXT_NODE) {
        const text = node.textContent ?? "";
        if (text) {
          const marks: ReportSpan["marks"] = [];
          if (bold) marks.push("bold");
          if (highlight) marks.push("highlight");
          const last = content.at(-1);
          if (last && last.marks.join() === marks.join()) last.text += text;
          else content.push({ text, marks });
        }
        return;
      }
      if (!(node instanceof HTMLElement)) return;
      if (node.tagName === "BR") return;
      const style = node.style;
      const isBold = bold || ["STRONG", "B"].includes(node.tagName) ||
        style.fontWeight === "bold" || Number(style.fontWeight) >= 600;
      const isHighlight = highlight || node.tagName === "MARK" ||
        Boolean(style.backgroundColor && style.backgroundColor !== "transparent");
      node.childNodes.forEach((child) => walk(child, isBold, isHighlight));
    };
    element.childNodes.forEach((child) => walk(child, false, false));
    if (content.some((span) => span.text.trim())) {
      blocks.push({ type: blockType(element), content });
    }
  };
  root.childNodes.forEach((node) => {
    if (node instanceof HTMLElement) pushBlock(node);
    else if (node.textContent?.trim()) {
      const paragraph = window.document.createElement("p");
      paragraph.textContent = node.textContent;
      pushBlock(paragraph);
    }
  });
  return { blocks };
}

export function EventReportEditor({ eventId, initialReport, cancelled }: {
  eventId: number; initialReport?: EventReport; cancelled: boolean;
}) {
  const editor = useRef<HTMLDivElement>(null);
  const savedSelection = useRef<Range | null>(null);
  const [title, setTitle] = useState(initialReport?.title ?? "");
  const [audioUrl, setAudioUrl] = useState(initialReport?.audio_url ?? "");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [headingCount, setHeadingCount] = useState(0);

  useEffect(() => {
    const report = initialReport ?? emptyReport;
    setTitle(report.title ?? "");
    setAudioUrl(report.audio_url ?? "");
    savedSelection.current = null;
    if (editor.current) {
      renderDocument(editor.current, report.document);
      setHeadingCount(report.document?.blocks.filter((block) => block.type === "heading").length ?? 0);
    }
  }, [eventId, initialReport]);

  function refreshCount() {
    if (editor.current) setHeadingCount(readDocument(editor.current).blocks
      .filter((block) => block.type === "heading").length);
  }

  function rememberSelection() {
    const selection = window.getSelection();
    if (editor.current && selection?.rangeCount &&
      editor.current.contains(selection.anchorNode)) {
      savedSelection.current = selection.getRangeAt(0).cloneRange();
    }
  }

  function format(command: "bold" | "hiliteColor" | "formatBlock", value?: string) {
    editor.current?.focus();
    if (savedSelection.current) {
      const selection = window.getSelection();
      selection?.removeAllRanges();
      selection?.addRange(savedSelection.current);
    }
    window.document.execCommand(command, false, value);
    refreshCount();
    rememberSelection();
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editor.current || busy || cancelled) return;
    const document = readDocument(editor.current);
    const textLength = document.blocks.reduce((sum, block) => sum +
      block.content.reduce((length, span) => length + span.text.length, 0), 0);
    if (document.blocks.length > 200 || textLength > 50_000 ||
      document.blocks.some((block) => block.content.length > 100 ||
        block.content.some((span) => span.text.length > 5000))) {
      setError("گزارش از حد مجاز طولانی‌تر است. متن را کوتاه‌تر کنید."); return;
    }
    if (audioUrl.trim()) {
      try {
        const url = new URL(audioUrl.trim());
        const local = ["localhost", "127.0.0.1"].includes(url.hostname);
        if ((!local && url.protocol !== "https:") ||
          (local && !["http:", "https:"].includes(url.protocol)) ||
          !url.pathname.toLowerCase().endsWith(".mp3")) throw new Error("invalid_mp3");
      } catch {
        setError("لینک صوت باید HTTPS و مربوط به فایل MP3 باشد."); return;
      }
    }
    setBusy(true); setError(""); setMessage("");
    try {
      const saved = await eventsApi.saveReport(eventId, {
        title: title.trim() || null, document, audio_url: audioUrl.trim() || null,
      });
      setTitle(saved.title ?? ""); setAudioUrl(saved.audio_url ?? "");
      setMessage("گزارش هشتی ذخیره شد.");
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  return <Card title="گزارش هشتی"><form className={styles.form} onSubmit={save}>
    <p className={styles.hint}>این بخش پس از برگزاری هشتی تکمیل می‌شود. هر فیلد را می‌توانید مستقل خالی بگذارید.</p>
    <div className="field"><label htmlFor="report-title">عنوان گزارش</label>
      <input id="report-title" maxLength={255} value={title} disabled={busy || cancelled}
        onChange={(event) => setTitle(event.target.value)} /></div>
    <div className="field"><label id="report-editor-label">متن گزارش</label>
      <div className={styles.toolbar} role="toolbar" aria-label="قالب‌بندی گزارش">
        <button type="button" title="بولد" aria-label="بولد" disabled={busy || cancelled}
          onMouseDown={(event) => event.preventDefault()} onClick={() => format("bold")}>بولد</button>
        <button type="button" title="هایلایت نارنجی" aria-label="هایلایت نارنجی"
          disabled={busy || cancelled} onMouseDown={(event) => event.preventDefault()}
          onClick={() => format("hiliteColor", "#ffd49b")}>هایلایت</button>
        <button type="button" title="تیتر" aria-label="تیتر" disabled={busy || cancelled}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => format("formatBlock", "h3")}>تیتر</button>
        <button type="button" title="نقل‌قول" aria-label="نقل‌قول" disabled={busy || cancelled}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => format("formatBlock", "blockquote")}>نقل‌قول</button>
        <button type="button" title="متن عادی" aria-label="متن عادی" disabled={busy || cancelled}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => format("formatBlock", "p")}>متن عادی</button>
      </div>
      <div ref={editor} className={styles.editor} contentEditable={!busy && !cancelled}
        role="textbox" aria-labelledby="report-editor-label" aria-multiline="true"
        dir="rtl" suppressContentEditableWarning onInput={() => {
          refreshCount(); rememberSelection();
        }} onKeyUp={rememberSelection} onMouseUp={rememberSelection}
        onPaste={(event) => {
          event.preventDefault();
          window.document.execCommand("insertText", false,
            event.clipboardData.getData("text/plain"));
        }} />
      <small>بولد و هایلایت روی متن انتخاب‌شده اعمال می‌شوند؛ تیترها به‌ترتیب شماره می‌گیرند.
        {headingCount > 0 && ` ${headingCount.toLocaleString("fa-IR")} تیتر`}</small>
    </div>
    <div className="field"><label htmlFor="report-audio">لینک فایل صوتی MP3</label>
      <input id="report-audio" type="url" maxLength={2048} dir="ltr"
        placeholder="https://example.com/audio.mp3" value={audioUrl}
        disabled={busy || cancelled} onChange={(event) => setAudioUrl(event.target.value)} />
      <small>لینک باید HTTPS باشد و به فایل MP3 ختم شود.</small></div>
    {error && <p className={styles.error} role="alert">{error}</p>}
    {message && <p className={styles.success} role="status">{message}</p>}
    <Button className="primary" type="submit" disabled={busy || cancelled}>
      {busy ? "در حال ذخیره…" : "ذخیره"}</Button>
  </form></Card>;
}
