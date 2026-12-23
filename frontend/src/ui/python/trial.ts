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

export function explainRun(result: RunResult, code: string, different: boolean, ignorePrompts = false) {
  if (different && !ignorePrompts && /\binput\s*\(\s*[^)\s]/.test(code)) return 'input() 的提示文字也会算作输出，请去掉提示文字。'
  if (result.status === 'timeout') return '请检查循环是否能结束，或尝试更小的输入。'
  if (result.status !== 'error') return ''
  const message = result.stderr
  if (fullWidthWarning(code)) return '代码里的全角标点可能导致语法错误或变量名不匹配。'
  if (/IndentationError|TabError/.test(message)) return '请检查缩进，避免混用空格和 Tab。'
  if (/NameError/.test(message)) return '变量或函数尚未定义，请检查拼写、大小写和赋值顺序。'
  if (/TypeError/.test(message)) return '操作两边的类型可能不同。input() 返回字符串，计算整数前可用 int() 转换。'
  if (/ValueError/.test(message)) return '请检查输入格式，确认输入能转换成所需类型。'
  if (/EOFError/.test(message)) return '输入已经读完，请核对 input() 的次数和输入行数。'
  if (/SyntaxError/.test(message)) return '请检查括号、引号是否成对，语句末尾是否漏写冒号。'
  if (/ZeroDivisionError/.test(message)) return '除数为零，请检查边界情况。'
  if (/IndexError/.test(message)) return '下标越界，请检查序列长度。第一个元素的下标是 0。'
  return ''
}
