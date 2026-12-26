// Keeps the plugin's settings page and the settings file of the MCP server the same.
// The file is what the server reads; its rules are in graphpad-lab/prism_settings.py.
import { execFile } from 'node:child_process'
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, unwatchFile, watchFile, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { bridgeStatus } from './find-python.mjs'

export const ENTRY = 'graphpad-prism-skill' // the row id in cordis.patch.yml
export const FILE = process.env.GP_SETTINGS || join(process.env.APPDATA || homedir(), 'PrismMCP', 'settings.json')

const FORMATS = ['png', 'pdf', 'emf', 'eps', 'tif', 'jpg', 'bmp', 'wmf', 'prism']
const DEFAULTS = { formats: ['png', 'pdf'], png_dpi: 0, output_folder: '', open_when_done: 'nothing', programs: {}, report_language: 'en', prism_exe: '', keep_days: 0, keep_prism_open: 5, preview_in_chat: true }
const FOLDER = /^$|^[A-Za-z]:[\\/]|^\\\\[^\\/]+[\\/][^\\/]+/
const PROGRAM = /^([A-Za-z]:[\\/]|\\\\[^\\/]+[\\/]).*\.exe$/i

/** The live fields shown on the Plugins page. 0 and '' stand for "not set". */
export function schema(z) {
  return z.object({
    formats: z.array(z.union(FORMATS)).default(DEFAULTS.formats).volatile(),
    png_dpi: z.union([0, 100, 300, 600, 1200]).default(0).volatile(),
    output_folder: z.string().pattern(FOLDER).default('').volatile(),
    open_when_done: z.union(['nothing', 'project', 'pictures', 'folder']).default('nothing').volatile(),
    programs: z.dict(z.string().pattern(PROGRAM)).default({}).volatile(),
    report_language: z.union(['both', 'en', 'zh']).default(DEFAULTS.report_language).volatile(),
    prism_exe: z.string().pattern(FOLDER).default('').volatile(),
    keep_days: z.union([0, 7, 30, 90]).default(0).volatile(),
    keep_prism_open: z.union([0, 2, 5, 10]).default(5).volatile(),
    preview_in_chat: z.boolean().default(true).volatile(),
    // Found by this plugin on the computer, shown as choices; not a setting of the user.
    prism_found: z.array(z.object({ path: z.string(), version: z.string(), language: z.string() })).default([]).volatile(),
    // How the MCP server is started (launch.mjs): Python and the server file, or what is missing.
    bridge: z.object({ server: z.string(), python: z.string(), python_version: z.string(), problem: z.string(), message: z.string() })
      .default({ server: '', python: '', python_version: '', problem: '', message: '' }).volatile(),
  })
}

const text = (value) => JSON.stringify(value, (_, v) => v && typeof v === 'object' && !Array.isArray(v)
  ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : 1))) : v)

/** The values of the file, or undefined without a file. */
function read() {
  if (!existsSync(FILE)) return undefined
  const data = JSON.parse(readFileSync(FILE, 'utf8').replace(/^\uFEFF/, ''))
  return Object.fromEntries(Object.entries(DEFAULTS).map(([key, value]) => [key, data[key] ?? value]))
}

function write(values) {
  const data = Object.fromEntries(Object.entries(values).filter(([key, value]) => text(value) !== text(DEFAULTS[key])))
  mkdirSync(dirname(FILE), { recursive: true })
  writeFileSync(`${FILE}.dsh.tmp`, JSON.stringify(data, null, 1))
  renameSync(`${FILE}.dsh.tmp`, FILE)
}

