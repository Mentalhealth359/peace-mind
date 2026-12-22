import assert from "node:assert/strict";
import { test } from "node:test";
import { cutRepetition } from "../static/mentalhealth/aichat/repetition.js";

const runaways = [
  ["同じ文字", "つらい" + "あ".repeat(10), "つらいあ"],
  ["短い語句", "そう" + "とても".repeat(6), "そうとても"],
  ["文", "はい。" + "大丈夫ですよ。".repeat(3), "はい。大丈夫ですよ。"],
  ["英語の文", "I see. " + "You are not alone. ".repeat(3), "I see. You are not alone. "],
];
for (const [name, text, expected] of runaways) {
  test(`繰り返しを切る: ${name}`, () => assert.equal(cutRepetition(text), expected));
}

const natural = [
  "", "うん", "あははは", "……そうなんですね", "とてもとてもつらかったですね。",
  "ゆっくり、ゆっくりで大丈夫ですよ。", "大丈夫ですよ。大丈夫ですよ。", "a          ",
];
for (const text of natural) {
  test(`自然な文は切らない: 「${text}」`, () => assert.equal(cutRepetition(text), null));
}
