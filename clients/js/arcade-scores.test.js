// node --test clients/js/arcade-scores.test.js: arcade-scores.js with a stubbed fetch and location; no network.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const FILE = path.join(__dirname, "arcade-scores.js");
const A = require(FILE);
const API = "https://api.play.danielstephenson.dev";

let calls, session, answers;
function setUp(href, { signedIn = true, statuses = [] } = {}) {
  const url = new URL(href);
  globalThis.location = { protocol: url.protocol, hostname: url.hostname, href, assign: (u) => calls.push({ nav: u }) };
  calls = [];
  session = signedIn === "fail" ? "fail" : { signedIn, displayName: signedIn ? "Dan S" : null, needsDisplayName: false };
  answers = statuses.slice();
  A._reset(1);
}
globalThis.fetch = async (url, init = {}) => {
  calls.push({ url, method: init.method || "GET", credentials: init.credentials, headers: init.headers, body: init.body });
  if (url === API + "/v1/session") {
    if (session === "fail") throw new TypeError("Failed to fetch");
    return { ok: true, status: 200, json: async () => session };
  }
  if (url.startsWith(API + "/v1/boards/")) {
    return { ok: true, status: 200, json: async () => ({ entries: [{ rank: 1, displayName: "Dan S", value: 9 }], verified: false }) };
  }
  const next = answers.length ? answers.shift() : 200;
  if (next === "fail") throw new TypeError("Failed to fetch");
  if (next === "badjson") return { ok: true, status: 200, json: async () => { throw new SyntaxError("bad body"); } };
  return { ok: next < 400, status: next, json: async () => ({ ok: true }) };
};
const posts = () => calls.filter((c) => c.method === "POST");
const settle = () => new Promise((r) => setTimeout(r, 20));
const GAME = "https://frog.play.danielstephenson.dev/index.html";

test("is under 5 KB and exposes the documented calls", () => {
  assert.ok(fs.statSync(FILE).size < 5120, `${fs.statSync(FILE).size} bytes`);
  for (const name of ["submit", "submitScore", "unlock", "whoami", "top", "signIn", "personalBest", "keepBest"]) assert.equal(typeof A[name], "function");
  assert.equal(globalThis.ArcadeScores, A);
});

test("a signed-in player's score and unlock are credentialed JSON writes", async () => {
  setUp(GAME);
  assert.deepEqual(await A.submit("fastest-crossing", 41.7, "seed-1"), { ok: true });
  await A.submitScore("fastest-crossing", 40);
  await A.unlock("first-win");
  const [a, b, c] = posts();
  assert.equal(a.url, API + "/v1/scores/fastest-crossing");
  assert.deepEqual(JSON.parse(a.body), { value: 41.7, run: "seed-1" });
  assert.deepEqual(JSON.parse(b.body), { value: 40 });
  assert.equal(c.url, API + "/v1/achievements/first-win");
  assert.deepEqual(JSON.parse(c.body), {});
  for (const p of [a, b, c]) {
    assert.equal(p.credentials, "include");
    assert.deepEqual(p.headers, { "Content-Type": "application/json", "X-Play-Client": "1" });
  }
  assert.equal(calls.filter((x) => x.url === API + "/v1/session").length, 1, "the session is asked once a minute");
});

test("whoami reports the display name, and null off arcade", async () => {
  setUp(GAME);
  assert.deepEqual(await A.whoami(), { signedIn: true, displayName: "Dan S" });
  setUp("http://localhost:8000/");
  assert.equal(await A.whoami(), null);
  assert.deepEqual(calls, []);
});

test("nothing is sent for a signed-out player", async () => {
  setUp(GAME, { signedIn: false });
  assert.equal(await A.submit("fastest-crossing", 3), null);
  assert.equal(await A.unlock("first-win"), null);
  assert.deepEqual(posts(), []);
});

