// Verify the project-local engine snapshot.
import { fileURLToPath } from 'node:url'
import { pathToFileURL } from 'node:url'
import assert from 'node:assert/strict'
const path = fileURLToPath(new URL('../vendor/physicsos/packages/engine-lever/src/statics.ts',import.meta.url))
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
const lock = JSON.parse(readFileSync(new URL('./sources.json', import.meta.url), 'utf8'))
assert.equal(createHash('sha256').update(readFileSync(path)).digest('hex'),
  lock['packages/engine-lever/src/statics.ts'], 'Review the changed engine before running')
const { staticLeverState } = await import(pathToFileURL(path).href)
for (const [armLength, expected] of [[0.4, 0], [0.3, 1], [0.5, -1]]) {
  const model = {gravity: 10, left: {mass: 2, armLength: 0.2}, right: {mass: 1, armLength}}
  const { moments } = staticLeverState(model)
  assert.equal(moments.balanced, expected === 0)
  assert.equal(moments.netMoment, expected)
  console.log({armLength, netMoment: moments.netMoment, balanced: moments.balanced})
}

