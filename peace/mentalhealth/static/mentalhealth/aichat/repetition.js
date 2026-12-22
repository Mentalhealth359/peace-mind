// 同じ文字や語句を延々と繰り返す「暴走」を見つける。

const MAX_UNIT_LENGTH = 40;

// 「ははは」「とてもとても」のような自然な繰り返しは残したいので、短い語句ほど多めに許す
function allowedRepeats(unitLength) {
  if (unitLength === 1) return 9;
  if (unitLength <= 4) return 5;
  return 2;
}

/**
 * 文の終わりが繰り返しになっていたら、最初の1回分だけ残した文を返す。なければ null。
 */
export function cutRepetition(text) {
  for (let unitLength = 1; unitLength <= MAX_UNIT_LENGTH; unitLength += 1) {
    const unit = text.slice(-unitLength);
    if (unit.length < unitLength) return null;
    if (!unit.trim()) continue;
    let start = text.length - unitLength;
    while (start >= unitLength && text.slice(start - unitLength, start) === unit) start -= unitLength;
    const repeats = (text.length - start) / unitLength;
    if (repeats > allowedRepeats(unitLength)) return text.slice(0, start + unitLength);
  }
  return null;
}
