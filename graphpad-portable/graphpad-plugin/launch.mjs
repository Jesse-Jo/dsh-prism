/**
 * Starts the bridge server for DSH: cordis.patch.yml runs this file with DSH's own Node, so no paths have to be written
 * into the plugin. stdin and stdout are handed to Python unchanged; this file writes to stderr only.
 */
import { spawn } from 'node:child_process'
import { dirname } from 'node:path'
import { findPython, findServer } from './find-python.mjs'

function start(fresh) {
  const server = findServer()
  const python = findPython({ fresh })
  const root = dirname(dirname(server))
  const env = { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1', GP_WORKSPACE: process.env.GP_WORKSPACE || root }
  delete env.ELECTRON_RUN_AS_NODE
  const child = spawn(python.exe, [server], { cwd: root, env, stdio: 'inherit', windowsHide: true })
  child.on('error', (error) => {
    if (!fresh) return start(true) // the remembered Python is gone or broken: look again
    process.stderr.write(`graphpad: cannot start ${python.exe}: ${error.message}\n`)
    process.exit(1)
  })
  child.on('exit', (code, signal) => process.exit(code ?? (signal ? 1 : 0)))
  for (const name of ['SIGINT', 'SIGTERM', 'SIGBREAK', 'SIGHUP']) process.on(name, () => { child.kill(); process.exit(0) })
}

try {
  start(false)
} catch (error) {
  process.stderr.write(`graphpad: ${error.message}\n`)
  process.exit(1)
}
