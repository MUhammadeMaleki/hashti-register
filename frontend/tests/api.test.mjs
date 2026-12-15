import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

let moduleCounter = 0;
async function loadSource(path) {
  const source = await readFile(new URL(path, import.meta.url), "utf8");
  const javascript = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  moduleCounter += 1;
  return import(`data:text/javascript,${encodeURIComponent(`${javascript}\n// instance=${moduleCounter}`)}`);
}

const { api, auth, ApiError, errorMessage } = await loadSource("../src/lib/api.ts");
const { normalizeMobile, formatToman, formatJalali, isoToJalali, jalaliToIso, persianDigits } =
  await loadSource("../src/lib/format.ts");

test("mutations send CSRF and same-origin cookies", async () => {
  globalThis.document = { cookie: "other=1; hashti_csrf=test-token" };
  let seen;
  globalThis.fetch = async (url, options) => {
    seen = { url, options };
    return new Response(JSON.stringify({ actor_type: "user" }), {
      status: 200, headers: { "Content-Type": "application/json" },
    });
  };
  await auth.adminLogin("boss", "password");
  assert.equal(seen.url, "/api/auth/admin/login");
  assert.equal(seen.options.credentials, "same-origin");
  assert.equal(seen.options.headers.get("X-CSRF-Token"), "test-token");
});

test("expired access session refreshes and retries once", async () => {
  globalThis.document = { cookie: "hashti_csrf=test-token" };
  const calls = [];
  globalThis.fetch = async (url) => {
    calls.push(url);
    const status = calls.length === 1 ? 401 : 200;
    return new Response(JSON.stringify(status === 401
      ? { detail: "invalid_session" } : { status: "ok" }), {
      status, headers: { "Content-Type": "application/json" },
    });
  };
  await api("/auth/session");
  assert.deepEqual(calls, ["/api/auth/session", "/api/auth/refresh", "/api/auth/session"]);
});

test("concurrent 401 requests share a single refresh and all retry", async () => {
  globalThis.document = { cookie: "hashti_csrf=csrf-1" };
  let activeAccess = "access-2";
  let currentAccess = "access-1";
  let refreshCount = 0;
  let releaseInitial;
  const initialGate = new Promise((resolve) => { releaseInitial = resolve; });
  let initialSeen = 0;

  globalThis.fetch = async (url, options) => {
    if (url === "/api/auth/refresh") {
      refreshCount += 1;
      assert.equal(options.headers.get("X-CSRF-Token"), "csrf-1");
      await new Promise((resolve) => setTimeout(resolve, 10));
      currentAccess = activeAccess;
      globalThis.document = { cookie: "hashti_csrf=csrf-2" };
      return new Response(JSON.stringify({ status: "ok" }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }
    if (currentAccess !== activeAccess) {
      initialSeen += 1;
      if (initialSeen === 3) releaseInitial();
      await initialGate;
      return new Response(JSON.stringify({ detail: "invalid_session" }), {
        status: 401, headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ ok: url }), {
      status: 200, headers: { "Content-Type": "application/json" },
    });
  };

  const results = await Promise.all([
    api("/auth/session"),
    api("/admin/dashboard"),
    api("/admin/events"),
  ]);
  assert.equal(refreshCount, 1);
  assert.deepEqual(results.map((item) => item.ok), [
    "/api/auth/session", "/api/admin/dashboard", "/api/admin/events",
  ]);
});

test("staggered 401 after refresh completes retries without rotating again", async () => {
  globalThis.document = { cookie: "hashti_csrf=csrf-10" };
  let sessionVersion = 1;
  let refreshCount = 0;
  let delayedCalls = 0;
  let releaseDelayed;
  const delayedGate = new Promise((resolve) => { releaseDelayed = resolve; });

  globalThis.fetch = async (url, options) => {
    if (url === "/api/auth/refresh") {
      refreshCount += 1;
      assert.equal(options.headers.get("X-CSRF-Token"), "csrf-10");
      sessionVersion = 2;
      globalThis.document = { cookie: "hashti_csrf=csrf-11" };
      return new Response(JSON.stringify({ status: "ok" }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }
    if (url === "/api/admin/delayed") {
      delayedCalls += 1;
      if (delayedCalls === 1) {
        await delayedGate;
        return new Response(JSON.stringify({ detail: "invalid_session" }), {
          status: 401, headers: { "Content-Type": "application/json" },
        });
      }
    }
    if (sessionVersion === 1) {
      return new Response(JSON.stringify({ detail: "invalid_session" }), {
        status: 401, headers: { "Content-Type": "application/json" },
      });
    }
    if (url === "/api/auth/session") releaseDelayed();
    return new Response(JSON.stringify({ path: url, version: sessionVersion }), {
      status: 200, headers: { "Content-Type": "application/json" },
    });
  };

  const [first, second] = await Promise.all([
    api("/auth/session"),
    api("/admin/delayed"),
  ]);
  assert.equal(refreshCount, 1);
  assert.equal(first.version, 2);
  assert.equal(second.version, 2);
});

test("cross-tab refresh coordinates via Web Locks and avoids refresh replay", async () => {
  const tabA = await loadSource("../src/lib/api.ts");
  const tabB = await loadSource("../src/lib/api.ts");
  globalThis.document = { cookie: "hashti_csrf=csrf-tab-1" };

  let lockChain = Promise.resolve();
  const originalNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: {
      locks: {
        request: async (_name, callback) => {
          const previous = lockChain;
          let release;
          lockChain = new Promise((resolve) => { release = resolve; });
          await previous;
          try { return await callback(); } finally { release(); }
        },
      },
    },
  });

  try {
    let refreshed = false;
    let refreshCount = 0;
    globalThis.fetch = async (url, options) => {
      if (url === "/api/auth/refresh") {
        refreshCount += 1;
        assert.equal(options.headers.get("X-CSRF-Token"), "csrf-tab-1");
        await new Promise((resolve) => setTimeout(resolve, 10));
        refreshed = true;
        globalThis.document = { cookie: "hashti_csrf=csrf-tab-2" };
        return new Response(JSON.stringify({ status: "ok" }), {
          status: 200, headers: { "Content-Type": "application/json" },
        });
      }
      if (!refreshed) {
        return new Response(JSON.stringify({ detail: "invalid_session" }), {
          status: 401, headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    };

    const [resA, resB] = await Promise.all([
      tabA.api("/auth/session"),
      tabB.api("/admin/dashboard"),
    ]);
    assert.equal(refreshCount, 1);
    assert.equal(resA.ok, true);
    assert.equal(resB.ok, true);
  } finally {
    if (originalNavigator) Object.defineProperty(globalThis, "navigator", originalNavigator);
    else delete globalThis.navigator;
  }
});

test("mutation retry after refresh uses rotated CSRF token", async () => {
  globalThis.document = { cookie: "hashti_csrf=csrf-old" };
  const csrfSeen = [];
  let refreshed = false;
  globalThis.fetch = async (url, options) => {
    csrfSeen.push({ url, csrf: options.headers.get("X-CSRF-Token") });
    if (url === "/api/auth/refresh") {
      refreshed = true;
      globalThis.document = { cookie: "hashti_csrf=csrf-new" };
      return new Response(JSON.stringify({ status: "ok" }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }
    if (!refreshed) {
      return new Response(JSON.stringify({ detail: "invalid_session" }), {
        status: 401, headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ saved: true }), {
      status: 200, headers: { "Content-Type": "application/json" },
    });
  };

  const result = await api("/admin/settings", { method: "PATCH", body: JSON.stringify({}) });
  assert.equal(result.saved, true);
  assert.deepEqual(csrfSeen, [
    { url: "/api/admin/settings", csrf: "csrf-old" },
    { url: "/api/auth/refresh", csrf: "csrf-old" },
    { url: "/api/admin/settings", csrf: "csrf-new" },
  ]);
});

test("401 without CSRF cookie skips useless refresh call", async () => {
  globalThis.document = { cookie: "" };
  const calls = [];
  globalThis.fetch = async (url) => {
    calls.push(url);
    return new Response(JSON.stringify({ detail: "invalid_session" }), {
      status: 401, headers: { "Content-Type": "application/json" },
    });
  };
  await assert.rejects(api("/auth/session"), (error) => (
    error instanceof ApiError && error.status === 401 && error.code === "invalid_session"
  ));
  assert.deepEqual(calls, ["/api/auth/session"]);
});

test("failed refresh rejects concurrent callers once without extra refreshes", async () => {
  globalThis.document = { cookie: "hashti_csrf=csrf-revoked" };
  let refreshCount = 0;
  globalThis.fetch = async (url) => {
    if (url === "/api/auth/refresh") {
      refreshCount += 1;
      await new Promise((resolve) => setTimeout(resolve, 10));
      globalThis.document = { cookie: "" };
      return new Response(JSON.stringify({ detail: "invalid_session" }), {
        status: 401, headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ detail: "invalid_session" }), {
      status: 401, headers: { "Content-Type": "application/json" },
    });
  };

  const settled = await Promise.allSettled([
    api("/auth/session"),
    api("/admin/dashboard"),
  ]);
  assert.equal(refreshCount, 1);
  assert.equal(settled[0].status, "rejected");
  assert.equal(settled[1].status, "rejected");
  assert.equal(settled[0].reason.status, 401);
  assert.equal(settled[1].reason.status, 401);
});

test("API errors are translated without exposing internals", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: "invalid_credentials" }), {
    status: 401, headers: { "Content-Type": "application/json" },
  });
  await assert.rejects(auth.guestLogin("09120000000", "wrong"), (error) => {
    assert.ok(error instanceof ApiError);
    assert.match(errorMessage(error), /درست نیست/);
    return true;
  });
});

test("OTP auth calls keep code and grant out of URLs", async () => {
  globalThis.document = { cookie: "hashti_csrf=test-token" };
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ challenge_id: "challenge", status: "complete_profile" }), {
      status: 200, headers: { "Content-Type": "application/json" },
    });
  };
  await auth.otpRequest("09120000000", "access");
  await auth.otpVerify("challenge", "09120000000", "access", "123456");
  assert.deepEqual(calls.map(({ url }) => url), [
    "/api/auth/guest/otp/request", "/api/auth/guest/otp/verify",
  ]);
  assert.equal(JSON.parse(calls[1].options.body).code, "123456");
  assert.equal(calls[1].options.credentials, "same-origin");
  assert.equal(calls[1].options.headers.get("X-CSRF-Token"), "test-token");
});

test("Persian mobile, Jalali and toman helpers", () => {
  assert.equal(normalizeMobile("+۹۸ ۹۱۲-۰۰۰ ۰۰۰۰"), "09120000000");
  assert.match(formatToman(125000), /۱۲۵٬۰۰۰ تومان/);
  assert.match(formatJalali("2026-11-23T12:00:00Z"), /۱۴۰۵/);
  assert.equal(persianDigits("5047061113404855"), "۵۰۴۷۰۶۱۱۱۳۴۰۴۸۵۵");
  assert.equal(isoToJalali("2026-11-23"), "1405/09/02");
  assert.equal(jalaliToIso("۱۴۰۵/۰۹/۰۲"), "2026-11-23");
  assert.equal(jalaliToIso("1405/13/01"), null);
});
