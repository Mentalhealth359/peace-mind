// 端末の性能を調べる。結果はモデル選びにだけ使い、どこにも送らない。
// 取れなかった値は null（不明）にする。
import { modelFor, TIER_ORDER, weightsUrl } from "./models.js";

function isMobile(nav) {
  if (typeof nav.userAgentData?.mobile === "boolean") return nav.userAgentData.mobile;
  const userAgent = nav.userAgent ?? "";
  // iPadOS の Safari は Mac と名乗るので、タッチできるかどうかで見分ける
  return /Android|iPhone|iPad|iPod|Mobile/i.test(userAgent)
    || (/Macintosh/.test(userAgent) && (nav.maxTouchPoints ?? 0) > 1);
}

async function inspectGpu(nav) {
  const none = { available: false, bufferBytes: null, shaderF16: false };
  if (!nav.gpu) return none;
  try {
    const adapter = await nav.gpu.requestAdapter();
    // isFallbackAdapter は CPU で GPU をまねているだけなので、WASM より遅い
    if (!adapter || adapter.info?.isFallbackAdapter) return none;
    const { maxBufferSize, maxStorageBufferBindingSize } = adapter.limits;
    return {
      available: true,
      // 重みは「確保できる大きさ」と「計算に渡せる大きさ」の両方に収まる必要がある
      bufferBytes: Math.min(maxBufferSize, maxStorageBufferBindingSize) || null,
      shaderF16: adapter.features.has("shader-f16"),
    };
  } catch (error) {
    console.warn("[AIチャット] WebGPU を調べられませんでした。", error);
    return none;
  }
}

async function freeStorageBytes(nav) {
  try {
    const { quota, usage } = await nav.storage.estimate();
    return Number.isFinite(quota) && Number.isFinite(usage) ? quota - usage : null;
  } catch {
    return null;   // 対応していないブラウザ。「不明」として扱う
  }
}

async function cachedTiers(cacheStorage, language) {
  const cached = [];
  for (const tier of TIER_ORDER) {
    try {
      if (await cacheStorage.match(weightsUrl(modelFor(tier, language)))) cached.push(tier);
    } catch {
      return [];   // プライベートモードなどでキャッシュを使えない
    }
  }
  return cached;
}

/** @param {"ja"|"en"} language ダウンロード済みかどうかを、この言語のモデルで確かめる */
export async function inspectDevice(language, { nav = navigator, cacheStorage = globalThis.caches } = {}) {
  const [gpu, storageFreeBytes, cached] = await Promise.all([
    inspectGpu(nav), freeStorageBytes(nav), cachedTiers(cacheStorage, language),
  ]);
  return {
    gpu,
    storageFreeBytes,
    cachedTiers: cached,
    memoryGB: nav.deviceMemory ?? null,
    cpuCores: nav.hardwareConcurrency ?? null,
    mobile: isMobile(nav),
  };
}
