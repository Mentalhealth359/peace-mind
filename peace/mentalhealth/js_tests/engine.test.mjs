import assert from "node:assert/strict";
import { beforeEach, mock, test } from "node:test";
import { ChatEngine, EngineUnavailableError } from "../static/mentalhealth/aichat/engine.js";

const ATTEMPTS = [
  { tier: "standard", backend: "webgpu" }, { tier: "light", backend: "webgpu" }, { tier: "light", backend: "wasm" },
];
const handlers = { onText: () => {}, isCancelled: () => false };
const key = ({ tier, backend }) => `${tier}/${backend}`;

beforeEach(() => mock.method(console, "warn", () => {}));

// plan は「段階/実行方法」ごとの { load?: Error, generate?: 関数 }
function setUp(plan) {
  const log = [];
  const engine = new ChatEngine({
    attempts: ATTEMPTS,
    onAttempt: (attempt, isFallback) => log.push(`${key(attempt)}${isFallback ? " 切替" : ""}`),
    createSession: async (attempt) => {
      const { load, generate = async () => `${key(attempt)}の返事` } = plan[key(attempt)] ?? {};
      if (load) throw load;
      return { generate, interrupt() {}, dispose: () => log.push(`${key(attempt)} 解放`) };
    },
  });
  return { engine, log };
}

test("読み込みに失敗したら軽いモデルに移る", async () => {
  const { engine, log } = setUp({ "standard/webgpu": { load: new Error("out of memory") } });
  assert.deepEqual(await engine.start(), ATTEMPTS[1]);
  assert.deepEqual(log, ["standard/webgpu", "light/webgpu 切替"]);
  assert.equal(await engine.generate([], handlers), "light/webgpuの返事");
});

test("WebGPU がだめなら WASM の軽量まで下げる", async () => {
  const load = new Error("WebGPU");
  const { engine } = setUp({ "standard/webgpu": { load }, "light/webgpu": { load } });
  assert.deepEqual(await engine.start(), ATTEMPTS[2]);
});

test("最初の生成に失敗したら、前のモデルを解放して同じ発言に答え直す", async () => {
  const { engine, log } = setUp({ "standard/webgpu": { generate: async () => { throw new Error("shader"); } } });
  await engine.start();
  assert.equal(await engine.generate([], handlers), "light/webgpuの返事");
  assert.deepEqual(log, ["standard/webgpu", "standard/webgpu 解放", "light/webgpu 切替"]);
});

test("一度動いたモデルは、一時的な失敗では下げず、致命的な失敗では下げる", async () => {
  const results = ["ok", new Error("一時的"), Object.assign(new Error("device lost"), { fatal: true })];
  const generate = async () => {
    const result = results.shift();
    if (result instanceof Error) throw result;
    return result;
  };
  const { engine } = setUp({ "standard/webgpu": { generate } });
  await engine.start();
  await engine.generate([], handlers);
  await assert.rejects(engine.generate([], handlers), /一時的/);
  assert.equal(await engine.generate([], handlers), "light/webgpuの返事");
});

test("軽量でも動かなければ「使えない」になる", async () => {
  const load = new Error("だめ");
  const { engine } = setUp(Object.fromEntries(ATTEMPTS.map((attempt) => [key(attempt), { load }])));
  await assert.rejects(engine.start(), EngineUnavailableError);
});

test("切り替え中に会話が消されたら、古い発言には答えない", async () => {
  const { engine } = setUp({ "standard/webgpu": { generate: async () => { throw new Error("shader"); } } });
  await engine.start();
  assert.equal(await engine.generate([], { ...handlers, isCancelled: () => true }), "");
});

test("onAttempt が終わるまで読み込みを始めない。下げたときも同じ", async () => {
  const approvals = [];
  const loaded = [];
  const engine = new ChatEngine({
    attempts: ATTEMPTS,
    onAttempt: () => new Promise((resolve) => approvals.push(resolve)),
    createSession: async (attempt) => {
      loaded.push(key(attempt));
      if (attempt.tier === "standard") throw new Error("だめ");
      return {};
    },
  });
  const started = engine.start();
  await new Promise(setImmediate);
  assert.deepEqual(loaded, []);
  approvals[0]();
  await new Promise(setImmediate);
  assert.deepEqual(loaded, ["standard/webgpu"]);
  approvals[1]();
  await started;
  assert.deepEqual(loaded, ["standard/webgpu", "light/webgpu"]);
});
