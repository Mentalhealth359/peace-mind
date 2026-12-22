// AIチャットのモデルとライブラリーの設定。バージョンはすべてここで固定する。
// 変え方は docs/aichat-model-update.md を参照。

export const RUNTIME = {
  // 変えるときは integrity と views.py の TRANSFORMERS_SCRIPT_URL も合わせる。
  // ort/ の WASM は、この版が使う onnxruntime-web 1.31.0-dev.20260914-8d85527a0 と同じものにする。
  scriptUrl: "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2/dist/transformers.min.js",
  scriptIntegrity: "sha384-xFDNfwR3J/vPYzGjMr1VSM8LHIcA+ii2Ha4x+6WAuISKpT9I0dxgF/mVQW+I0kSd",
};

const MIB = 1024 * 1024;

// 段階ごとのモデル。byLanguage があれば画面の言語で選び、なければ全言語で同じものを使う。
export const MODELS = {
  light: {
    displayName: "Qwen3.5-0.8B",
    modelId: "onnx-community/Qwen3.5-0.8B-Text-ONNX",
    revision: "25cdf33f386b487a25f3d743e86442517bdb77ff",
    dtype: "q4",
    modelFileName: "model",                    // onnx/model_q4.onnx
    weightsFile: "onnx/model_q4.onnx_data",    // ダウンロード済みかどうかの確認に使う
    downloadBytes: 572_000_000,
    // 会話の終わりの記号。generation_config.json の eos には入っていないので、ここで指定する
    stopToken: "<|im_end|>",
    requirements: {
      webgpuRequired: false,
      desktopOnly: false,
      minMemoryGB: 4,
      minGpuBufferBytes: 128 * MIB,            // いちばん大きい重みが約127MB
    },
    // 考える過程を書き出すモードを切る（返事が遅くなり、画面にも出せないため）
    chatTemplateOptions: { enable_thinking: false },
    // temperature・top_p・top_k は Qwen/Qwen3.5-0.8B のモデルカードの「Non-thinking mode for text tasks」。
    // カードの presence_penalty 2.0 は Transformers.js にないので、repetition_penalty で繰り返しを抑える
    generation: { temperature: 1.0, top_p: 1.0, top_k: 20, repetition_penalty: 1.05 },
  },
  standard: {
    byLanguage: {
      ja: {
        displayName: "LFM2.5-1.2B-JP",
        modelId: "LiquidAI/LFM2.5-1.2B-JP-ONNX",
        revision: "26dcd28f768336eb3e8424cab958725f79a7a900",
        dtype: "q4",
        modelFileName: "model",
        weightsFile: "onnx/model_q4.onnx_data",
        downloadBytes: 1_223_000_000,
        stopToken: "<|im_end|>",
        requirements: {
          webgpuRequired: true,
          desktopOnly: true,
          minMemoryGB: 8,
          minGpuBufferBytes: 512 * MIB,        // 単語の埋め込みが1つで512MiBある
        },
        // モデルカードの推奨には min_p もあるが、Transformers.js が対応していないので使わない
        generation: { temperature: 0.3, repetition_penalty: 1.05 },
      },
      en: {
        displayName: "LFM2.5-1.2B-Instruct",
        modelId: "LiquidAI/LFM2.5-1.2B-Instruct-ONNX",
        revision: "10f72e70abf67ac0fd7ebf15bc5854726891d864",
        dtype: "q4",
        modelFileName: "model",
        weightsFile: "onnx/model_q4.onnx_data",
        downloadBytes: 854_000_000,
        stopToken: "<|im_end|>",
        requirements: {
          webgpuRequired: true,
          desktopOnly: true,
          minMemoryGB: 8,
          minGpuBufferBytes: 128 * MIB,        // いちばん大きい重みが64MiB。WebGPU の既定値に合わせる
        },
        generation: { temperature: 0.1, top_k: 50, repetition_penalty: 1.05 },
      },
    },
  },
};

// 性能の低い順。失敗したときは、この順で1つ下に移る
export const TIER_ORDER = ["light", "standard"];

// 返事を短めにして、待ち時間を減らす
export const MAX_REPLY_TOKENS = 320;

/** @param {"ja"|"en"} language 画面の言語（language.js の pageLanguage の結果） */
export function modelFor(tier, language) {
  const entry = MODELS[tier];
  return entry.byLanguage ? entry.byLanguage[language] : entry;
}

export function weightsUrl(model) {
  return `https://huggingface.co/${model.modelId}/resolve/${model.revision}/${model.weightsFile}`;
}
