import { expect, test } from '@playwright/test'
import { issueText } from '../src/app/format'
import { errorHint } from '../src/ui/python/hints'
import { explainRun, firstDifference } from '../src/ui/python/trial'

// Each pair is what MicroPython and CPython really print for the program beside it.
const at = (line: number, message: string) => `Traceback (most recent call last):\n  File "<程序>", line ${line}, in <module>\n${message}`
const mistakes: [string, string, string[], string][] = [
  ['a Chinese bracket', 'n = int(input())\nprint(n）', [at(3, 'SyntaxError: invalid syntax'), at(2, "SyntaxError: invalid character '）' (U+FF09)")],
    '第 2 行的「）」是中文标点，要换成英文的「)」。'],
  ['Chinese quotation marks', 'print(“你好”)', [at(1, "NameError: name '“你好”' isn't defined"), at(1, "SyntaxError: invalid character '“' (U+201C)")],
    '第 1 行的「“」是中文标点，要换成英文的「"」。'],
  ['a missing colon', 'for i in range(3)\n    print(i)', [at(1, 'SyntaxError: invalid syntax'), at(1, "SyntaxError: expected ':'")],
    '第 1 行末尾少了英文冒号「:」。'],
  ['a missing indent', 'for i in range(3):\nprint(i)', [at(2, 'SyntaxError: invalid syntax'), at(2, "IndentationError: expected an indented block after 'for' statement on line 1")],
    '第 2 行要缩进：冒号下面的语句，行首空 4 格。'],
  ['an open bracket', 'print((1 + 2)', [at(2, 'SyntaxError: invalid syntax'), at(1, "SyntaxError: '(' was never closed")],
    '第 1 行的「(」没有配对的「)」。'],
  ['one equals sign in a test', 'if a = 1:\n    print(a)', [at(1, 'SyntaxError: invalid syntax'), at(1, "SyntaxError: invalid syntax. Maybe you meant '==' or ':=' instead of '='?")],
    '第 1 行判断相等要用「==」，单个「=」是赋值。'],
  ['input used as a number', 'n = input()\nprint(n * n)', [at(2, "TypeError: unsupported types for __mul__: 'str', 'str'"), at(2, "TypeError: can't multiply sequence by non-int of type 'str'")],
    '第 2 行用文字做了数字运算。input() 读到的是文字，先用 int() 或 float() 转换成数字。'],
  ['text joined to a number', 'print("和是" + 3)', [at(1, "TypeError: unsupported types for __add__: 'str', 'int'"), at(1, 'TypeError: can only concatenate str (not "int") to str')],
    '第 1 行把文字和数字直接拼在一起了。先用 str() 把数字转换成文字。'],
  ['two numbers on one line', 'n = int(input())', [at(1, "ValueError: invalid syntax for integer with base 10: '3 4'"), at(1, "ValueError: invalid literal for int() with base 10: '3 4'")],
    '第 1 行的 int() 一次只能转换一个整数，「3 4」里有多个值，先用 split() 分开。'],
  ['too little input', 'a = int(input())\nb = int(input())', [at(2, 'EOFError: EOF when reading a line')],
    '第 2 行的 input() 没有读到内容。每个 input() 读取一行，检查「运行时的输入」是否少了一行。'],
  // Punctuation inside text and comments is fine, so the hint has to look past it.
  ['a mistake after Chinese text', '# 说明：（例）\nprint("你好，世界")\nfor i in range(3)\n    print(i)', [at(3, 'SyntaxError: invalid syntax')],
    '第 3 行末尾少了英文冒号「:」。'],
  ['a sum with None', 'a = print(1)\nprint(a + 1)', [at(2, "TypeError: unsupported types for __add__: 'NoneType', 'int'"), at(2, "TypeError: unsupported operand type(s) for +: 'NoneType' and 'int'")],
    '第 2 行用到了 None，也就是没有值。检查函数有没有 return，或者是不是把 print() 的结果存进了变量。'],
  // Nothing certain can be said about this one, so Python's own message stands alone.
  ['a missing key', 'd = {}\nprint(d["a"])', [at(2, 'KeyError: a'), at(2, "KeyError: 'a'")], ''],
]
for (const [name, code, errors, hint] of mistakes) {
  test('explains ' + name + ' the same way for both Python versions', () => {
    for (const error of errors) expect(errorHint(error, code)).toBe(hint)
  })
}

test('compares output the way the judge does and names the first difference', () => {
  expect(firstDifference('9 \r\n\n', '9')).toBe('')
  expect(firstDifference(' 9', '9')).toBe('第 1 行第 1 列，期望“9”，实际为空格')
  expect(firstDifference('1\n8', '1\n9')).toBe('第 2 行第 1 列，期望“9”，实际为“8”')
  for (const [stdout, expected, text, code] of [
    ['', '9', '检查有没有用 print() 输出结果。'],
    ['1\n2', '1\n2\n3', '比示例少了第 3 行及以后的内容。'],
    ['1\n2\n3', '1\n2', '比示例多了第 3 行及以后的内容。'],
    ['1 ,2', '1,2', '第 1 行只有空格不同。'],
    ['YES', 'Yes', '第 1 行只有大小写不同。'],
    ['1，2', '1,2', '第 1 行的标点或数字有全角和半角的差别。'],
    // The position says all there is to say about these.
    ['1\n8', '1\n9', ''],
    ['9', '9', ''],
    ['请输入9', '9', 'input() 的提示文字也会算作输出，请去掉提示文字。', 'n = input("请输入")\nprint(n)'],
  ] as const) expect(explainRun({ status: 'ok', stdout, stderr: '', engine: 'micropython' }, code ?? '', expected)).toBe(text)
})

test('problems from the server name the field in the words on screen', () => {
  expect(issueText({ path: 'rows[2].username', message: '账号已存在。' })).toBe('第 2 名学生 · 账号：账号已存在。')
  expect(issueText({ path: 'deadlineLocal', message: '请选择以后的时间。' })).toBe('截止时间：请选择以后的时间。')
  // A term only the server knows is left out.
  expect(issueText({ path: 'baseRevision', message: '内容已更新。' })).toBe('内容已更新。')
})
