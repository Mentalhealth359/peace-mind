import assert from "node:assert/strict";
import { test } from "node:test";
import { inspectDevice } from "../static/mentalhealth/aichat/device.js";
import { modelFor, TIER_ORDER, weightsUrl } from "../static/mentalhealth/aichat/models.js";
import { pageLanguage } from "../static/mentalhealth/aichat/language.js";
import { planAttempts, selectModel } from "../static/mentalhealth/aichat/select-model.js";

const GB = 1e9;
const BIG_GPU = { available: true, bufferBytes: 2 * 1024 ** 3, shaderF16: true };
const NO_GPU = { available: false, bufferBytes: null, shaderF16: false };

function device(overrides) {
  return {
    gpu: BIG_GPU, storageFreeBytes: 100 * GB, cachedTiers: [],
    memoryGB: 16, cpuCores: 8, mobile: false, ...overrides,
  };
}

const cases = [
  ["WebGPU と 16GB の PC", {}, "standard", "webgpu", "capable"],
  ["メモリーが8に丸められるブラウザ", { memoryGB: 8 }, "standard", "webgpu", "capable"],
  ["WebGPU なしで 8GB のノートPC", { gpu: NO_GPU, memoryGB: 8 }, "light", "wasm", "no-webgpu"],
  ["4GB のスマホ（WebGPU なし）", { gpu: NO_GPU, memoryGB: 4, mobile: true }, "light", "wasm", "mobile"],
  ["WebGPU と 8GB のスマホ", { memoryGB: 8, mobile: true }, "light", "webgpu", "mobile"],
  ["メモリーが取れない Safari", { memoryGB: null }, "light", "webgpu", "unknown"],
  ["何も取れない Safari", { gpu: NO_GPU, memoryGB: null, storageFreeBytes: null, cpuCores: null }, "light", "wasm", "no-webgpu"],
  ["大きい重みを扱えない GPU", { gpu: { ...BIG_GPU, bufferBytes: 256 * 1024 ** 2 } }, "light", "webgpu", "gpu-limit"],
  ["軽量も扱えない GPU", { gpu: { ...BIG_GPU, bufferBytes: 64 * 1024 ** 2 } }, "light", "wasm", "gpu-limit"],
  ["WebGPU と 4GB の PC", { memoryGB: 4 }, "light", "webgpu", "memory"],
  ["標準の分だけ空き容量が足りない PC", { storageFreeBytes: 1 * GB }, "light", "webgpu", "storage"],
  ["空き容量が足りないが標準をダウンロード済み", { storageFreeBytes: 0.1 * GB, cachedTiers: ["standard"] }, "standard", "webgpu", "capable"],
  ["軽量の分の空き容量もない端末", { storageFreeBytes: 0.3 * GB }, null, null, "storage"],
  ["メモリーが 2GB の端末", { memoryGB: 2, mobile: true }, null, null, "memory"],
];

for (const [name, overrides, tier, backend, reason] of cases) {
  test(`選ぶモデル: ${name}`, () => {
    assert.deepEqual(selectModel(device(overrides), "ja"), { tier, backend, reason });
  });
}

const JP = "LiquidAI/LFM2.5-1.2B-JP-ONNX";
const INSTRUCT = "LiquidAI/LFM2.5-1.2B-Instruct-ONNX";
const QWEN = "onnx-community/Qwen3.5-0.8B-Text-ONNX";
const languageCases = [
  ["標準・日本語表示", "ja", {}, "standard", JP],
  ["標準・英語表示", "en", {}, "standard", INSTRUCT],
  ["軽量・日本語表示", "ja", { gpu: NO_GPU }, "light", QWEN],
  ["軽量・英語表示", "en", { gpu: NO_GPU }, "light", QWEN],
  // Instruct は JP版より小さいので、JP版が入らない空き容量やGPUでも標準になる
  ["空き容量 1.1GB・日本語表示", "ja", { storageFreeBytes: 1.1 * GB }, "light", QWEN],
  ["空き容量 1.1GB・英語表示", "en", { storageFreeBytes: 1.1 * GB }, "standard", INSTRUCT],
  ["空き容量 0.8GB・英語表示", "en", { storageFreeBytes: 0.8 * GB }, "light", QWEN],
  ["256MiB までの GPU・英語表示", "en", { gpu: { ...BIG_GPU, bufferBytes: 256 * 1024 ** 2 } }, "standard", INSTRUCT],
];
for (const [name, language, overrides, tier, modelId] of languageCases) {
  test(`言語ごとのモデル: ${name}`, () => {
    const selected = selectModel(device(overrides), language);
    assert.equal(selected.tier, tier);
    assert.equal(modelFor(selected.tier, language).modelId, modelId);
  });
}