for (const href of ["http://localhost:8000/", "https://fishe.danielstephenson.dev/", "http://frog.play.danielstephenson.dev/",
                    "https://api.play.danielstephenson.dev/", "https://danielstephenson.dev/play",
                    "https://frog.play.danielstephenson.dev.evil.example/"]) {
  test(`nothing is sent from ${href}`, async () => {
    setUp(href);
    assert.equal(await A.submit("fastest-crossing", 3), null);
    assert.equal(await A.unlock("first-win"), null);
    assert.deepEqual(await A.top("fastest-crossing"), []);
    assert.deepEqual(calls, []);
  });
}

test("malformed calls send nothing and never throw", async () => {
  setUp(GAME);
  for (const args of [["Bad Board", 1], ["../admin", 1], ["b-1", "1"], ["b-1", NaN], ["b-1", Infinity], ["b-1", 1, "a b"], [undefined, 1]]) {
    assert.equal(await A.submit(...args), null, JSON.stringify(args));
  }
  assert.equal(await A.unlock("X"), null);
  assert.equal(await A.unlock(), null);
  assert.deepEqual(calls, []);
});

test("a server error or network failure is retried once; a refusal is final", async () => {
  setUp(GAME, { statuses: [503, 503, 503] });
  assert.equal(await A.unlock("first-win"), null);
  await settle();
  assert.equal(posts().length, 2);
  setUp(GAME, { statuses: ["fail", 200] });
  await A.unlock("first-win");
  await settle();
  assert.equal(posts().length, 2);
  setUp(GAME, { statuses: [422] });
  assert.equal(await A.submit("fastest-crossing", -1), null);
  await settle();
  assert.equal(posts().length, 1);
});

test("an unreadable answer, first or on the retry, resolves to null with no unhandled rejection", async () => {
  const unhandled = [];
  const onUnhandled = (e) => unhandled.push(e);
  process.on("unhandledRejection", onUnhandled);
  setUp(GAME, { statuses: ["badjson", 503, "badjson"] });
  assert.equal(await A.unlock("first-win"), null);
  assert.equal(await A.unlock("first-win"), null);
  await settle();
  process.off("unhandledRejection", onUnhandled);
  assert.equal(posts().length, 3);
  assert.deepEqual(unhandled, []);
});

test("an unknown session (service down) still tries the report", async () => {
  setUp(GAME, { signedIn: "fail" });
  await A.unlock("first-win");
  assert.equal(posts().length, 1);
});

test("top reads this game's board, public and capped", async () => {
  setUp(GAME);
  assert.deepEqual(await A.top("fastest-crossing", 500), [{ rank: 1, displayName: "Dan S", value: 9 }]);
  assert.equal(calls[0].url, API + "/v1/boards/frog/fastest-crossing?limit=100");
  assert.equal(calls[0].credentials, undefined);
});

test("signIn navigates the top window to the service with a return", () => {
  setUp(GAME);
  globalThis.top = { location: { assign: (u) => calls.push({ top: u }) } };
  A.signIn();
  assert.deepEqual(calls, [{ top: API + "/signin?return=" + encodeURIComponent(GAME) }]);
  delete globalThis.top;
});

// ---- personal bests: this browser only

function useStorage(value) {
  Object.defineProperty(globalThis, "localStorage", { configurable: true, ...value });
}
function fakeStorage(initial = {}) {
  const data = new Map(Object.entries(initial));
  const store = {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: () => assert.fail("nothing is removed"),
    clear: () => assert.fail("nothing is cleared"),
  };
  useStorage({ value: store });
  return data;
}

test("keepBest keeps the better value in each order, under its own key, and sends nothing", () => {
  setUp(GAME);
  const data = fakeStorage({ "belfry-best": "77" });
  assert.equal(A.personalBest("most-home"), null);
  assert.deepEqual(A.keepBest("most-home", 12, "desc"), { best: 12, improved: true });
  assert.deepEqual(A.keepBest("most-home", 9, "desc"), { best: 12, improved: false });
  assert.deepEqual(A.keepBest("most-home", 12, "desc"), { best: 12, improved: false });
  assert.deepEqual(A.keepBest("most-home", 30, "desc"), { best: 30, improved: true });
  assert.deepEqual(A.keepBest("fastest", 9.5, "asc"), { best: 9.5, improved: true });
  assert.deepEqual(A.keepBest("fastest", 12, "asc"), { best: 9.5, improved: false });
  assert.deepEqual(A.keepBest("fastest", 8, "asc"), { best: 8, improved: true });
  assert.equal(A.personalBest("most-home"), 30);
  assert.deepEqual([...data], [["belfry-best", "77"], ["arcade-best:most-home", "30"], ["arcade-best:fastest", "8"]]);
  assert.deepEqual(calls, []);
});

