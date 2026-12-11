export const num = (v: number) => Math.round(v).toLocaleString('ko-KR')
export const signed = (v: number) => (v > 0 ? '+' : '') + num(v)
export const pct = (v: number) => `${Math.round(v * 100)}%`
export const pct1 = (v: number) => `${(v * 100).toFixed(1)}%`

// Korean particle after a word: 이/가, 은/는 and so on, by whether the last syllable ends in a consonant.
export function josa(word: string, withFinal: string, withoutFinal: string) {
  const c = word.charCodeAt(word.length - 1)
  const hasFinal = c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 !== 0
  return word + (hasFinal ? withFinal : withoutFinal)
}

// Last word of a cell name such as "마포구 연남동".
export const dong = (name: string) => name.split(' ').pop() ?? name

export const UP = [200, 112, 58]
export const DOWN = [74, 118, 168]
export const rgb = (c: number[], a = 1) => `rgba(${c.join(',')},${a})`
