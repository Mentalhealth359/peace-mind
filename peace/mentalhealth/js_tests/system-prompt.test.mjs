import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { systemMessage } from "../static/mentalhealth/aichat/system-prompt.js";
import { stripThinking } from "../static/mentalhealth/aichat/thinking.js";

const JAPANESE_CHARACTERS = /[\u3040-\u30ff\u4e00-\u9fff]/;

const contacts = JSON.parse(readFileSync(new URL("../help_contacts.json", import.meta.url), "utf8"));
const prompt = (language) => systemMessage(language, contacts).content;
const step = (language, number) => prompt(language).split("\n").find((line) => line.startsWith(`${number}. `));

// 専門家の代わりではないこと、先生への相談は、どちらの言語にも要る
const required = {
  ja: [/日本語で答えて/, /専門家の代わりではない/, /「先生に相談する」/],
  en: [/Always reply in English/, /not a substitute for .*professional/, /“Talk to a teacher”/],
};
for (const [language, patterns] of Object.entries(required)) {
  test(`AIへの指示に必要な内容が入っている: ${language}`, () => {
    assert.equal(systemMessage(language, contacts).role, "system");
    for (const pattern of patterns) assert.match(prompt(language), pattern);
  });
}

test("英語版は日本語が混ざらず、海外の番号も入っていない", () => {
  const content = prompt("en");
  assert.doesNotMatch(content, JAPANESE_CHARACTERS);
  assert.doesNotMatch(content, /988|911|116 ?123|741741/);
});

test("危ないときは、前向きな言葉を添えずに相談先を伝える（手順7では手順2をしない）", () => {
  assert.match(step("ja", 2), /7に当てはまるときはしない/);
  assert.match(step("ja", 7), /2の「別の見方」や前向きな一言は添えず/);
  assert.match(step("en", 2), /Skip this step whenever step 7 applies/);
  assert.match(step("en", 7), /do not do step 2/);
});

test("危ないときは、相談先が画面にも出ていることを伝える", () => {
  assert.match(step("ja", 7), /相談先はこの画面にも表示されています/);
  assert.match(step("en", 7), /These contacts are also shown on this screen/);
});

test("相談先の番号は help_contacts.json の値。TELL は入れない", () => {
  for (const language of ["ja", "en"]) {
    for (const name of ["ambulance", "police", "yorisoi"]) assert.ok(step(language, 7).includes(contacts[name]), name);
    assert.ok(!prompt(language).includes(contacts.tell));
    assert.doesNotMatch(prompt(language), /TELL/);
  }
  assert.match(step("en", 7), /press 2 .*10 a\.m\. to 10 p\.m\./);
  assert.doesNotMatch(prompt("en"), /24/);
});

const thinkingCases = [
  ["そのままの返事", "つらかったですね。", "つらかったですね。"],
  ["考えたあとの返事", "<think>\n考え中\n</think>\n\nつらかったですね。", "つらかったですね。"],
  ["まだ考えている途中", "<think>考え中", ""],
  ["始まりのタグがない", "考え中</think>つらかったですね。", "つらかったですね。"],
  ["タグが途中まで届いた", "<thi", ""],
];
for (const [name, text, expected] of thinkingCases) {
  test(`考える過程を表示しない: ${name}`, () => assert.equal(stripThinking(text), expected));
}
