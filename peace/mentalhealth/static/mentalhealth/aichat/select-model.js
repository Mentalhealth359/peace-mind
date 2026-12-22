// 端末の情報（device.js の結果）から、使うモデルを決める。画面にもブラウザの機能にも触れない。
//
//   段階 | 条件（すべて満たすとき）
//   -----|------------------------------------------------------------------
//   標準 | パソコン、WebGPU あり、メモリー8GB以上、GPUでモデルの重みを扱える
//        | （日本語512MiB、英語128MiB）、空き容量がある（日本語 約1.35GB、英語 約0.94GB。
//        | ダウンロード済みなら不要）
//   軽量 | 標準の条件を1つでも満たさない、または値が「不明」
//   なし | メモリーが4GB未満と分かっている、または軽量の分（約0.63GB）の空きもない
//
// 段階の中で使うモデルは画面の言語で決まる（models.js の byLanguage）。
// WebGPU のない端末はメモリーが多くても軽量にする。CPUだけでの速度をまだ測っていないため。
// deviceMemory は実際より小さい値に丸められることがある（古い Chrome は最大8）。
import { modelFor, TIER_ORDER } from "./models.js";

// 保存の途中で足りなくならないよう、1割の余裕をみる
const STORAGE_MARGIN = 1.1;

function storageProblem(tier, model, device) {
  if (device.cachedTiers.includes(tier)) return null;
  if (device.storageFreeBytes === null) return "unknown";
  return device.storageFreeBytes < model.downloadBytes * STORAGE_MARGIN ? "storage" : null;
}

function memoryProblem(model, device) {
  if (device.memoryGB === null) return "unknown";
  return device.memoryGB < model.requirements.minMemoryGB ? "memory" : null;
}

function gpuProblem(model, device) {
  if (!device.gpu.available) return "no-webgpu";
  if (device.gpu.bufferBytes === null) return "unknown";
  return device.gpu.bufferBytes < model.requirements.minGpuBufferBytes ? "gpu-limit" : null;
}

function standardProblem(model, device) {
  const { webgpuRequired, desktopOnly } = model.requirements;
  return (desktopOnly && device.mobile ? "mobile" : null)
    ?? (webgpuRequired ? gpuProblem(model, device) : null)
    ?? memoryProblem(model, device)
    ?? storageProblem("standard", model, device);
}

/**
 * @param {object} device device.js の inspectDevice の結果
 * @param {"ja"|"en"} language 画面の言語
 * @returns {{tier: "standard"|"light"|null, backend: "webgpu"|"wasm"|null, reason: string}}
 */
export function selectModel(device, language) {
  const standard = modelFor("standard", language);
  const light = modelFor("light", language);
  const problem = standardProblem(standard, device);
  if (problem === null) return { tier: "standard", backend: "webgpu", reason: "capable" };

  // 軽量より下はないので、はっきり足りないと分かったときだけあきらめる
  const blocker = [memoryProblem(light, device), storageProblem("light", light, device)]
    .find((found) => found !== null && found !== "unknown");
  if (blocker) return { tier: null, backend: null, reason: blocker };

  return { tier: "light", backend: gpuProblem(light, device) ? "wasm" : "webgpu", reason: problem };
}

/** 失敗したときに試す順番。1段ずつ下げ、最後は WebGPU を使わずに軽量を試す。 */
export function planAttempts({ tier, backend }) {
  if (tier === null) return [];
  const attempts = TIER_ORDER.slice(0, TIER_ORDER.indexOf(tier) + 1).reverse()
    .map((name) => ({ tier: name, backend }));
  if (backend === "webgpu") attempts.push({ tier: "light", backend: "wasm" });
  return attempts;
}