test("生成の設定は指示どおりの値", () => {
  assert.deepEqual(modelFor("standard", "ja").generation, { temperature: 0.3, repetition_penalty: 1.05 });
  assert.deepEqual(modelFor("standard", "en").generation, { temperature: 0.1, top_k: 50, repetition_penalty: 1.05 });
  assert.deepEqual(modelFor("light", "ja").generation, { temperature: 1.0, top_p: 1.0, top_k: 20, repetition_penalty: 1.05 });
  assert.deepEqual(modelFor("light", "en").chatTemplateOptions, { enable_thinking: false });
});

test("画面の言語: 日本語と英語以外は日本語として扱う", () => {
  for (const [documentLanguage, expected] of [["ja", "ja"], ["en", "en"], ["en-us", "en"], ["ko", "ja"], ["zh-hans", "ja"], ["", "ja"]]) {
    assert.equal(pageLanguage(documentLanguage), expected);
  }
});

test("試す順番は1段ずつ下げ、最後に WASM の軽量を試す", () => {
  assert.deepEqual(planAttempts({ tier: "standard", backend: "webgpu" }), [
    { tier: "standard", backend: "webgpu" }, { tier: "light", backend: "webgpu" }, { tier: "light", backend: "wasm" },
  ]);
  assert.deepEqual(planAttempts({ tier: "light", backend: "wasm" }), [{ tier: "light", backend: "wasm" }]);
  assert.deepEqual(planAttempts({ tier: null, backend: null }), []);
});

test("revision はブランチ名ではなくコミットのハッシュ", () => {
  for (const tier of TIER_ORDER) {
    for (const language of ["ja", "en"]) assert.match(modelFor(tier, language).revision, /^[0-9a-f]{40}$/);
  }
});

const emptyCache = { match: async () => undefined };

test("端末を調べる: 取れない値は不明（null）になる", async () => {
  const nav = { userAgent: "Mozilla/5.0 (Macintosh) Version/17.0 Safari/605.1.15", maxTouchPoints: 0 };
  assert.deepEqual(await inspectDevice("ja", { nav, cacheStorage: undefined }), {
    gpu: NO_GPU, storageFreeBytes: null, cachedTiers: [], memoryGB: null, cpuCores: null, mobile: false,
  });
});

test("端末を調べる: iPad は Mac と名乗ってもタブレットとして扱う", async () => {
  const nav = { userAgent: "Mozilla/5.0 (Macintosh) Version/17.0 Safari/605.1.15", maxTouchPoints: 5 };
  assert.equal((await inspectDevice("ja", { nav, cacheStorage: emptyCache })).mobile, true);
});

test("端末を調べる: GPU・空き容量・ダウンロード済みのモデル", async () => {
  const adapter = {
    limits: { maxBufferSize: 4e9, maxStorageBufferBindingSize: 1e9 }, features: new Set(["shader-f16"]), info: {},
  };
  const nav = {
    gpu: { requestAdapter: async () => adapter },
    storage: { estimate: async () => ({ quota: 10 * GB, usage: 3 * GB }) },
    userAgentData: { mobile: false }, deviceMemory: 8, hardwareConcurrency: 12,
  };
  const cacheStorage = { match: async (url) => (url === weightsUrl(modelFor("light", "ja")) ? {} : undefined) };
  assert.deepEqual(await inspectDevice("ja", { nav, cacheStorage }), {
    gpu: { available: true, bufferBytes: 1e9, shaderF16: true },
    storageFreeBytes: 7 * GB, cachedTiers: ["light"], memoryGB: 8, cpuCores: 12, mobile: false,
  });
  adapter.info.isFallbackAdapter = true;
  assert.equal((await inspectDevice("ja", { nav, cacheStorage })).gpu.available, false);
});

test("端末を調べる: ほかの言語のモデルがあっても、ダウンロード済みとは数えない", async () => {
  const cacheStorage = { match: async (url) => (url === weightsUrl(modelFor("standard", "ja")) ? {} : undefined) };
  assert.deepEqual((await inspectDevice("ja", { nav: {}, cacheStorage })).cachedTiers, ["standard"]);
  assert.deepEqual((await inspectDevice("en", { nav: {}, cacheStorage })).cachedTiers, []);
});