/** The Prism programs in the usual places, the tested build and English first, as prism_settings.installed() sorts them. */
async function findPrism() {
  const found = []
  for (const base of [process.env.ProgramFiles || 'C:\\Program Files', process.env['ProgramFiles(x86)'] || 'C:\\Program Files (x86)']) {
    const root = join(base, 'GraphPad')
    let folders = []
    try { folders = readdirSync(root, { withFileTypes: true }).filter((d) => d.isDirectory()) } catch { continue }
    for (const folder of folders) {
      let files = []
      try { files = readdirSync(join(root, folder.name)) } catch { continue }
      for (const file of files) {
        if (/^prism.*\.exe$/i.test(file) && !/update/i.test(file)) found.push(join(root, folder.name, file))
      }
    }
  }
  const unique = [...new Map(found.map((p) => [p.toLowerCase(), p])).values()]
  const versions = await new Promise((done) => {
    if (!unique.length) return done([])
    const script = unique.map((p) => `(Get-Item -LiteralPath '${p.replace(/'/g, "''")}').VersionInfo.FileVersion`).join(';')
    execFile('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script], { windowsHide: true, timeout: 20000 },
      (error, stdout) => done(error ? [] : String(stdout).split(/\r?\n/).map((s) => s.trim())))
  })
  return unique.map((path, i) => {
    const name = path.toLowerCase()
    return { path, version: versions[i] || '', language: /_cn\.exe$/.test(name) ? 'zh' : /_en\.exe$/.test(name) ? 'en' : '' }
  }).sort((a, b) => (!a.version.startsWith('10.1.2')) - (!b.version.startsWith('10.1.2')) || (a.language !== 'en') - (b.language !== 'en') || (a.path < b.path ? -1 : 1))
}

export function sync(ctx, config) {
  if (!config?.formats?.get) return // a DSH without live settings: the file and the tool prism_settings still work
  const shown = () => Object.fromEntries(Object.keys(DEFAULTS).map((key) => [key, config[key].get()]))
  const attempt = (what, run) => Promise.resolve().then(run).catch((error) => ctx.logger?.warn?.('graphpad-prism settings, %s: %s', what, error?.message ?? error))

  // A plugin switched on in the page starts inside one of DSH's configuration transactions. Callbacks made here would
  // count as part of it for ever, and their changes would be refused ("cannot be nested"), so leave it first.
  const outside = (run) => {
    let transaction // not strict: DSH does not count its hot-reload service as started at this point
    try { transaction = ctx.get?.('hmr', false)?.executing } catch { /* not offered */ }
    return typeof transaction?.exit === 'function' ? transaction.exit(run) : run()
  }

  ctx.on('loader/volatile-update', () => attempt('saving', () => {
    let now
    try { now = read() } catch { /* unreadable: the page replaces it */ }
    if (text(now) !== text(shown())) write(shown())
    const folder = config.prism_exe.get()
    if (folder && !/\.exe$/i.test(folder)) outside(() => setTimeout(() => normalize?.(folder), 0))
  }))
  let normalize
  ctx.inject(['settings'], (child) => {
    const pull = () => attempt('reading', async () => {
      const now = read()
      if (now === undefined) return
      const old = shown()
      const ops = Object.keys(DEFAULTS).filter((key) => text(now[key]) !== text(old[key])).map((key) => ({ op: 'set', path: [key], value: now[key] }))
      if (ops.length) await child.settings.mutate(ENTRY, ops)
    })
    const look = () => attempt('looking for Prism', async () => {
      const found = await findPrism()
      if (text(found) !== text(config.prism_found.get())) await child.settings.mutate(ENTRY, [{ op: 'set', path: ['prism_found'], value: found }])
      const bridge = bridgeStatus()
      if (text(bridge) !== text(config.bridge?.get?.())) await child.settings.mutate(ENTRY, [{ op: 'set', path: ['bridge'], value: bridge }])
    })
    // The page picks folders: store the Prism program in it, the English one first. A folder without one stays, and the page says so.
    normalize = (folder) => attempt('choosing Prism', async () => {
      let files = []
      try { files = readdirSync(folder) } catch { return }
      const exe = files.filter((f) => /^prism.*\.exe$/i.test(f) && !/update/i.test(f)).sort((a, b) => (!/_en\.exe$/i.test(a)) - (!/_en\.exe$/i.test(b)) || (a < b ? -1 : 1))[0]
      if (exe && config.prism_exe.get() === folder) await child.settings.mutate(ENTRY, [{ op: 'set', path: ['prism_exe'], value: join(folder, exe) }])
    })
    child.effect(() => outside(() => {
      const timer = setTimeout(() => { pull().then(look) }, 1000) // once this row is active
      watchFile(FILE, { interval: 2000 }, pull)
      return () => { clearTimeout(timer); unwatchFile(FILE, pull) }
    }))
  })
}
