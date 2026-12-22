// モデルを動かす Worker とのやりとり。試すたびに Worker を作り直すので、
// 失敗したモデルのメモリーは dispose() で確実に解放される。
import { MAX_REPLY_TOKENS, RUNTIME } from "./models.js";

class WorkerError extends Error {
  constructor(message, fatal) {
    super(message);
    this.fatal = fatal;
  }
}

function createInterruptFlag() {
  // WASM の計算中は Worker がメッセージを受け取れないので、共有メモリーで止める
  return globalThis.crossOriginIsolated ? new Int32Array(new SharedArrayBuffer(4)) : null;
}

/**
 * @param {{tier: string, backend: string}} attempt
 * @param {{model: object, urls: {worker: string, ort: object}, onProgress: (ratio: number) => void}} options
 */
export function createWorkerSession(attempt, { model, urls, onProgress }) {
  const worker = new Worker(urls.worker, { type: "module" });
  const interruptFlag = createInterruptFlag();
  let pending = null;   // 今待っている処理（読み込みか生成のどちらか1つ）

  function request(message, onUpdate) {
    return new Promise((resolve, reject) => {
      pending = { resolve, reject, onUpdate };
      worker.postMessage(message);
    });
  }

  worker.onmessage = ({ data }) => {
    if (!pending) return;
    if (data.type === "update") { pending.onUpdate(data.value); return; }
    const { resolve, reject } = pending;
    pending = null;
    if (data.type === "done") resolve(data.value);
    else reject(new WorkerError(data.message, data.fatal));
  };
  worker.onerror = (event) => {
    pending?.reject(new WorkerError(event.message || "Worker が止まりました", true));
    pending = null;
  };

  const session = {
    generate(messages, onText) {
      if (interruptFlag) Atomics.store(interruptFlag, 0, 0);
      return request({ type: "generate", messages }, onText);
    },
    interrupt() {
      if (interruptFlag) Atomics.store(interruptFlag, 0, 1);
      worker.postMessage({ type: "interrupt" });
    },
    dispose() {
      worker.terminate();
    },
  };

  return request({
    type: "load",
    backend: attempt.backend,
    model,
    maxReplyTokens: MAX_REPLY_TOKENS,
    runtime: RUNTIME,
    ort: urls.ort[attempt.backend],
    interruptFlag,
  }, onProgress).then(() => session, (error) => {
    session.dispose();
    throw error;
  });
}
