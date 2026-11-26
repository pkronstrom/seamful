export type Progress =
  | { kind: 'loading' }
  | { kind: 'no-cli' }
  | { kind: 'no-project' }
  | { kind: 'error'; message: string }
  | {
      kind: 'ok'
      project: string
      recipes: number
      modules: number
      outside: number
      functions: number
      unwritten: number
      drift: string[]
      failing: string[]
      next: string
      tier: string
    }

declare module 'claude-code' {
  interface PluginState {
    'seamful-pane': { progress: Shaped<Progress> }
  }
}
