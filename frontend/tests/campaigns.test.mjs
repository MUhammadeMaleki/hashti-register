import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

async function loadSource(path) {
  const source = await readFile(new URL(path, import.meta.url), "utf8");
  const javascript = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript,${encodeURIComponent(javascript)}`);
}

async function loadCampaignsModule() {
  const apiSource = await readFile(new URL("../src/lib/api.ts", import.meta.url), "utf8");
  const campSource = await readFile(new URL("../src/lib/campaigns.ts", import.meta.url), "utf8");
  const apiJs = ts.transpileModule(apiSource, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const apiUrl = `data:text/javascript,${encodeURIComponent(apiJs)}`;
  const campJs = ts.transpileModule(
    campSource.replace("@/lib/api", apiUrl),
    { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } },
  ).outputText;
  return import(`data:text/javascript,${encodeURIComponent(campJs)}`);
}

const {
  campaignsApi,
  estimateSmsParts,
  mergeSelections,
  selectionMapToList,
  selectionSummary,
  toggleGuestChannel,
} = await loadCampaignsModule();
const { parseCampaignAttribution, parseCampaignQueryParam } = await loadSource(
  "../src/lib/web-registration-draft.ts",
);

test("campaign selection map toggles, merges across pages, and summarizes channels", () => {
  let map = {};
  map = toggleGuestChannel(map, 10, "telegram", true);
  map = toggleGuestChannel(map, 10, "sms", true);
  map = toggleGuestChannel(map, 11, "bale", true);
  map = mergeSelections(map, [
    { guest_id: 10, channel: "telegram" },
    { guest_id: 12, channel: "sms" },
  ]);
  const summary = selectionSummary(map);
  assert.equal(summary.recipients, 3);
  assert.equal(summary.deliveries, 4);
  assert.deepEqual(summary.counts, { telegram: 1, bale: 1, sms: 2 });

  map = toggleGuestChannel(map, 11, "bale", false);
  assert.equal(selectionSummary(map).recipients, 2);
  assert.equal(selectionMapToList(map).length, 3);
});

test("SMS part estimator strips bold markdown and uses Persian 70/67 limits", () => {
  assert.equal(estimateSmsParts("سلام **سارا**، دعوت به هشتی"), 1);
  assert.equal(estimateSmsParts("ا".repeat(71)), 2);
  assert.equal(estimateSmsParts("hello world"), 1);
});

test("campaign attribution query param and storage parser validate event scope and TTL", () => {
  assert.equal(parseCampaignQueryParam("42"), 42);
  assert.equal(parseCampaignQueryParam("0"), null);
  assert.equal(parseCampaignQueryParam("abc"), null);

  const now = 10000;
  const validRaw = JSON.stringify({ event_id: 7, campaign_id: 15, expires_at: now + 5000 });
  assert.equal(parseCampaignAttribution(validRaw, 7, now), 15);
  assert.equal(parseCampaignAttribution(validRaw, 8, now), null);
  assert.equal(parseCampaignAttribution(validRaw, 7, now + 6000), null);
});

test("campaignsApi calls campaign routes with CSRF header on mutations", async () => {
  globalThis.document = { cookie: "hashti_csrf=camp-csrf-token" };
  const seen = [];
  globalThis.fetch = async (url, options) => {
    seen.push({ url, method: options.method, csrf: options.headers.get("X-CSRF-Token") });
    return new Response(JSON.stringify({ items: [], total: 0 }), {
      status: 200, headers: { "Content-Type": "application/json" },
    });
  };
  await campaignsApi.defaults(5);
  await campaignsApi.confirm(12);
  await campaignsApi.retry(12, [101, 102], false);
  assert.deepEqual(seen, [
    { url: "/api/admin/campaigns/defaults?event_id=5", method: "GET", csrf: null },
    { url: "/api/admin/campaigns/12/confirm", method: "POST", csrf: "camp-csrf-token" },
    { url: "/api/admin/campaigns/12/retry", method: "POST", csrf: "camp-csrf-token" },
  ]);
});
