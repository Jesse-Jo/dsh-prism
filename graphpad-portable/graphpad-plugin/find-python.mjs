/** Finds the bridge server beside this plugin and a Python 3.10+ to run it. Used by launch.mjs and the settings page. */
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = dirname(realpathSync(fileURLToPath(import.meta.url)))
const CACHE = join(process.env.APPDATA || HERE, 'PrismMCP', 'python.json')
const CHECK = 'import sys; print(sys.version_info >= (3, 10)); print(sys.executable); print(sys.version.split()[0])'

/** graphpad-lab\graphpad_mcp.py of the same download, or GP_SERVER. */
export function findServer() {
  const server = process.env.GP_SERVER || join(HERE, '..', 'graphpad-lab', 'graphpad_mcp.py')
  if (!existsSync(server)) {
    const error = new Error(`The bridge server is missing: ${server}. Install the plugin from the downloaded PrismMCP folder (graphpad-portable\\graphpad-plugin), not on its own. / 找不到服务器 ${server}：请从下载的完整 PrismMCP 文件夹里安装插件（graphpad-portable\\graphpad-plugin），不要单独复制插件文件夹。`)
    error.code = 'no-server'
    throw error
  }
  return server
}

/** Runs one candidate; returns {exe, version} when it is Python 3.10 or newer. */
function probe(command, args = []) {
  try {
    const out = execFileSync(command, [...args, '-c', CHECK], { encoding: 'utf8', timeout: 15000, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'] })
    const [ok, exe, version] = out.trim().split(/\r?\n/)
    if (ok === 'True' && exe && existsSync(exe)) return { exe, version }
    if (exe) return { exe, version, old: true }
  } catch { /* not there, or not Python */ }
  return undefined
}

function candidates() {
  const env = process.env
  const list = []
  const add = (path) => { if (path && existsSync(path) && !/\\WindowsApps\\/i.test(path)) list.push(path) }
  const inside = (root, pattern) => {
    try { for (const name of readdirSync(root).filter((n) => pattern.test(n)).sort().reverse()) add(join(root, name, 'python.exe')) } catch { /* no such folder */ }
  }
  for (const folder of (env.PATH || '').split(';')) if (folder) add(join(folder, 'python.exe'))
  inside(join(env.LOCALAPPDATA || '', 'Programs', 'Python'), /^Python3\d+$/i)
  inside(env.ProgramFiles || 'C:\\Program Files', /^Python3\d+$/i)
  inside('C:\\', /^Python3\d+$/i)
  for (const root of [env.USERPROFILE, env.LOCALAPPDATA, env.ProgramData || 'C:\\ProgramData', 'C:\\']) {
    for (const name of ['anaconda3', 'miniconda3', 'Anaconda3', 'Miniconda3', 'miniforge3']) if (root) add(join(root, name, 'python.exe'))
  }
  return [...new Set(list.map((p) => p.toLowerCase()))].map((low) => list.find((p) => p.toLowerCase() === low))
}

/**
 * GP_PYTHON, then the last Python that worked, then the py launcher, PATH and the usual install folders.
 * @param {{fresh?: boolean}} options - fresh: ignore the remembered one.
 * @returns {{exe: string, version: string}}
 */
export function findPython({ fresh = false } = {}) {
  if (process.env.GP_PYTHON) {
    const found = probe(process.env.GP_PYTHON)
    if (found && !found.old) return found
    const error = new Error(`GP_PYTHON does not name Python 3.10 or newer: ${process.env.GP_PYTHON} / GP_PYTHON 指向的不是 Python 3.10 或更新版本`)
    error.code = 'bad-python'
    throw error
  }
  if (!fresh) {
    try {
      const cached = JSON.parse(readFileSync(CACHE, 'utf8'))
      if (cached.exe && existsSync(cached.exe)) return cached
    } catch { /* none yet */ }
  }
  let old
  const tries = [() => probe('py', ['-3']), ...candidates().map((exe) => () => probe(exe))]
  for (const attempt of tries) {
    const found = attempt()
    if (found && !found.old) {
      try { mkdirSync(dirname(CACHE), { recursive: true }); writeFileSync(CACHE, JSON.stringify(found)) } catch { /* only a shortcut */ }
      return found
    }
    old ??= found
  }
  const error = old
    ? new Error(`Python ${old.version} is too old (${old.exe}); install Python 3.10 or newer from python.org and restart DSH. / Python ${old.version} 版本太旧，请从 python.org 安装 3.10 或更新版本，然后重启 DSH。`)
    : new Error('Python 3.10 or newer was not found. Install it from python.org (tick "Add python.exe to PATH") and restart DSH. / 没有找到 Python 3.10 或更新版本：请从 python.org 安装（勾选 "Add python.exe to PATH"），然后重启 DSH。')
  error.code = old ? 'old-python' : 'no-python'
  throw error
}

/** Everything the settings page shows about the connection; never throws. */
export function bridgeStatus({ fresh = false } = {}) {
  const status = { server: '', python: '', python_version: '', problem: '', message: '' }
  try { status.server = findServer() } catch (error) { return { ...status, problem: error.code, message: error.message } }
  try {
    const found = findPython({ fresh })
    status.python = found.exe
    status.python_version = found.version
  } catch (error) { return { ...status, problem: error.code, message: error.message } }
  return status
}
