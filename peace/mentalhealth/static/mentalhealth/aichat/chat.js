// AIチャットの画面。モデルは Worker の中で動き、会話はこの端末の外に出ない。
import { inspectDevice } from "./device.js";
import { ChatEngine, EngineUnavailableError } from "./engine.js";
import { pageLanguage } from "./language.js";
import { modelFor } from "./models.js";
import { planAttempts, selectModel } from "./select-model.js";
import { systemMessage } from "./system-prompt.js";
import { stripThinking } from "./thinking.js";
import { createWorkerSession } from "./worker-session.js";

let useStreaming = true;        // 文字化けの切り分け用に、まとめて表示へ切り替えられる

// ── 会話の自動消去 ─────────────────────────────────────
const IDLE_LIMIT_MS = 5 * 60 * 1000;      // 5分間操作がなければ会話を消す
const IDLE_WARNING_MS = 4 * 60 * 1000;    // 消える1分前にお知らせ

// ページを読み込んだときの画面の言語。使うモデルとAIへの指示を決める（入力された文の言語では決めない）
const LANGUAGE = pageLanguage(document.documentElement.lang);
const SYSTEM_MESSAGE = systemMessage(LANGUAGE, JSON.parse(document.getElementById("helpContacts").textContent));

// ── 状態（すべて揮発性メモリ。会話はブラウザの保存領域に一切書かない）──
let engine = null;
let isReady = false;         // モデルの読み込みが終わった
let selection = null;        // 選んだモデルの段階と理由
let approvedTiers = new Set();   // ダウンロード済み、または利用者が「始める」を押した段階
let isAwaitingStart = false;     // 「始める」が押されるのを待っている
let messages = [SYSTEM_MESSAGE];
let isBusy = false;          // 返事を生成中
let pendingBubble = null;    // 準備中に送られたメッセージへの返事の置き場所
let idleTimer = null;
let warnTimer = null;
let conversationId = 0;      // 会話を消すたびに増やす（消した後に古い返事が戻ってこないように）

const statusEl = document.getElementById("aiStatus");
const statusTextEl = document.getElementById("statusText");
const progressEl = document.getElementById("progress");
const fallbackLinksEl = document.getElementById("aiFallbackLinks");
const toolbarEl = document.getElementById("aiToolbar");
const chatViewEl = document.getElementById("aiChatView");
const chatWindowEl = document.getElementById("chatWindow");
const formEl = document.getElementById("chatForm");
const inputEl = document.getElementById("input");
const sendBtnEl = document.getElementById("sendBtn");
const endBtnEl = document.getElementById("endBtn");
const modelLabelEl = document.getElementById("modelLabel");
const modelNoteEl = document.getElementById("modelNote");
const startBtnEl = document.getElementById("startBtn");

function scrollToBottom() {
  chatWindowEl.scrollTop = chatWindowEl.scrollHeight;
}

function appendBubble(role, text) {
  const bubble = document.createElement("div");
  bubble.className = role === "user" ? "bubble bubble--mine" : "bubble";
  bubble.textContent = text;
  chatWindowEl.appendChild(bubble);
  scrollToBottom();
  return bubble;
}

// 会話とは別の、システムからのお知らせ（会話履歴には含めない）
function appendNotice(text) {
  const note = document.createElement("div");
  note.className = "chat-notice";
  note.textContent = text;
  chatWindowEl.appendChild(note);
  scrollToBottom();
}

function showGreeting() {
  appendBubble("assistant", gettext("こんにちは。今日はどんな気持ちですか？話したいことを、なんでも書いてみてください。"));
}

function hasConversation() {
  return messages.some((m) => m.role === "user");
}

// ── 会話の消去 ─────────────────────────────────────────
function clearConversation(noticeText) {
  clearTimeout(idleTimer);
  clearTimeout(warnTimer);
  conversationId += 1;
  messages = [SYSTEM_MESSAGE];
  pendingBubble = null;
  inputEl.value = "";
  chatWindowEl.replaceChildren();
  // 返事を書いている途中なら止める（止まるまでの返事は conversationId で捨てる）
  if (isBusy) engine?.interrupt();
  if (noticeText) appendNotice(noticeText);
  showGreeting();
  updateSendState();
}

// 操作があるたびに「5分」を数え直す
function resetIdleTimer() {
  clearTimeout(idleTimer);
  clearTimeout(warnTimer);
  if (!hasConversation()) return;
  warnTimer = setTimeout(() => {
    if (hasConversation()) appendNotice(gettext("あと1分で、この会話は自動で消えます。続けるときは、なにか入力してください。"));
  }, IDLE_WARNING_MS);
  idleTimer = setTimeout(() => {
    if (isBusy) { resetIdleTimer(); return; }   // 返事を書いている途中なら待つ
    clearConversation(gettext("5分間操作がなかったので、プライバシーを守るために会話を消去しました。"));
  }, IDLE_LIMIT_MS);
}

