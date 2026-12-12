import { expect, test } from '@playwright/test'
import { createHash } from 'node:crypto'
import { readFileSync, readdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

test('shipped Python modules only contain the reviewed bounded memories', () => {
  const dist = fileURLToPath(new URL('../dist/', import.meta.url))
  const paths = readdirSync(dist, { recursive: true, encoding: 'utf8' }).filter(name => name.endsWith('.wasm'))
  const seen = new Set<string>()
  for (const name of paths) {
    const data = readFileSync(dist + name)
    expect(WebAssembly.validate(data)).toBe(true)
    const digest = createHash('sha256').update(data).digest('hex')
    if (name.includes('micropython')) {
      expect(digest).toBe('76f70df5831b3c797a529873b1cf2797227a501c2d64a4b9fee1df14b05e329c')
      seen.add('micro')
    } else {
      expect(name).toBe('pyodide/v1/pyodide.asm.wasm')
      expect(digest).toBe('8c0e2ee449a1012ae85763b9370525481db62abb89e32c838b3f113018bd6d53')
      seen.add('pyodide')
    }
  }
  expect(seen.size).toBe(2)
})
