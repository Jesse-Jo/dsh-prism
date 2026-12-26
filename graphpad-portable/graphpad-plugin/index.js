import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { schema, sync } from './settings-sync.js'

const SKILL_URL = new URL('./assets/SKILL.md', import.meta.url)
const SKILL_BODY = readFileSync(SKILL_URL, 'utf8')
const ASSET_DIR = fileURLToPath(new URL('./assets/', import.meta.url))
const SKILL_PATH = fileURLToPath(SKILL_URL)

export const name = 'graphpad-prism-skill'
export const inject = ['skills']

// DSH supplies schemastery. Without it (other versions) only the settings page is missing.
const z = await import('@deepseek-ai/schemastery').then((m) => m.default, () => undefined)
let live
try { live = z && schema(z) } catch { /* a version without live fields */ }
export const Config = live

export function apply(ctx, config) {
  const register = () => ctx.skills.register({
    name: 'graphpad-prism',
    description:
      'Create native GraphPad Prism figures, graphs of any Prism graph type, analyses and editable .pzfx projects on this machine by driving the installed Prism silently through the local graphpad MCP server. Use when the user asks for GraphPad/Prism graphs, publication figures, statistics in Prism, an editable .pzfx, or help with the local PrismMCP bridge.',
    source: 'custom',
    provider: 'graphpad-prism',
    invocation: { modelInvocable: true, userInvocable: true },
    resourceBase: { kind: 'directory', path: ASSET_DIR },
    path: SKILL_PATH,
    content: SKILL_BODY,
  })
  if (typeof ctx.effect === 'function') {
    ctx.effect(register)
  } else {
    register()
  }
  sync(ctx, config)
}
