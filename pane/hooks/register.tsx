import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Progress } from '../types'

const PANE = 'seamful'
const TITLE = 'Seamful'
// The finding codes that mean the code no longer matches the agreed shape: the same set
// seamful's own next step reads (DRIFT in src/seamful/check.py).
const DRIFT = new Set([
  'bones-changed',
  'shape-changed',
  'undeclared-module',
  'module-missing',
  'import-not-allowed',
])
// Change the tag when Progress changes shape: a reload then drops the old value.
const progress = atom({ plugin: 'seamful-pane', key: 'progress' } as const, { kind: 'loading' }, {
  shape: 'progress-3',
})

type MapData = {
  project?: string
  recipes?: string[]
  // of `seamful map --json`: `functions` counts a part's functions and methods,
  // `unwritten` those that are still stubs
  modules: {
    name: string
    declared: boolean
    functions: number
    unwritten: number
  }[]
  outside?: unknown[]
  findings: { code: string; severity: string }[]
  next: { step: string; tier: string }
}

function summarise(data: MapData): Progress {
  const fails = data.findings.filter(f => f.severity === 'fail').map(f => f.code)
  const unique = (codes: string[]) => [...new Set(codes)].sort()

  return {
    kind: 'ok',
    // an older seamful prints neither field
    project: data.project ?? 'this project',
    recipes: (data.recipes ?? []).length,
    modules: data.modules.filter(m => m.name !== '(root)' && m.declared).length,
    outside: (data.outside ?? []).length,
    functions: data.modules.reduce((sum, m) => sum + m.functions, 0),
    unwritten: data.modules.reduce((sum, m) => sum + m.unwritten, 0),
    drift: unique(fails.filter(code => DRIFT.has(code))),
    failing: unique(fails.filter(code => !DRIFT.has(code))),
    next: data.next.step,
    tier: data.next.tier,
  }
}

async function refresh($: EngineInterface): Promise<Progress> {
  let next: Progress
  try {
    const ran = await $.process.run(['seamful', 'map', '--json'], { timeoutMs: 20000 })
    if (ran.exitCode === 0) {
      next = summarise(JSON.parse(ran.stdout) as MapData)
    } else if (ran.stderr.includes('not a seamful project')) {
      next = { kind: 'no-project' }
    } else {
      next = { kind: 'error', message: ran.stderr.trim().split('\n')[0] ?? 'seamful map failed' }
    }
  } catch {
    // the command could not start: seamful is not installed
    next = { kind: 'no-cli' }
  }
  await update($, progress, () => next)

  return next
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await $.command.register({
      name: 'seamful-pane',
      description: 'Show where this seamful project is in a pane',
    })
    const now = await refresh($)
    // Open unasked only in a seamful project; elsewhere the command opens it.
    if (now.kind === 'ok') void $.ui.open({ id: PANE, title: TITLE })

    return started
  })

  on('command.run', { command: 'seamful-pane' }, async $ => {
    await refresh($)
    await $.ui.open({ id: PANE, title: TITLE })

    return { text: 'Seamful pane opened.' }
  })

  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    const touchesFiles = e.tool === 'Edit' || e.tool === 'Write' || e.tool === 'NotebookEdit'
    const runsSeamful = e.tool === 'Bash' && /\b(seamful|git)\b/.test(e.command)
    if (touchesFiles || runsSeamful) await refresh($)

    return ran
  }).catch(($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    await refresh($)

    return done
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    const now = await read($, progress)

    if (now.kind === 'loading') return <Text dimColor>Reading the project…</Text>
    if (now.kind === 'no-cli')
      return <Text dimColor>The seamful command is not installed. Run /seamful to set it up.</Text>
    if (now.kind === 'no-project')
      return <Text dimColor>Not a seamful project. Run /seamful to start one here.</Text>
    if (now.kind === 'error')
      return (
        <Box flexDirection="column">
          <Text color="red">seamful map failed</Text>
          <Text dimColor>{now.message}</Text>
        </Box>
      )

    const hasRecipes = now.recipes > 0
    const hasShape = now.modules > 0
    const hasDrift = now.drift.length > 0
    const isAgreed = hasShape && !hasDrift
    const written = now.functions - now.unwritten
    const isBuilt = isAgreed && now.unwritten === 0 && now.failing.length === 0
    const mark = (isDone: boolean, isCurrent: boolean) => (isDone ? '✓' : isCurrent ? '▶' : '·')

    return (
      <Box flexDirection="column">
        <Text weight="bold">{now.project}</Text>
        <Text> </Text>
        <Text dimColor={hasRecipes}>
          {mark(hasRecipes, !hasRecipes)} Recipes{hasRecipes ? `  ${now.recipes} added` : ''}
        </Text>
        <Text dimColor={isAgreed}>
          {mark(isAgreed, hasRecipes && !isAgreed)} Shape
          {hasShape ? `  ${now.modules} parts, ${now.outside} outside` : ''}
        </Text>
        <Text dimColor={isBuilt}>
          {mark(isBuilt, isAgreed && !isBuilt)} Build
          {isAgreed ? `  ${written} of ${now.functions} functions written` : ''}
        </Text>
        <Text>{mark(false, isBuilt)} Finish</Text>
        <Text> </Text>
        {hasDrift && <Text color="yellow">Shape differs from what was agreed:</Text>}
        {now.drift.map(code => (
          <Text color="yellow">  {code}</Text>
        ))}
        {now.failing.length > 0 && <Text color="red">Failing: {now.failing.join(', ')}</Text>}
        {(hasDrift || now.failing.length > 0) && <Text> </Text>}
        <Text weight="bold">Next ({now.tier})</Text>
        <Text>{now.next}</Text>
      </Box>
    )
  })
}
