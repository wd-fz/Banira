import { errorHint } from './hints'
import type { RunResult } from './index'

// Match the server's line-by-line comparison, including trailing spaces and CRLF.
function normalize(text: string) {
  return text.replace(/\r\n/g, '\n').split('\n').map(line => line.trimEnd()).join('\n').replace(/\n+$/, '')
}

export function firstDifference(actual: string, expected: string) {
  const a = [...normalize(actual)], b = [...normalize(expected)]
  let line = 1, column = 1
  const show = (char?: string) => char == null ? '输出结束' : ({ '\n': '换行', ' ': '空格', '\t': '制表符' }[char] ?? '“' + char + '”')
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if (a[i] !== b[i]) return '第 ' + line + ' 行第 ' + column + ' 列，期望' + show(b[i]) + '，实际为' + show(a[i])
    if (a[i] === '\n') { line++; column = 1 } else column++
  }
  return ''
}

// Warn only about syntax outside ordinary Python strings and comments. Never
// normalize input or silently change the contents of a student's program.
export function fullWidthWarning(code: string) {
  let quote = ''
  for (let i = 0; i < code.length; i++) {
    const char = code[i]!
    if (quote) {
      if (char === '\\') i++
      else if (code.startsWith(quote, i)) { i += quote.length - 1; quote = '' }
      else if (char === '\n' && quote.length === 1) quote = ''
    } else if (char === '#') {
      const end = code.indexOf('\n', i)
      if (end === -1) break
      i = end
    } else if (char === '"' || char === "'") {
      quote = code.startsWith(char.repeat(3), i) ? char.repeat(3) : char
      i += quote.length - 1
    } else if (/[！-～“”‘’。、【】　]/u.test(char)) {
      return '发现全角符号或数字「' + char + '」，请检查是否需要切换到英文半角输入。系统不会自动替换。'
    }
  }
  return ''
}

/** Any prompt but an empty string is printed before the program's own output. */
export function promptHint(code: string) {
  return /\binput\s*\(\s*(?!(?:""|'')\s*\))[^)\s]/.test(code) ? 'input() 的提示文字也会算作输出，请去掉提示文字。' : ''
}

/** Why output that differs from the sample may differ, when the comparison shows a cause. */
function outputHint(actual: string, expected: string, code: string) {
  const prompt = promptHint(code)
  if (prompt) return prompt
  const mine = normalize(actual).split('\n'), wanted = normalize(expected).split('\n')
  if (mine.join('') === '') return '检查有没有用 print() 输出结果。'
  let row = 0
  while (row < mine.length && row < wanted.length && mine[row] === wanted[row]) row++
  const left = mine[row], right = wanted[row]
  if (left === undefined) return `比示例少了第 ${row + 1} 行及以后的内容。`
  if (right === undefined) return `比示例多了第 ${row + 1} 行及以后的内容。`
  const alike = (change: (text: string) => string) => change(left) === change(right)
  if (alike(text => text.replace(/\s+/g, ''))) return `第 ${row + 1} 行只有空格不同。`
  if (alike(text => text.toLowerCase())) return `第 ${row + 1} 行只有大小写不同。`
  if (alike(text => text.normalize('NFKC'))) return `第 ${row + 1} 行的标点或数字有全角和半角的差别。`
  return ''
}

/** What to try next after a run, for the sample it was compared with. */
export function explainRun(result: RunResult, code: string, expected?: string, ignorePrompts = false) {
  if (result.status === 'timeout') return '请检查循环是否能结束，或尝试更小的输入。'
  if (result.status === 'error') return errorHint(result.stderr, code)
  if (result.status !== 'ok' || expected === undefined || !firstDifference(result.stdout, expected)) return ''
  return outputHint(result.stdout, expected, ignorePrompts ? '' : code)
}
