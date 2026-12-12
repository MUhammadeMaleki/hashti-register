"use client";

import { useEffect, useState, type FormEvent } from "react";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { PublicHeader } from "@/components/public-header";
import { auth, errorMessage } from "@/lib/api";
import { safeEventReturnPath } from "@/lib/event-return-path";
import { latinDigits, normalizeMobile, persianDigits } from "@/lib/format";
import { Button, Card, Field } from "@/components/ui";

type Mode = "guest" | "admin" | "register" | "reset";
type Step = "entry" | "code" | "complete_profile" | "complete_account" | "new_password";

export function OtpAuthForms({ embedded = false, initialPhone = "", initialFirstName = "", initialLastName = "", onAuthenticated, onClose }: {
  embedded?: boolean; initialPhone?: string; initialFirstName?: string; initialLastName?: string;
  onAuthenticated?: () => void; onClose?: () => void;
} = {}) {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("guest");
  const [method, setMethod] = useState<"password" | "otp">("password");
  const [step, setStep] = useState<Step>("entry");
  const [otpAvailable, setOtpAvailable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [identifier, setIdentifier] = useState(initialPhone);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [challengeId, setChallengeId] = useState("");
  const [remaining, setRemaining] = useState(0);

  useEffect(() => {
    let active = true;
    auth.otpAvailability().then(({ enabled }) => { if (active) setOtpAvailable(enabled); })
      .catch(() => { if (active) setOtpAvailable(false); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (step !== "code" || remaining <= 0) return;
    const timer = window.setTimeout(() => setRemaining((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [step, remaining]);

  const purpose = mode === "reset" ? "password_reset" as const : "access" as const;
  const useOtp = otpAvailable && (mode === "register" || mode === "reset" ||
    (mode === "guest" && method === "otp"));

  function choose(next: Mode, nextMethod: "password" | "otp" = method) {
    if (busy) return;
    setMode(next); setMethod(nextMethod); setStep("entry"); setError("");
    setPassword(""); setCode(""); setChallengeId(""); setRemaining(0);
    if (next === "admin") setIdentifier("");
  }
  function finish(mustChange = false) {
    if (embedded && !mustChange) { onAuthenticated?.(); return; }
    const next = safeEventReturnPath(new URLSearchParams(window.location.search).get("next"));
    router.replace(mustChange ? `/change-password?next=${encodeURIComponent(next)}` : next);
  }
  function validPhone(): string | null {
    const phone = normalizeMobile(identifier);
    if (!/^09\d{9}$/.test(phone)) {
      setError("شماره موبایل باید با ۰۹ آغاز شود و ۱۱ رقم داشته باشد.");
      return null;
    }
    return phone;
  }
  async function requestCode() {
    const phone = validPhone();
    if (!phone) return;
    const result = await auth.otpRequest(phone, purpose);
    setChallengeId(result.challenge_id); setCode("");
    setRemaining(result.retry_after); setStep("code");
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true); setError("");
    try {
      if (step === "complete_profile" || step === "complete_account") {
        if (step === "complete_profile" && (!firstName.trim() || !lastName.trim())) {
          setError("نام و نام خانوادگی را وارد کن."); return;
        }
        if (password && password.length < 12) {
          setError("رمز عبور باید دست‌کم ۱۲ نویسه باشد."); return;
        }
        await auth.otpComplete(firstName.trim() || undefined, lastName.trim() || undefined,
          password || undefined);
        finish();
      } else if (step === "new_password") {
        if (password.length < 12) {
          setError("رمز عبور باید دست‌کم ۱۲ نویسه باشد."); return;
        }
        await auth.otpResetPassword(password); finish();
      } else if (step === "code") {
        const phone = validPhone();
        if (!phone) return;
        const normalizedCode = latinDigits(code).replace(/\D/g, "");
        if (normalizedCode.length !== 6) { setError("کد شش‌رقمی پیامک را وارد کن."); return; }
        const result = await auth.otpVerify(challengeId, phone, purpose, normalizedCode);
        if (result.status === "authenticated") finish(result.must_change_password);
        else if (result.status === "complete_profile" && embedded &&
          phone === normalizeMobile(initialPhone) && initialFirstName.trim() && initialLastName.trim()) {
          await auth.otpComplete(initialFirstName.trim(), initialLastName.trim());
          finish();
        }
        else if (result.status === "set_password") setStep("new_password");
        else setStep(result.status);
        setPassword("");
      } else if (mode === "admin") {
        await auth.adminLogin(identifier.trim(), password); router.replace("/panel");
      } else if (useOtp) {
        await requestCode();
      } else {
        const phone = validPhone();
        if (!phone) return;
        if (mode === "register") {
          if (!firstName.trim() || !lastName.trim() || password.length < 12) {
            setError("نام، نام خانوادگی و رمزِ دست‌کم ۱۲ نویسه‌ای لازم است."); return;
          }
          await auth.guestRegister(firstName.trim(), lastName.trim(), phone, password);
        }
        const result = await auth.guestLogin(phone, password);
        finish(result.must_change_password);
      }
    } catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }
  async function resend() {
    if (busy || remaining > 0) return;
    setBusy(true); setError("");
    try { await requestCode(); }
    catch (caught) { setError(errorMessage(caught)); }
    finally { setBusy(false); }
  }

  const heading = step === "code" ? "کد پیامک را وارد کن" :
    step === "complete_profile" ? "حسابت را کامل کن" :
    step === "complete_account" ? "حسابت آمادهٔ اتصال است" :
    step === "new_password" ? "رمز تازه انتخاب کن" :
    mode === "admin" ? "ورود دبیر" : mode === "register" ? "ساخت حساب هشتی‌نشینی" :
    mode === "reset" ? "بازیابی رمز عبور" : "ورود هشتی‌نشین";

  const formPanel = <div className="auth-form-panel"><Card>
        {embedded && <button type="button" className="registration-login-close"
          aria-label="بستن پنجرهٔ ورود" onClick={onClose}>×</button>}
        <span className="auth-form-kicker">حساب کاربری هشتی</span>
        <h2>{heading}</h2>
        <p className="muted auth-form-description">{step === "code" ?
          `کد شش‌رقمی به ${persianDigits(normalizeMobile(identifier))} فرستاده شد.` :
          step === "complete_account" ? "پروفایل هشتی‌نشینی‌ات را پیدا کردیم؛ حسابت را فعال کن." :
          step === "complete_profile" ? "برای اولین ورود، نامت را به ما بگو. تعیین رمز فعلاً اختیاری است." :
          step === "new_password" ? "بعد از ثبت رمز تازه، مستقیم وارد حسابت می‌شوی." :
          mode === "admin" ? "با نام کاربری و رمز عبور دبیر وارد پنل مدیریت شوید." :
          mode === "reset" ? "با کد پیامکی، رمز حسابت را از نو تعیین کن." :
          mode === "register" ? "چند قدم کوتاه تا اولین هشتی‌نشینی." :
          "برای دیدن هشتی‌ها و پیگیری حسابت وارد شو."}</p>

        {step === "entry" && mode !== "reset" && !embedded && <div className="tabs" role="group" aria-label="نوع ورود">
          <button type="button" aria-pressed={mode !== "admin"}
            onClick={() => choose("guest")}>هشتی‌نشین</button>
          <button type="button" aria-pressed={mode === "admin"}
            onClick={() => choose("admin", "password")}>ورود دبیر</button>
        </div>}
        {step === "entry" && mode === "guest" && <div className="auth-methods" role="group" aria-label="روش ورود">
          <button type="button" className={method === "password" ? "is-active" : ""}
            aria-pressed={method === "password"} onClick={() => choose("guest", "password")}>ورود با رمز عبور</button>
          <button type="button" className={method === "otp" ? "is-active" : ""}
            aria-pressed={method === "otp"} disabled={!otpAvailable}
            onClick={() => choose("guest", "otp")}>ورود با کد پیامکی</button>
        </div>}
        {step === "entry" && mode === "guest" && !otpAvailable &&
          <p className="auth-otp-notice" role="status">ورود با کد پیامکی پس از تأیید الگوی ارسال فعال می‌شود.</p>}

        <form onSubmit={submit} className="form-stack">
          {(step === "complete_profile" || (step === "entry" && mode === "register" && !otpAvailable)) &&
            <div className="field-row">
              <Field id="first-name" label="نام" autoComplete="given-name" value={firstName}
                onChange={(event) => setFirstName(event.target.value)} required maxLength={100} />
              <Field id="last-name" label="نام خانوادگی" autoComplete="family-name" value={lastName}
                onChange={(event) => setLastName(event.target.value)} required maxLength={100} />
            </div>}
          {step === "entry" && <Field id="identifier" label={mode === "admin" ? "نام کاربری" : "شماره موبایل"}
            type={mode === "admin" ? "text" : "tel"} dir="ltr"
            inputMode={mode === "admin" ? "text" : "tel"}
            autoComplete={mode === "admin" ? "username" : "tel"}
            value={mode === "admin" ? identifier : persianDigits(identifier)}
            onChange={(event) => setIdentifier(event.target.value)} required />}
          {step === "code" && <Field id="otp-code" label="کد تأیید شش‌رقمی" type="text" dir="ltr"
            inputMode="numeric" autoComplete="one-time-code" maxLength={6} required
            value={persianDigits(code)}
            onChange={(event) => setCode(latinDigits(event.target.value).replace(/[^0-9]/g, ""))} />}
          {((step === "entry" && (mode === "admin" || !useOtp)) ||
            step === "new_password" || step === "complete_profile" || step === "complete_account") &&
            <Field id="password" label={step === "new_password" ? "رمز عبور جدید" :
              step.startsWith("complete") ? "رمز عبور (اختیاری)" : "رمز عبور"} type="password"
              autoComplete={step === "entry" && mode !== "register" ? "current-password" : "new-password"}
              value={password} onChange={(event) => setPassword(event.target.value)}
              required={step === "new_password" || (step === "entry" && !useOtp)}
              minLength={step === "new_password" || mode === "register" ? 12 : undefined}
              hint={step.startsWith("complete") ? "اگر الان رمز نمی‌خواهی، خالی بگذار؛ بعداً هم می‌توانی تعیین کنی." : undefined} />}
          {error && <p className="alert error" role="alert">{error}</p>}
          <Button type="submit" disabled={busy} className="primary full">
            {busy ? "در حال بررسی…" : step === "code" ? "تأیید کد" :
              step === "new_password" ? "ثبت رمز تازه" : step.startsWith("complete") ? "تکمیل حساب و ورود" :
              mode === "register" && !otpAvailable ? "ساخت حساب و ورود" :
              useOtp ? "دریافت کد پیامکی" : "ورود"}
          </Button>
        </form>

        {step === "code" && <div className="auth-code-actions">
          <button type="button" onClick={resend} disabled={busy || remaining > 0}>
            {remaining > 0 ? `ارسال دوباره تا ${persianDigits(String(remaining))} ثانیه` : "ارسال دوبارهٔ کد"}
          </button>
          <button type="button" onClick={() => { setStep("entry"); setError(""); setCode(""); }}>
            اصلاح شماره</button>
        </div>}
        {step === "entry" && mode !== "admin" && <p className="auth-switch">
          {mode === "register" ? "قبلاً حساب ساخته‌ای؟" : mode === "reset" ? "رمزت را پیدا کردی؟" : "هنوز حساب نداری؟"}{" "}
          <button type="button" onClick={() => choose(mode === "guest" ? "register" : "guest", "password")}>
            {mode === "guest" ? "ساخت حساب هشتی‌نشینی" : "ورود هشتی‌نشین"}</button>
        </p>}
        {step === "entry" && mode === "guest" && <p className="help-text">
          {otpAvailable ? <button type="button" onClick={() => choose("reset", "otp")}>رمزت را فراموش کرده‌ای؟ با کد پیامکی بازیابی کن</button> :
            "رمز را فراموش کرده‌اید؟ تا فعال‌شدن کد پیامکی، برای دریافت رمز موقت با دبیر هشتی تماس بگیرید."}
        </p>}
      </Card></div>;

  if (embedded) return formPanel;
  return <main className="auth-page">
    <PublicHeader backHref="/" backLabel="بازگشت" hideAccountActions />
    <div className="auth-layout">
      <section className="auth-aside">
        <span className="auth-aside-kicker"><span aria-hidden="true">●</span> خوش آمدی به هشتی</span>
        <h1>بیا راجع بهش<br /><span>حرف بزنیم.</span></h1>
        <p>به جمع هشتی‌نشین‌ها بپیوند؛ هشتی‌های پیش رو، حضور و کیف پولت را یک‌جا دنبال کن.</p>
        <div className="auth-aside-art" aria-hidden="true"><span className="auth-art-ring" />
          <Image src="/hashti-mark.svg" alt="" width={270} height={190} unoptimized /></div>
        <div className="auth-aside-footer"><span>هشتی‌نشینی</span><span>گفت‌وگو</span></div>
      </section>
      {formPanel}
    </div>
  </main>;
}