test("personal bests work off arcade, and a stored value that is not a number counts as none", () => {
  setUp("http://localhost:8000/");
  fakeStorage({ "arcade-best:most-home": "lots", "arcade-best:other": "" });
  assert.equal(A.personalBest("most-home"), null);
  assert.equal(A.personalBest("other"), null);
  assert.deepEqual(A.keepBest("most-home", 3, "desc"), { best: 3, improved: true });
  assert.deepEqual(calls, []);
});

test("blocked storage keeps the best for the page's lifetime and never throws", () => {
  setUp(GAME);
  useStorage({ get: () => { throw new Error("SecurityError"); } });
  assert.equal(A.personalBest("most-home"), null);
  assert.deepEqual(A.keepBest("most-home", 5, "desc"), { best: 5, improved: true });
  assert.deepEqual(A.keepBest("most-home", 4, "desc"), { best: 5, improved: false });
  assert.equal(A.personalBest("most-home"), 5);
});

test("a full storage that still reads does not hide the newer best", () => {
  setUp(GAME);
  useStorage({ value: { getItem: () => "5", setItem: () => { throw new Error("QuotaExceededError"); } } });
  assert.deepEqual(A.keepBest("most-home", 8, "desc"), { best: 8, improved: true });
  assert.equal(A.personalBest("most-home"), 8);
});

test("a malformed personal best is ignored", () => {
  setUp(GAME);
  const data = fakeStorage();
  for (const args of [["Bad Board", 1, "desc"], ["b-1", "1", "desc"], ["b-1", NaN, "desc"], ["b-1", 1], ["b-1", 1, "up"]]) {
    assert.equal(A.keepBest(...args), null, JSON.stringify(args));
  }
  assert.equal(A.personalBest("../x"), null);
  assert.equal(data.size, 0);
});

test("a signed-out player's best is kept and still never sent", async () => {
  setUp(GAME, { signedIn: false });
  fakeStorage();
  A.keepBest("most-home", 40, "desc");
  await A.submit("most-home", 40);
  assert.deepEqual(posts(), []);
  assert.equal(A.personalBest("most-home"), 40);
});

test("an unlock a loaded save had already earned is sent but not announced", async () => {
  const heard = [];
  globalThis.dispatchEvent = (e) => heard.push(e.detail);
  if (!globalThis.CustomEvent) globalThis.CustomEvent = class { constructor(type, o) { this.type = type; this.detail = o.detail; } };
  setUp(GAME);
  await A.unlock("first-win", true);
  await settle();
  assert.equal(posts().length, 1);
  assert.deepEqual(heard, []);
});

test("unlock and reached announce to the page, signed in or not, and only unlock calls the service", async () => {
  const heard = [];
  globalThis.dispatchEvent = (e) => heard.push([e.type, e.detail]);
  if (!globalThis.CustomEvent) globalThis.CustomEvent = class { constructor(type, o) { this.type = type; this.detail = o.detail; } };
  setUp(GAME, { signedIn: false });
  await A.unlock("first-win");
  A.reached("level-2");
  A.reached("../x");
  await A.unlock(7);
  assert.deepEqual(heard, [["arcade:reached", "first-win"], ["arcade:reached", "level-2"]]);
  assert.equal(posts().length, 0);
  setUp(GAME);
  A.reached("level-3");
  await settle();
  assert.equal(calls.length, 0);
  globalThis.dispatchEvent = () => { throw new Error("no"); };
  await A.unlock("first-win");
  assert.equal(posts().length, 1);
  delete globalThis.dispatchEvent;
});
