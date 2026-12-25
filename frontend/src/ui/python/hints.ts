const halfWidth: Record<string, string> = {
  '（': '(', '）': ')', '【': '[', '】': ']', '｛': '{', '｝': '}', '，': ',', '、': ',', '：': ':', '；': ';', '。': '.',
  '“': '"', '”': '"', '‘': "'", '’': "'", '＝': '=', '＋': '+', '－': '-', '＊': '*', '／': '/', '％': '%', '＜': '<', '＞': '>', '！': '!',
}
const closing: Record<string, string> = { '(': ')', '[': ']', '{': '}' }

/**
 * Looks for the slips MicroPython reports only as "invalid syntax", and often one
 * line too late. Each answer names something found in the code, never a guess.
 */
function syntaxHint(code: string) {
  const open: { mark: string; line: number }[] = []
  // The code without strings and comments; `inside` rows continue an open bracket.
  const rows: { text: string; inside: boolean }[] = []
  let row = { text: '', inside: false }
  const nextRow = () => { rows.push(row); row = { text: '', inside: open.length > 0 } }
  const line = () => rows.length + 1
  for (let at = 0; at < code.length; at++) {
    const char = code[at]!
    if (char === '\n') { nextRow(); continue }
    if (char === '#') { while (at + 1 < code.length && code[at + 1] !== '\n') at++; continue }
    if (char === '"' || char === "'") {
      const mark = code.startsWith(char.repeat(3), at) ? char.repeat(3) : char
      const start = line()
      for (at += mark.length; !code.startsWith(mark, at); at++) {
        if (at >= code.length || (code[at] === '\n' && mark.length === 1)) return `第 ${start} 行的引号没有成对。`
        if (code[at] === '\n') nextRow()
        if (code[at] === '\\') at++
      }
      at += mark.length - 1
      row.text += '""'
      continue
    }
    if (halfWidth[char]) return `第 ${line()} 行的「${char}」是中文标点，要换成英文的「${halfWidth[char]}」。`
    if (char === '　') return `第 ${line()} 行有全角空格，要换成普通空格。`
    if (/[！-～]/.test(char)) return `第 ${line()} 行的「${char}」是全角字符，要换成英文输入法下的「${char.normalize('NFKC')}」。`
    if (closing[char]) open.push({ mark: char, line: line() })
    if (Object.values(closing).includes(char)) {
      const last = open.pop()
      if (!last) return `第 ${line()} 行多了一个「${char}」。`
      if (closing[last.mark] !== char) return `第 ${line()} 行的「${char}」和前面的「${last.mark}」不配对。`
    }
    row.text += char
  }
  nextRow()
  if (open[0]) return `第 ${open[0].line} 行的「${open[0].mark}」没有配对的「${closing[open[0].mark]}」。`

  let header = -1
  for (const [index, { text, inside }] of rows.entries()) {
    if (inside || !text.trim()) continue
    let flat = text
    while (/[([{][^()[\]{}]*[)\]}]/.test(flat)) flat = flat.replace(/[([{][^()[\]{}]*[)\]}]/g, '')
    const indent = (value: string) => value.length - value.trimStart().length
    if (header >= 0 && indent(text) <= indent(rows[header]!.text)) return `第 ${index + 1} 行要缩进：冒号下面的语句，行首空 4 格。`
    header = /:\s*$/.test(text) ? index : -1
    if (/^\s*(if|elif|while)\b.*[^=!<>:]=(?!=)/.test(flat)) return `第 ${index + 1} 行判断相等要用「==」，单个「=」是赋值。`
    if (/^\s*(if|elif|else|for|while|def|class|try|except|finally|with)\b/.test(flat) && !flat.includes(':') && !rows[index + 1]?.inside) {
      return `第 ${index + 1} 行末尾少了英文冒号「:」。`
    }
  }
  return undefined
}

/** One sentence in Chinese on a common mistake, shown above Python's own message. Empty when nothing certain can be said. */
export function errorHint(stderr: string, code: string): string {
  const [, kind = '', message = ''] = /^(\w+): ?(.*)$/.exec(stderr.trim().split('\n').at(-1) ?? '') ?? []
  const line = [...stderr.matchAll(/File "<程序>", line (\d+)/g)].at(-1)?.[1]
  const at = line ? `第 ${line} 行` : '程序'
  switch (kind) {
    case 'SyntaxError':
      return syntaxHint(code) ?? `${line ? `检查第 ${line} 行和它的上一行` : '检查代码'}：关键字有没有拼错，逗号、运算符有没有漏写。`
    case 'TabError':
      return '同一段代码混用了空格和 Tab，行首要统一用空格。'
    case 'IndentationError':
      return syntaxHint(code) ?? (message.startsWith('unexpected') ? `${at}行首多了空格，同一层的语句要左对齐。` : '有一行的缩进和上面的代码对不齐，同一层的语句行首空格数要相同。')
    case 'NameError': {
      const name = /name '(.+?)' is/.exec(message)?.[1]
      // MicroPython takes Chinese quotation marks for part of a name.
      return name ? syntaxHint(code) ?? `${at}用到的「${name}」尚未定义。检查拼写和大小写；如果它是文字，要加引号。` : ''
    }
    case 'EOFError':
      return `${at}的 input() 没有读到内容。每个 input() 读取一行，检查「运行时的输入」是否少了一行。`
    case 'TypeError':
      if (/NoneType/.test(message)) return `${at}用到了 None，也就是没有值。检查函数有没有 return，或者是不是把 print() 的结果存进了变量。`
      if (!/\bstr\b/.test(message) || !/\b(int|float)\b|__mul__: 'str', 'str'/.test(message)) return ''
      if (/\binput\(/.test(code)) return `${at}用文字做了数字运算。input() 读到的是文字，先用 int() 或 float() 转换成数字。`
      return /__add__|concatenate/.test(message)
        ? `${at}把文字和数字直接拼在一起了。先用 str() 把数字转换成文字。`
        : `${at}用文字做了数字运算。先用 int() 或 float() 把文字转换成数字。`
    case 'ValueError': {
      const value = /for (?:integer|int\(\)) with base 10: (["'])(.*)\1/.exec(message)?.[2]
      if (value === undefined) return /unpack/.test(message) ? `${at}等号左边的变量个数，和右边值的个数不一样。` : ''
      if (!value.trim()) return `${at}的 int() 读到了空行。检查「运行时的输入」。`
      if (/^\s*\S+(\s+\S+)+\s*$/.test(value)) return `${at}的 int() 一次只能转换一个整数，「${value}」里有多个值，先用 split() 分开。`
      if (/^\s*[-+]?\d*\.\d*\s*$/.test(value)) return `「${value}」是小数，${at}要用 float() 转换。`
      return `${at}的 int() 无法转换「${value}」，它不是整数。`
    }
    case 'ZeroDivisionError':
      return `${at}的除数是 0。`
    case 'IndexError':
      return `${at}的下标超出了范围。下标从 0 开始，最后一个是长度减 1。`
    default:
      return ''
  }
}
