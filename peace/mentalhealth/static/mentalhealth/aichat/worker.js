// モデルを動かす Worker。views.aichat_runtime_view が専用の CSP を付けて配信する。
// 会話を受け取るのはここまでで、通信はライブラリーとモデルの取得だけに限られる。
import { cutRepetition } from "./repetition.js";

let runtime = null;   // { library, tokenizer, model, stopTokenIds, config }
let interruptFlag = null;
let interrupted = false;

async function importLibrary({ scriptUrl, scriptIntegrity }) {
  // import 文では integrity を確かめられないので、確かめてから読み込む
  const response = await fetch(scriptUrl, { integrity: scriptIntegrity });
  if (!response.ok) throw new Error(`Transformers.js を取得できません（${response.status}）`);
  const blobUrl = URL.createObjectURL(await response.blob());
  try {
    return await import(blobUrl);
  } finally {
    URL.revokeObjectURL(blobUrl);
  }
}

async function load(config) {
  interruptFlag = config.interruptFlag;
  const library = await importLibrary(config.runtime);
  // 有効のままだと .mjs が blob になり、自分のサイトの URL から読み込まれなくなる
  library.env.useWasmCache = false;
  library.env.backends.onnx.wasm.wasmPaths = config.ort;

  const { modelId, revision, dtype, modelFileName, stopToken } = config.model;
  // Transformers.js 4.3.2 は、トークナイザーの有無を確かめるときだけ revision を無視して main を見る。
  // この Worker が読むモデルは1つなので、URL のひな形ごと固定する
  library.env.remotePathTemplate = `{model}/resolve/${revision}/`;
  const tokenizer = await library.AutoTokenizer.from_pretrained(modelId, { revision });
  const model = await library.AutoModelForCausalLM.from_pretrained(modelId, {
    revision,
    dtype,
    device: config.backend,
    model_file_name: modelFileName,
    progress_callback: (info) => {
      if (info.status === "progress_total") postMessage({ type: "update", value: info.progress / 100 });
    },
  });
  const stopTokenIds = tokenizer.encode(stopToken, { add_special_tokens: false });
  runtime = { library, tokenizer, model, stopTokenIds, config };
}

async function generate(messages) {
  const { library, tokenizer, model, stopTokenIds, config } = runtime;
  interrupted = false;
  const tokens = [];
  let text = "";
  let repeated = false;

  class ReplyStreamer extends library.BaseStreamer {
    isPrompt = true;

    put(value) {
      if (this.isPrompt) { this.isPrompt = false; return; }
      tokens.push(...value[0]);
      // 文字の途中で切れたトークンは「�」になるので、そろうまで出さない
      const decoded = tokenizer.decode(tokens, { skip_special_tokens: true }).replace(/\uFFFD+$/, "");
      const cut = cutRepetition(decoded);
      repeated ||= cut !== null;
      text = cut ?? decoded;
      postMessage({ type: "update", value: text });
    }

    end() {}
  }

  class StopRequested extends library.StoppingCriteria {
    _call(inputIds) {
      const stop = repeated || interrupted || (interruptFlag !== null && Atomics.load(interruptFlag, 0) === 1);
      return new Array(inputIds.length).fill(stop);
    }
  }

  const inputs = tokenizer.apply_chat_template(messages, {
    ...config.model.chatTemplateOptions, add_generation_prompt: true, return_dict: true,
  });
  await model.generate({
    ...inputs,
    ...config.model.generation,
    do_sample: true,
    max_new_tokens: config.maxReplyTokens,
    eos_token_id: stopTokenIds,
    streamer: new ReplyStreamer(),
    stopping_criteria: new StopRequested(),
  });
  return text;
}

// 続けて使えない失敗（メモリー不足、GPUが失われた、WASMの異常終了）かどうか
function isFatal(error) {
  return error instanceof WebAssembly.RuntimeError
    || typeof error === "number"
    || /out of memory|bad_alloc|abort|device.{0,20}lost|allocation/i.test(String(error));
}

onmessage = async ({ data }) => {
  if (data.type === "interrupt") { interrupted = true; return; }
  try {
    const value = data.type === "load" ? await load(data) : await generate(data.messages);
    postMessage({ type: "done", value });
  } catch (error) {
    postMessage({ type: "error", message: String(error?.message ?? error), fatal: isFatal(error) });
  }
};