["input", "keydown", "pointerdown"].forEach((type) =>
  chatViewEl.addEventListener(type, resetIdleTimer, { passive: true })
);

endBtnEl.addEventListener("click", () => {
  if (!hasConversation()) return;
  clearConversation(gettext("会話を消去しました。話してくれて、ありがとう。"));
});

// ページを離れるとき（別のページへ移動・タブを閉じる）も必ず消す。
// 「戻る」ボタンでページが復元されたときに、前の会話が見えてしまうのを防ぐ。
window.addEventListener("pagehide", () => {
  conversationId += 1;
  if (isBusy) engine?.interrupt();
  messages = [SYSTEM_MESSAGE];
  pendingBubble = null;
  inputEl.value = "";
  chatWindowEl.replaceChildren();
});
window.addEventListener("pageshow", (e) => {
  if (e.persisted && !chatWindowEl.childElementCount) showGreeting();
});

// ── 送信 ───────────────────────────────────────────────
function updateSendState() {
  sendBtnEl.disabled = isBusy || pendingBubble !== null;
}

async function generateReply(bubble) {
  const myConversation = conversationId;
  const stillCurrent = () => myConversation === conversationId;
  isBusy = true;
  updateSendState();
  try {
    const reply = await engine.generate(messages, {
      isCancelled: () => !stillCurrent(),
      onText: (text) => {
        if (!stillCurrent() || !useStreaming) return;
        bubble.textContent = stripThinking(text) || "…";
        scrollToBottom();
      },
    });
    if (!stillCurrent()) return;
    const answer = stripThinking(reply);
    if (!answer) throw new Error("返事が空でした");
    bubble.textContent = answer;
    scrollToBottom();
    messages.push({ role: "assistant", content: answer });
    showReady();
  } catch (err) {
    console.error(err);
    if (err instanceof EngineUnavailableError) { showUnavailable(); return; }
    if (stillCurrent()) {
      // 返事のない発言を残すと、次の返事が2つ分の発言に答えてしまう
      messages.pop();
      bubble.textContent = gettext("ごめんなさい、うまく返事ができませんでした。もう一度送ってみてください。");
    }
  } finally {
    isBusy = false;
    updateSendState();
    resetIdleTimer();
    inputEl.focus();
  }
}

function waitingText() {
  return isAwaitingStart
    ? gettext("受け取りました。上の「始める」を押すと、準備ができしだいお返事します。")
    : gettext("受け取りました。準備ができたら、すぐにお返事しますね…");
}

function handleSend(userText) {
  if (isBusy || pendingBubble) return;
  messages.push({ role: "user", content: userText });
  appendBubble("user", userText);
  inputEl.value = "";
  inputEl.style.height = "";
  resetIdleTimer();

  if (!isReady) {
    // まだ準備中：メッセージは受け取っておき、準備ができたらすぐに返事をする
    pendingBubble = appendBubble("assistant", waitingText());
    pendingBubble.classList.add("bubble--waiting");
    updateSendState();
    return;
  }
  generateReply(appendBubble("assistant", "…"));
}

formEl.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = inputEl.value.trim();
  if (text) handleSend(text);
});

inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    formEl.requestSubmit();
  }
});

inputEl.addEventListener("input", () => {
  inputEl.style.height = "auto";
  inputEl.style.height = Math.min(inputEl.scrollHeight, 160) + "px";
});

document.getElementById("streamToggle").addEventListener("change", (e) => {
  useStreaming = e.target.checked;
});

// ── 準備（モデルの読み込み） ─────────────────────────────
function showUnavailable() {
  isReady = false;
  statusEl.className = "ai-status";
  statusTextEl.textContent =
    gettext("この端末では、AIチャットを使えません。") + " " +
    gettext("通信が不安定なときは、ページを再読み込みすると使えることがあります。下のボタンから、他の相談方法も利用できます。");
  progressEl.style.display = "none";
  modelNoteEl.textContent = "";
  fallbackLinksEl.style.display = "flex";
  toolbarEl.style.display = "none";
  chatViewEl.style.display = "none";
}

function showReady() {
  statusEl.className = "ai-status";
  statusTextEl.textContent = gettext("準備ができました。すべての処理はこの端末の中で行われます。");
  progressEl.style.display = "none";
}

