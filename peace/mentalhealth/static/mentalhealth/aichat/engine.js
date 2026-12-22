// モデルの読み込みと、失敗したときに1段下げる処理。

export class EngineUnavailableError extends Error {}

export class ChatEngine {
  /**
   * @param {object} options
   * @param {{tier: string, backend: string}[]} options.attempts 試す順番
   * @param {(attempt: object) => Promise<object>} options.createSession モデルを読み込む処理
   * @param {(attempt: object, isFallback: boolean) => void | Promise<void>} [options.onAttempt]
   *   読み込む前に呼ぶ。Promise を返すと、終わるまで読み込みを始めない（ダウンロードの同意を待つため）
   */
  constructor({ attempts, createSession, onAttempt = () => {} }) {
    this.attempts = attempts;
    this.createSession = createSession;
    this.onAttempt = onAttempt;
    this.index = 0;
    this.session = null;
    this.hasReplied = false;
  }

  async start() {
    while (this.index < this.attempts.length) {
      const attempt = this.attempts[this.index];
      await this.onAttempt(attempt, this.index > 0);
      try {
        this.session = await this.createSession(attempt);
        this.hasReplied = false;
        return attempt;
      } catch (error) {
        console.warn(`[AIチャット] ${attempt.tier}/${attempt.backend} を読み込めませんでした。`, error);
        this.index += 1;
      }
    }
    throw new EngineUnavailableError("この端末で動くモデルがありません");
  }

  /** @param {{onText: (text: string) => void, isCancelled: () => boolean}} handlers */
  async generate(messages, { onText, isCancelled }) {
    if (!this.session) throw new EngineUnavailableError("モデルが読み込まれていません");
    try {
      const reply = await this.session.generate(messages, onText);
      this.hasReplied = true;
      return reply;
    } catch (error) {
      // 一度は動いたモデルの一時的な失敗なら、下げずに送り直してもらう
      if (this.hasReplied && !error.fatal) throw error;
      console.warn("[AIチャット] 返事を作れなかったので、1段下げます。", error);
      this.session.dispose();
      this.session = null;
      this.index += 1;
    }
    await this.start();
    return isCancelled() ? "" : this.generate(messages, { onText, isCancelled });
  }

  interrupt() {
    this.session?.interrupt();
  }
}
