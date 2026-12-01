import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

async function loadModule(path, replacements = {}) {
  let source = await readFile(new URL(path, import.meta.url), "utf8");
  for (const [from, to] of Object.entries(replacements)) {
    source = source.replaceAll(from, to);
  }
  const javascript = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return `data:text/javascript,${encodeURIComponent(javascript)}`;
}

const apiUrl = await loadModule("../src/lib/api.ts");
const { ApiError, errorMessage } = await import(apiUrl);
const botLinksUrl = await loadModule("../src/lib/bot-links.ts", {
  '"@/lib/api"': JSON.stringify(apiUrl),
});
const {
  botLinksApi,
  platformLabel,
  linkedViaLabel,
  registrationSourceLabel,
  paymentSourceLabel,
} = await import(botLinksUrl);

test("bot platform, link method, and registration/payment source labels", () => {
  assert.equal(platformLabel("telegram"), "تلگرام");
  assert.equal(platformLabel("bale"), "بله");

  assert.equal(linkedViaLabel("share_contact"), "ارسال شماره تماس");
  assert.equal(linkedViaLabel("web_token"), "لینک/کد وب");
  assert.equal(linkedViaLabel("admin_token"), "لینک/کد دبیر یا مدیر");

  assert.equal(registrationSourceLabel("public"), "فرم وب");
  assert.equal(registrationSourceLabel("admin"), "پنل مدیریت");
  assert.equal(registrationSourceLabel("telegram"), "ربات تلگرام");
  assert.equal(registrationSourceLabel("bale"), "ربات بله");

  assert.equal(paymentSourceLabel("web"), "وب");
  assert.equal(paymentSourceLabel("telegram"), "ربات تلگرام");
  assert.equal(paymentSourceLabel("bale"), "ربات بله");
});

test("botLinksApi sends correct routes, CSRF headers, and Bale short_code payload", async () => {
  globalThis.document = { cookie: "hashti_csrf=csrf-bot-123" };
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({
      url,
      method: options.method,
      csrf: options.headers.get("X-CSRF-Token"),
      body: options.body ? JSON.parse(options.body) : null,
    });
    return new Response(JSON.stringify({ links: [], token: "ABCDEFGH" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  await botLinksApi.myLinks();
  await botLinksApi.issueMyToken("bale");
  await botLinksApi.issueMyToken("telegram");
  await botLinksApi.unlinkMine("telegram");

  await botLinksApi.adminMyLinks();
  await botLinksApi.issueAdminMyToken("bale");
  await botLinksApi.unlinkAdminMine("bale");

  await botLinksApi.guestLinks(42);
  await botLinksApi.issueGuestToken(42, "bale");
  await botLinksApi.revokeGuestLink(42, "telegram");

  assert.deepEqual(
    calls.map((c) => [c.method, c.url, c.csrf, c.body]),
    [
      ["GET", "/api/me/bot-links", null, null],
      ["POST", "/api/me/bot-links/tokens", "csrf-bot-123", { platform: "bale", short_code: true }],
      ["POST", "/api/me/bot-links/tokens", "csrf-bot-123", { platform: "telegram" }],
      ["DELETE", "/api/me/bot-links/telegram", "csrf-bot-123", null],

      ["GET", "/api/admin/me/bot-links", null, null],
      ["POST", "/api/admin/me/bot-links/tokens", "csrf-bot-123", { platform: "bale", short_code: true }],
      ["DELETE", "/api/admin/me/bot-links/bale", "csrf-bot-123", null],

      ["GET", "/api/admin/guests/42/bot-links", null, null],
      ["POST", "/api/admin/guests/42/bot-link-tokens", "csrf-bot-123", { platform: "bale", short_code: true }],
      ["DELETE", "/api/admin/guests/42/bot-links/telegram", "csrf-bot-123", null],
    ]
  );
});

test("bot-link API error codes translate cleanly to Persian", () => {
  assert.match(errorMessage(new ApiError(404, "bot_link_not_found")), /اتصال فعالی/);
  assert.match(errorMessage(new ApiError(429, "link_code_rate_limited")), /۱۵ دقیقه/);
  assert.match(errorMessage(new ApiError(409, "platform_account_already_linked")), /پروفایل دیگری/);
});