function showProgress(ratio) {
  progressEl.value = ratio;
  statusTextEl.textContent = interpolate(
    gettext("AIを準備しています… %(percent)s%"), { percent: Math.round(ratio * 100) }, true
  );
}

function selectionReason() {
  const reasons = {
    capable: gettext("GPUとメモリーに余裕があるため"),
    "no-webgpu": gettext("GPUを使えないため"),
    "gpu-limit": gettext("GPUの性能に合わせたため"),
    mobile: gettext("スマホ・タブレットのため"),
    memory: gettext("メモリーの量に合わせたため"),
    storage: gettext("空き容量が少ないため"),
    unknown: gettext("性能を確認できなかったため"),
  };
  return reasons[selection.reason];
}

function modelNote(tier, isFallback) {
  if (isFallback) return gettext("うまく動かなかったため、軽量モデルに切り替えました");
  if (isAwaitingStart) {
    const chosen = tier === "standard"
      ? gettext("この端末に合わせて、標準モデルを選びました（%(reason)s）")
      : gettext("この端末に合わせて、軽量モデルを選びました（%(reason)s）");
    return interpolate(chosen, { reason: selectionReason() }, true);
  }
  if (tier === "standard") return gettext("この端末に合わせて、標準モデルを使っています");
  return interpolate(
    gettext("この端末に合わせて、軽量モデルを使っています（%(reason)s）"), { reason: selectionReason() }, true
  );
}

// 大きなダウンロードを無断で始めないよう、「始める」が押されるまで待つ
async function waitForStart(tier, isFallback) {
  const { displayName, downloadBytes } = modelFor(tier, LANGUAGE);
  isAwaitingStart = true;
  statusEl.className = "ai-status";
  progressEl.style.display = "none";
  statusTextEl.textContent = interpolate(
    gettext("AIチャットを始めるには、AIモデル「%(model)s」（約%(size)sGB）のダウンロードが必要です。通常は初回だけです。通信量が気になるときは、Wi-Fi につないでから始めてください。"),
    { model: displayName, size: (downloadBytes / 1e9).toFixed(1) }, true
  );
  modelNoteEl.textContent = modelNote(tier, isFallback);
  startBtnEl.hidden = false;
  if (pendingBubble) pendingBubble.textContent = waitingText();

  await new Promise((resolve) => startBtnEl.addEventListener("click", resolve, { once: true }));
  isAwaitingStart = false;
  approvedTiers.add(tier);
  startBtnEl.hidden = true;
  if (pendingBubble) pendingBubble.textContent = waitingText();
  inputEl.focus();   // 押したボタンが消えるので、次に使う入力欄へ移す
}

async function prepareAttempt({ tier, backend }, isFallback) {
  if (!approvedTiers.has(tier)) await waitForStart(tier, isFallback);
  statusEl.className = "ai-status loading";
  progressEl.style.display = "";
  showProgress(0);
  modelNoteEl.textContent = modelNote(tier, isFallback);
  modelLabelEl.textContent = interpolate(
    gettext("使用中のAIモデル: %(model)s（%(backend)s）"),
    { model: modelFor(tier, LANGUAGE).modelId, backend: backend === "webgpu" ? "WebGPU" : "CPU" }, true
  );
}

// Worker の中では相対URLの基準が変わるので、絶対URLにして渡す
function runtimeUrls() {
  const absolute = (name) => new URL(chatViewEl.dataset[name], location.href).href;
  return {
    worker: absolute("workerUrl"),
    ort: {
      webgpu: { mjs: absolute("ortWebgpuMjs"), wasm: absolute("ortWebgpuWasm") },
      wasm: { mjs: absolute("ortCpuMjs"), wasm: absolute("ortCpuWasm") },
    },
  };
}

async function initEngine() {
  const device = await inspectDevice(LANGUAGE);
  selection = selectModel(device, LANGUAGE);
  approvedTiers = new Set(device.cachedTiers);
  console.info("[AIチャット] 端末とモデル", device, selection);
  const urls = runtimeUrls();
  engine = new ChatEngine({
    attempts: planAttempts(selection),
    onAttempt: prepareAttempt,
    createSession: (attempt) => createWorkerSession(attempt, {
      model: modelFor(attempt.tier, LANGUAGE),
      urls,
      onProgress: showProgress,
    }),
  });

  try {
    await engine.start();
  } catch (err) {
    console.error(err);
    showUnavailable();
    return;
  }
  isReady = true;
  showReady();
  if (pendingBubble) {
    const bubble = pendingBubble;
    pendingBubble = null;
    bubble.classList.remove("bubble--waiting");
    bubble.textContent = "…";
    generateReply(bubble);
  } else {
    updateSendState();
  }
}

showGreeting();
updateSendState();
initEngine();
