// AIチャットが対応する言語。ほかの言語の画面は日本語で表示されるので、日本語として扱う。
const SUPPORTED = ["ja", "en"];

/** ページの言語（<html lang>。Django の言語設定がそのまま入る）から、使う言語を決める。 */
export function pageLanguage(documentLanguage) {
  const base = documentLanguage.toLowerCase().split("-")[0];
  return SUPPORTED.includes(base) ? base : "ja";
}
