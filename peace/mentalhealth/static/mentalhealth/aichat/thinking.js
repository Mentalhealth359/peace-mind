// 考える過程（<think>…</think>）を取り除く。モードは切ってあるが、それでも出たときのための備え。
export function stripThinking(text) {
  const answer = text
    .replace(/<think>[\s\S]*?<\/think>/gi, "")
    .replace(/^[\s\S]*<\/think>/i, "")           // 始まりのタグがなく、終わりだけ出たとき
    .replace(/<think>[\s\S]*$/i, "")             // まだ考えている途中
    .replace(/<(?:t(?:h(?:i(?:n(?:k)?)?)?)?)?$/i, "");   // タグが途中まで届いたとき
  return answer.trim();
}
