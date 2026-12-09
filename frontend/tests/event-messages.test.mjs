import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/lib/event-messages.ts", import.meta.url), "utf8");
const calls = [];
globalThis.__eventMessagesApiMock = async (path, options) => {
  calls.push({ path, options });
  return path;
};
const javascript = ts.transpileModule(
  source.replace('import { api } from "@/lib/api";',
    "const api = globalThis.__eventMessagesApiMock;"),
  { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } },
).outputText;
const { eventMessagesApi, availableChannels, availableKinds, defaultSelection, statusLabel } =
  await import(`data:text/javascript,${encodeURIComponent(javascript)}`);

test("channels and combined kind follow each recipient's availability", () => {
  const option = { registration_id: 7, bill_available: true, survey_available: true,
    channels: { sms: true, telegram: true, bale: false } };
  assert.deepEqual(availableChannels(option), ["telegram", "sms"]);
  assert.deepEqual(availableKinds(option), ["bill", "survey", "combined"]);
  assert.deepEqual(defaultSelection(option, "survey"),
    { registration_id: 7, kind: "survey", channel: "telegram" });
  assert.deepEqual(defaultSelection({ ...option, bill_available: false }, "bill"),
    { registration_id: 7, kind: "survey", channel: "telegram" });
  assert.equal(defaultSelection({ ...option, channels: {
    sms: false, telegram: false, bale: false,
  } }, "bill"), null);
  assert.equal(statusLabel.sent, "ارسال‌شده");
  assert.equal(statusLabel.delivered, "تحویل‌شده");
  assert.equal(statusLabel.unknown, "نامشخص");
});

test("options, preview, confirm and history call event-scoped routes", async () => {
  await eventMessagesApi.options(12, [7, 8]);
  assert.equal(calls.at(-1).path,
    "/admin/events/12/message-options?registration_ids=7&registration_ids=8");
  await eventMessagesApi.preview(12, [{ registration_id: 7, channel: "telegram",
    kind: "combined" }], { bill: {}, survey: {}, combined: {} },
  "سلام {نام}، {هشتی}، {خلاصه_مالی}، {بدهی}، {لینک_پرداخت}، {لینک_نظرسنجی}");
  assert.equal(calls.at(-1).path, "/admin/events/12/message-previews");
  assert.equal(calls.at(-1).options.method, "POST");
  assert.equal(JSON.parse(calls.at(-1).options.body).items.length, 1);
  assert.match(JSON.parse(calls.at(-1).options.body).template_text, /\{نام\}/);
  await eventMessagesApi.previewEditable(12, [
    { registration_id: 7, channel: "telegram", kind: "custom" },
    { registration_id: 7, channel: "sms", kind: "custom" },
  ], "سلام {نام}؛ https://example.org/form");
  assert.equal(JSON.parse(calls.at(-1).options.body).items.length, 2);
  assert.match(JSON.parse(calls.at(-1).options.body).editable_text, /example.org/);
  await eventMessagesApi.confirm(12, 91);
  assert.equal(calls.at(-1).path, "/admin/events/12/message-batches/91/confirm");
  await eventMessagesApi.history(12, 7, 50);
  assert.equal(calls.at(-1).path,
    "/admin/events/12/registrations/7/message-history?offset=50&limit=50");
});
