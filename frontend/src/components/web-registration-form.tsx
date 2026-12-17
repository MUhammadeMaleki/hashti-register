"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button, Field } from "@/components/ui";
import { EventGuestPayment } from "@/components/event-guest-payment";
import { OtpAuthForms } from "@/components/otp-auth-forms";
import { api, ApiError, auth, errorMessage } from "@/lib/api";
import { financeApi, type GuestProfile } from "@/lib/finance";
import { normalizeMobile, persianDigits } from "@/lib/format";
import type { PublicEvent } from "@/lib/public-events";
import { registrationsApi, type RegistrationMember, type WebRegistrationResult } from "@/lib/registrations";
import {
  CAMPAIGN_ATTR_TTL_MS,
  campaignAttributionKey,
  parseCampaignAttribution,
  parseCampaignQueryParam,
  parseRegistrationDraft,
  registrationDraftKey,
  type RegistrationDraft,
} from "@/lib/web-registration-draft";

type IdentityState = "loading" | "guest" | "anonymous" | "error";
type Phase = "editing" | "review" | "completed";
const empty = (): RegistrationMember => ({ first_name: "", last_name: "", phone: "" });

export function WebRegistrationForm({ eventId, registrationOpen, cardNumber, accountHolder }: {
  eventId: number; registrationOpen: boolean; cardNumber: string | null; accountHolder: string | null;
}) {
  const paymentDialog = useRef<HTMLDialogElement>(null);
  const loginDialog = useRef<HTMLDialogElement>(null);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const requestId = useRef<string | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const [storageAvailable, setStorageAvailable] = useState(true);
  const [draftRestored, setDraftRestored] = useState(false);
  const [draftPaused, setDraftPaused] = useState(false);
  const [phase, setPhase] = useState<Phase>("editing");
  const [selfInput, setSelfInput] = useState<RegistrationMember>(empty());
  const [intendedGuestId, setIntendedGuestId] = useState<number | null>(null);
  const [accountConfirmed, setAccountConfirmed] = useState(false);
  const [eventOpen, setEventOpen] = useState(registrationOpen);
  const [identity, setIdentity] = useState<IdentityState>("loading");
  const [profile, setProfile] = useState<GuestProfile | null>(null);
  const [alreadyRegistered, setAlreadyRegistered] = useState(false);
  const [companions, setCompanions] = useState<RegistrationMember[]>([]);
  const [result, setResult] = useState<WebRegistrationResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [memberError, setMemberError] = useState<number | null>(null);

  useEffect(() => {
    let restored: RegistrationDraft | null = null;
    try {
      const key = registrationDraftKey(eventId);
      restored = parseRegistrationDraft(window.sessionStorage.getItem(key), eventId);
      if (!restored) window.sessionStorage.removeItem(key);
    } catch { setStorageAvailable(false); }
    if (restored) {
      setSelfInput(restored.self);
      setCompanions(restored.companions);
      setIntendedGuestId(restored.owner_guest_id);
      requestId.current = restored.request_id;
      setPhase(restored.phase === "review" || restored.phase === "auth_pending" ? "review" : "editing");
      setDraftRestored(true);
    } else requestId.current = crypto.randomUUID();
    setHydrated(true);
  }, [eventId]);

  useEffect(() => {
    if (!hydrated || phase === "completed" || draftPaused) return;
    try {
      window.sessionStorage.setItem(registrationDraftKey(eventId), JSON.stringify({
        version: 1, event_id: eventId, updated_at: Date.now(),
        request_id: requestId.current ?? crypto.randomUUID(), self: selfInput,
        companions, owner_guest_id: intendedGuestId,
        phase: phase === "review" ? "review" : "editing",
      } satisfies RegistrationDraft));
    } catch { setStorageAvailable(false); }
  }, [hydrated, eventId, phase, selfInput, companions, intendedGuestId, draftPaused]);

  useEffect(() => {
    let active = true;
    Promise.all([financeApi.profile(), financeApi.mine()]).then(([person, finance]) => {
      if (!active) return;
      setProfile(person);
      setAlreadyRegistered(finance.registrations.some((row) => row.event_id === eventId));
      setIdentity("guest");
    }).catch((caught: unknown) => {
      if (!active) return;
      setIdentity(caught instanceof ApiError && (caught.status === 401 || caught.status === 403)
        ? "anonymous" : "error");
    });
    return () => { active = false; };
  }, [eventId]);

  useEffect(() => {
    if (phase === "review") reviewHeading.current?.focus();
  }, [phase]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const campaignFromUrl = parseCampaignQueryParam(params.get("c"));
    if (campaignFromUrl !== null) {
      try {
        window.sessionStorage.setItem(
          campaignAttributionKey(eventId),
          JSON.stringify({
            event_id: eventId,
            campaign_id: campaignFromUrl,
            expires_at: Date.now() + CAMPAIGN_ATTR_TTL_MS,
          }),
        );
      } catch { /* ignore storage restrictions */ }
    }
    if (params.get("payment") === "1" &&
        !paymentDialog.current?.open) paymentDialog.current?.showModal();
  }, [eventId]);

  function invalidate() {
    setDraftPaused(false);
    requestId.current = crypto.randomUUID();
    setResult(null);
    setError("");
    setMemberError(null);
    setPhase("editing");
  }

  function updateSelf(field: keyof RegistrationMember, value: string) {
    setSelfInput((previous) => ({ ...previous, [field]: value }));
    invalidate();
  }

  function clearDraft() {
    setDraftPaused(true);
    try { window.sessionStorage.removeItem(registrationDraftKey(eventId)); }
    catch { setStorageAvailable(false); }
    setCompanions([]); setSelfInput(empty()); setIntendedGuestId(null);
    setDraftRestored(false); setAccountConfirmed(false);
    requestId.current = crypto.randomUUID();
    setError(""); setMemberError(null); setResult(null); setPhase("editing");
  }

  function validateMembers(person: GuestProfile | null): boolean {
    const self = person ?? selfInput;
    if (!self.first_name.trim() || !self.last_name.trim() ||
        !/^09\d{9}$/.test(normalizeMobile(self.phone))) {
      setError("نام، نام خانوادگی و موبایل «شما» را بررسی کنید."); return false;
    }
    const phones = new Set([normalizeMobile(self.phone)]);
    for (const [index, member] of companions.entries()) {
      const phone = normalizeMobile(member.phone);
      if (!member.first_name.trim() || !member.last_name.trim() || !/^09\d{9}$/.test(phone)) {
        setMemberError(index); setError("اطلاعات همراه را کامل و درست وارد کنید."); return false;
      }
      if (phones.has(phone)) {
        setMemberError(index); setError("شمارهٔ همراه با شما یا همراه دیگری تکراری است."); return false;
      }
      phones.add(phone);
    }
    setMemberError(null); return true;
  }

  const accountMismatch = !!profile && !!selfInput.phone &&
    normalizeMobile(selfInput.phone) !== normalizeMobile(profile.phone);
  const accountChanged = !!profile && intendedGuestId !== null && intendedGuestId !== profile.id;

  async function switchAccount() {
    if (busy) return;
    setBusy(true);
    try { await auth.logout(); window.dispatchEvent(new Event("hashti:session-changed"));
      setProfile(null); setIdentity("anonymous"); continueToLogin(); setBusy(false); }
    catch (caught) { setError(errorMessage(caught)); setBusy(false); }
  }

  function continueToLogin() {
    if (loginDialog.current && !loginDialog.current.open) loginDialog.current.showModal();
  }

  async function afterLogin() {
    loginDialog.current?.close();
    setIdentity("loading"); setError("");
    try {
      const [person, finance, current] = await Promise.all([
        financeApi.profile(), financeApi.mine(), api<PublicEvent>(`/public/events/${eventId}`),
      ]);
      setProfile(person);
      setAlreadyRegistered(finance.registrations.some((row) => row.event_id === eventId));
      setEventOpen(current.registration_status === "open");
      setIdentity("guest");
      window.dispatchEvent(new Event("hashti:session-changed"));
      if (normalizeMobile(selfInput.phone) === normalizeMobile(person.phone) &&
          (intendedGuestId === null || intendedGuestId === person.id) &&
          current.registration_status === "open") {
        setIntendedGuestId(person.id); setPhase("review");
      } else setPhase("editing");
    } catch (caught) { setIdentity("error"); setError(errorMessage(caught)); }
  }

  async function prepare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError(""); setMemberError(null);
    if (!validateMembers(identity === "guest" ? profile : null)) return;
    if (identity === "anonymous") {
      continueToLogin();
      return;
    }
    if (identity !== "guest" || !profile) return;
    if (accountMismatch || (accountChanged && !accountConfirmed)) {
      setError("حساب واردشده با اطلاعات پیش‌نویس فرق دارد. پیش از ادامه، حساب را بررسی کنید.");
      return;
    }
    setBusy(true);
    try {
      const current = await api<PublicEvent>(`/public/events/${eventId}`);
      const fresh = await financeApi.profile();
      if (fresh.id !== profile.id) {
        setProfile(fresh); setAccountConfirmed(false);
        setError("حساب شما تغییر کرده است. اطلاعات را دوباره بررسی کنید."); return;
      }
      if (current.registration_status !== "open") {
        setEventOpen(false); setError("ثبت‌نام این هشتی بسته شده است."); return;
      }
      setPhase("review"); setIntendedGuestId(profile.id);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 404) setEventOpen(false);
      if (caught instanceof ApiError && caught.status === 401) setIdentity("anonymous");
      setError(errorMessage(caught));
    }
    finally { setBusy(false); }
  }

  function update(index: number, field: keyof RegistrationMember, value: string) {
    setCompanions((previous) => previous.map((person, at) => at === index
      ? { ...person, [field]: value } : person));
    invalidate();
  }

  async function submit() {
    if (busy || identity !== "guest" || !profile || phase !== "review" || result) return;
    setBusy(true); setError(""); setMemberError(null);
    requestId.current ??= crypto.randomUUID();
    try {
      const [current, fresh, finance] = await Promise.all([
        api<PublicEvent>(`/public/events/${eventId}`), financeApi.profile(), financeApi.mine(),
      ]);
      if (fresh.id !== profile.id) {
        setProfile(fresh); setAccountConfirmed(false); setPhase("editing");
        setError("حساب شما تغییر کرده است. اطلاعات را دوباره بررسی کنید."); return;
      }
      if (current.registration_status !== "open") {
        setEventOpen(false); setPhase("editing");
        setError("ثبت‌نام این هشتی بسته شده است."); return;
      }
      setAlreadyRegistered(finance.registrations.some((row) => row.event_id === eventId));
      let attributedCampaignId: number | null = null;
      try {
        attributedCampaignId = parseCampaignAttribution(
          window.sessionStorage.getItem(campaignAttributionKey(eventId)),
          eventId,
        );
      } catch { attributedCampaignId = null; }
      const response = await registrationsApi.publicGroup(
        eventId, companions, requestId.current, attributedCampaignId,
      );
      setResult(response);
      setAlreadyRegistered(true);
      setPhase("completed");
      try {
        window.sessionStorage.removeItem(registrationDraftKey(eventId));
        window.sessionStorage.removeItem(campaignAttributionKey(eventId));
      } catch { setStorageAvailable(false); }
      window.dispatchEvent(new Event("hashti:registration"));
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) setIdentity("anonymous");
      if (caught instanceof ApiError && (caught.status === 404 ||
        ["registration_closed", "event_cancelled"].includes(caught.code)))
        setEventOpen(false);
      if (caught instanceof ApiError && typeof caught.detail?.index === "number")
        setMemberError(caught.detail.index);
      if (caught instanceof ApiError && caught.code === "request_id_reused") {
        setPhase("editing"); requestId.current = crypto.randomUUID();
      }
      setError(errorMessage(caught));
    } finally { setBusy(false); }
  }

  return <section className="public-registration" id="registration">
    <h2>ثبت‌نام در هشتی</h2>
    {eventOpen ? <>
      <p className="muted">ثبت‌نام برای شما و همراهانتان؛ برای همراه حساب ورود جداگانه ساخته نمی‌شود.</p>
      {identity === "loading" && <p className="registration-identity-note" role="status">در حال بررسی حساب شما…</p>}
      {identity === "error" && <p className="alert error" role="alert">اطلاعات حساب بارگذاری نشد. صفحه را تازه کنید.</p>}
      {!storageAvailable && <p className="alert error" role="alert">ذخیرهٔ موقت این تب در دسترس نیست؛ تا وقتی صفحه باز است، فرم حفظ می‌شود اما با بستن آن از بین می‌رود.</p>}
      {(identity === "anonymous" || identity === "guest") && phase !== "completed" &&
        <form className="form-stack" onSubmit={prepare}>
        {phase === "review" && identity === "guest" && profile && !accountMismatch &&
          (!accountChanged || accountConfirmed) ? <div className="registration-review">
          <h3 ref={reviewHeading} tabIndex={-1}>مرور و تأیید ثبت‌نام</h3>
          <p>پیش از ثبت نهایی، هویت و همراهان را بررسی کنید. تا این لحظه ثبت‌نامی انجام نشده است.</p>
          <dl><div><dt>شما</dt><dd>{profile.first_name} {profile.last_name} · <span dir="ltr">{persianDigits(profile.phone)}</span></dd></div>
            <div><dt>همراهان</dt><dd>{companions.length ? companions.map((person, index) =>
              <span className="registration-review-person" key={index}>
                <span className="registration-review-person-name"><span className="registration-review-person-index">{persianDigits(String(index + 1))}</span>{person.first_name} {person.last_name}</span>
                <span className="registration-review-person-phone" dir="ltr">{persianDigits(person.phone)}</span>
              </span>)
              : "بدون همراه"}</dd></div></dl>
          {alreadyRegistered && <p className="registration-review-note">شما قبلاً برای این هشتی ثبت‌نام شده‌اید؛ فقط همراهان جدید بررسی می‌شوند.</p>}
          {error && <p className="alert error" role="alert">{error}</p>}
          {memberError !== null && memberError >= 0 && <p className="registration-review-note">
            اشکال مربوط به همراه {persianDigits(String(memberError + 1))} است؛ برای اصلاح، «ویرایش اطلاعات» را بزنید.
          </p>}
          <div className="row-actions"><Button type="button" className="secondary" disabled={busy}
            onClick={() => setPhase("editing")}>ویرایش اطلاعات</Button>
            <Button type="button" className="primary" disabled={busy || (alreadyRegistered && !companions.length)}
              onClick={submit}>{busy ? "در حال ثبت…" : "تأیید نهایی"}</Button>
            <Button type="button" className="secondary" disabled={busy} onClick={clearDraft}>انصراف</Button></div>
        </div> : <>
        {identity === "anonymous" ? <div className="registration-self">
          <div className="registration-self-heading"><div><span>نفر اصلی</span><h3>شما</h3></div>
            <span className="registration-self-badge">پیش‌نویس</span></div>
          <div className="field-row"><Field id="self-first" label="نام شما" required value={selfInput.first_name}
            onChange={(event) => updateSelf("first_name", event.target.value)} />
            <Field id="self-last" label="نام خانوادگی شما" required value={selfInput.last_name}
              onChange={(event) => updateSelf("last_name", event.target.value)} /></div>
          <Field id="self-phone" label="شمارهٔ موبایل شما" required inputMode="tel"
            value={persianDigits(selfInput.phone)} onChange={(event) => updateSelf("phone", persianDigits(event.target.value))} />
          <small>برای ثبت نهایی باید وارد حساب همین شماره شوید؛ تا آن زمان چیزی ثبت نمی‌شود.</small>
        </div> : profile && <div className="registration-self">
          <div className="registration-self-heading"><div><span>نفر اصلی</span><h3>شما</h3></div>
            <span className="registration-self-badge">{alreadyRegistered ? "ثبت‌نام‌شده" : "از حساب شما"}</span></div>
          <strong>{profile.first_name} {profile.last_name}</strong>
          <span dir="ltr">{persianDigits(profile.phone)}</span>
          <small>این اطلاعات از حساب واردشده خوانده می‌شود و در این فرم تغییر نمی‌کند.</small>
        </div>}
        {identity === "guest" && profile && (accountMismatch || accountChanged) && <div className="registration-account-warning" role="alert">
          <strong>حساب واردشده با پیش‌نویس فرق دارد.</strong>
          {accountMismatch && <p>شمارهٔ فرم {persianDigits(selfInput.phone)} است، اما شمارهٔ حساب فعلی {persianDigits(profile.phone)} است. با تأیید این حساب، ثبت‌نام برای صاحب همین حساب انجام می‌شود.</p>}
          {accountChanged && <p>حساب از زمان ذخیرهٔ پیش‌نویس عوض شده است. همراهان فقط با تأیید شما حفظ می‌شوند.</p>}
          <div className="row-actions"><Button type="button" className="secondary" disabled={busy}
            onClick={() => { setSelfInput({ first_name: profile.first_name, last_name: profile.last_name, phone: profile.phone });
              setIntendedGuestId(profile.id); setAccountConfirmed(true); invalidate(); }}>
              این حساب درست است؛ اصلاح پیش‌نویس</Button>
            <Button type="button" className="secondary" disabled={busy} onClick={switchAccount}>ورود با حساب دیگر</Button></div>
        </div>}
        {companions.length > 0 && <div className="registration-companions-heading">
          <h3>همراهان شما</h3><span>{persianDigits(String(companions.length))} نفر</span>
        </div>}
        {companions.map((person, index) => <div className="registration-member" key={index}>
          <div className="section-heading"><h3>همراه {persianDigits(String(index + 1))}</h3>
            <Button type="button" className="secondary" disabled={busy}
              onClick={() => { setCompanions((previous) => previous.filter((_, at) => at !== index)); invalidate(); }}>
              حذف همراه</Button></div>
          <div className="field-row"><Field id={`first-${index}`} label="نام" required
            value={person.first_name}
            onChange={(event) => update(index, "first_name", event.target.value)} />
            <Field id={`last-${index}`} label="نام خانوادگی" required
              value={person.last_name}
              onChange={(event) => update(index, "last_name", event.target.value)} /></div>
          <Field id={`phone-${index}`} label="شمارهٔ موبایل" required inputMode="tel"
            value={persianDigits(person.phone)}
            onChange={(event) => update(index, "phone", persianDigits(event.target.value))} />
          {memberError === index && <p className="alert error" role="alert">اشکال مربوط به این همراه است.</p>}
        </div>)}
        {error && <p className="alert error" role="alert">{error}</p>}
        <div className="row-actions"><Button type="button" className="secondary"
          disabled={busy || companions.length >= 19}
          onClick={() => { setCompanions((previous) => [...previous, empty()]); invalidate(); }}>
          + افزودن همراه</Button>
          <Button type="submit" className="primary" disabled={busy || (alreadyRegistered && companions.length === 0)}>
            {busy ? "در حال بررسی…" : identity === "anonymous" ? "ادامه و ورود به حساب" : "ثبت‌نام"}
          </Button>
          {(draftRestored || !!selfInput.phone || companions.length > 0) &&
            <Button type="button" className="secondary" disabled={busy} onClick={clearDraft}>انصراف</Button>}
        </div>
        </>}
      </form>}
      {phase === "completed" && result && <div className="registration-complete" role="status">
        <h3>به هشتی خوش آمدید</h3>
        <p>{result.companions.length ? "ثبت‌نام شما و همراهتان انجام شد." : "ثبت‌نام شما انجام شد."}</p>
      </div>}
    </> : <p className="alert error">ثبت‌نام این هشتی بسته است؛ هشتی‌نشین‌های ثبت‌نام‌شده همچنان می‌توانند پرداخت و تسویه را پیگیری کنند.</p>}
    <div className="registration-payment-action"><p>قبلاً ثبت‌نام کرده‌اید؟ رسید واریز و وضعیت تسویه را از همین‌جا پیگیری کنید.</p>
      <Button type="button" className="secondary" onClick={() => paymentDialog.current?.showModal()}>
        پرداخت و پیگیری <span aria-hidden="true">←</span></Button></div>
    <dialog ref={paymentDialog} className="event-payment-dialog" aria-label="پرداخت و پیگیری هشتی">
      <EventGuestPayment eventId={eventId} cardNumber={cardNumber} accountHolder={accountHolder}
        onClose={() => paymentDialog.current?.close()} />
    </dialog>
    <dialog ref={loginDialog} className="registration-login-dialog" aria-label="ورود یا ساخت حساب هشتی‌نشینی">
      <OtpAuthForms key={selfInput.phone} embedded initialPhone={selfInput.phone}
        initialFirstName={selfInput.first_name} initialLastName={selfInput.last_name}
        onAuthenticated={() => { void afterLogin(); }} onClose={() => loginDialog.current?.close()} />
    </dialog>
  </section>;
}
