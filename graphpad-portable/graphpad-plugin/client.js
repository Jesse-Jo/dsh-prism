/** The settings form on DSH's Plugins page. Plain script: no build step. */
// In a function: DSH runs this script again when the plugin is switched on again, and top-level names would clash.
;(() => {
const CSS = `
.gp-form { display: grid; gap: 16px; }
.gp-card { border: 0.5px solid var(--dsw-alias-border-l2); border-radius: 12px; background: var(--dsw-alias-bg-layer-1); padding: 4px 16px 12px; }
.gp-card-title { margin: 0; padding: 12px 0 4px; font-size: 14px; font-weight: 600; color: var(--dsw-alias-label-primary); }
.gp-lead { margin: 0 0 10px; }
.gp-row { display: flex; align-items: center; justify-content: space-between; gap: 24px; padding: 12px 0; border-top: 0.5px solid var(--dsw-alias-border-l2); }
.gp-card-title + .gp-row { border-top: 0; }
.gp-row-wide { flex-direction: column; align-items: stretch; gap: 10px; }
.gp-row-text { min-width: 0; flex: 1; }
.gp-row-title { font-size: 13px; color: var(--dsw-alias-label-primary); }
.gp-row-control { flex: none; display: grid; gap: 8px; }
.gp-hint { margin: 0; font-size: 12px; line-height: 1.5; color: var(--dsw-alias-label-tertiary); }
.gp-warn, .gp-notice { margin: 8px 0 0; font-size: 12px; color: var(--dsw-alias-label-error); }
.gp-options { display: grid; gap: 6px; }
.gp-option { all: unset; box-sizing: border-box; display: flex; gap: 10px; align-items: flex-start; padding: 10px 12px; border-radius: 10px; cursor: pointer;
  border: 0.5px solid var(--dsw-alias-border-l2); background: var(--dsw-alias-bg-layer-1); }
.gp-option:hover:not(:disabled) { border-color: var(--dsw-alias-border-l4); }
.gp-option:focus-visible { outline: 2px solid var(--dsw-alias-state-business-primary); outline-offset: 1px; }
.gp-option:disabled { cursor: default; opacity: 0.6; }
.gp-option-on { border-color: var(--dsw-alias-state-business-primary); }
.gp-radio { flex: none; width: 14px; height: 14px; margin-top: 2px; border-radius: 50%; border: 1px solid var(--dsw-alias-border-l4); box-sizing: border-box; }
.gp-option-on .gp-radio { border: 4px solid var(--dsw-alias-state-business-primary); }
.gp-option-text { display: grid; gap: 2px; min-width: 0; }
.gp-option-title { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 13px; color: var(--dsw-alias-label-primary); }
.gp-option-sub { font-size: 12px; color: var(--dsw-alias-label-tertiary); overflow-wrap: anywhere; }
.gp-actions { display: flex; align-items: center; gap: 10px; margin-top: 10px; flex-wrap: wrap; }
.gp-actions + .gp-row, .gp-manual + .gp-row { margin-top: 14px; }
.gp-groups { display: grid; gap: 8px; }
.gp-group { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.gp-group-name { width: 56px; font-size: 12px; color: var(--dsw-alias-label-secondary); }
.gp-pill { border: 0.5px solid var(--dsw-alias-border-l4); min-width: 44px; justify-content: center; }
.gp-pill[aria-pressed='true'], .gp-fixed { border-color: var(--dsw-alias-state-business-primary); color: var(--dsw-alias-state-business-primary); font-weight: 600; }
.gp-fixed { cursor: default; opacity: 0.75; }
.gp-status { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 10px 14px; border: 0.5px solid var(--dsw-alias-border-l2); border-radius: var(--dsw-radius-md); background: var(--dsw-alias-bg-layer-1); }
.gp-status-bad { border-color: var(--dsw-alias-label-error); color: var(--dsw-alias-label-error); }
.gp-dot { width: 8px; height: 8px; border-radius: 50%; background: #2fa84f; }
.gp-path { display: flex; align-items: center; gap: 8px; }
.gp-path-text { flex: 1; min-width: 0; padding: 6px 10px; border-radius: 8px; background: var(--dsw-alias-bg-layer-3); font-size: 13px;
  color: var(--dsw-alias-label-primary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gp-dim { color: var(--dsw-alias-label-tertiary); }
.gp-manual { display: grid; gap: 6px; margin-top: 8px; }
.gp-input { font: inherit; font-size: 13px; padding: 6px 10px; border-radius: 8px; border: 0.5px solid var(--dsw-alias-border-l4); background: var(--dsw-alias-bg-layer-1); color: var(--dsw-alias-label-primary); }
`

window.__ModuleLoader__.load({
  id: '@local/graphpad-prism',
  meta() {
    return { stylesheets: { 'style.css': { text: () => CSS } } }
  },
  factory(require) {
    const React = require('react')
    const { Button, Pill, SegmentedControl, SettingsForm, Tag } = require('@deepseek-ai/dsh-client-ui-primitives')
    const h = React.createElement
    const NAME = '@local/graphpad-prism'
    const ENTRY = 'graphpad-prism-skill'
    const TESTED = '10.1.2'
    const GROUPS = [['project', ['prism']], ['picture', ['png', 'tif', 'jpg', 'bmp']], ['vector', ['pdf', 'eps', 'emf', 'wmf']]]

    const zh = {
      scope: '这些是默认值。对某一张图的单独要求优先。',
      prism: 'GraphPad Prism', prismHint: '用哪一个已安装的 Prism 作图和打开工程。',
      auto: '自动', autoNow: '当前会用：{0}', autoNone: '没有找到已安装的 Prism，请选择它的安装文件夹。',
      en: '英文版', zh: '中文版', tested: '已测试', untested: '未在此版本上测试', cnNote: '暂不支持', cnWhy: '工具按英文界面识别 Prism 的对话框，中文版无法使用。请选同一文件夹里的英文版，工程文件完全相同。',
      other: '其他位置…', otherHint: '选择 Prism 的安装文件夹，例如 C:\\Program Files\\GraphPad\\Prism10。',
      noExe: '这个文件夹里没有找到 Prism 程序，请重新选择。', custom: '自选位置',
      exports: '导出', formats: '文件格式', formatsHint: '可编辑的 .pzfx 工程总会保存。.prism 只有 Prism 10 及以上能打开。',
      project: '工程', picture: '图片', vector: '矢量图', always: '总会保存',
      dpi: '分辨率', dpiHint: '用于 PNG、TIF、JPG、BMP。自动：新建图 600 dpi，其余 300 dpi。', dpiAuto: '自动',
      folder: '保存位置', folderDefault: '默认：程序目录下的 renders 文件夹', folderHint: '每次操作会在这里新建一个子文件夹。',
      keep: '自动清理', keepHint: '把工具自己建的、多少天没改过的子文件夹移到回收站，可以还原。每天最多一次。', keepOff: '不清理', days: '{0} 天',
      warm: '保持 Prism 打开', warmHint: '两次调用之间不关闭隐藏的 Prism，每次快约 3 秒。屏幕上看不到它，也不影响你自己打开 Prism。', warmOff: '每次关闭', minutes: '{0} 分钟',
      preview: '对话里显示预览图', previewHint: '每张做好的图直接显示在 Agent 的回答里。', on: '显示', off: '不显示',
      browse: '浏览…', reset: '恢复默认',
      after: '回答与完成后', open: '完成后自动打开', openHint: 'Prism 在屏幕上打开期间，Agent 不能继续改图，看完请关闭。',
      nothing: '不打开', projectFile: 'Prism 工程', pictures: '图片', outFolder: '文件夹',
      language: '统计说明的语言', languageHint: '分析后 Agent 写的方法、结果和图注。', both: '中英文', english: '英文', chinese: '中文',
      noPicker: '这个 DSH 不能打开文件夹选择窗口，请在下面粘贴完整路径。', paste: '粘贴完整路径后按回车', pickFailed: '没能打开文件夹选择窗口：{0}',
      badPath: '请填完整路径，例如 D:\\figures。',
      save: '保存', saving: '保存中…', saveFailed: '设置没有被接受，请检查后再保存。',
      readOnly: '此处的设置为只读。', unavailable: '暂时无法读取设置。',
      lang: 'zh', ready: '已就绪', readyText: 'Python {0}', notReady: '还不能使用',
    }
    const en = {
      scope: 'These are defaults. What you ask for one figure comes first.',
      prism: 'GraphPad Prism', prismHint: 'Which installed Prism draws the graphs and opens projects.',
      auto: 'Automatic', autoNow: 'Uses now: {0}', autoNone: 'No installed Prism was found. Choose its folder.',
      en: 'English', zh: 'Chinese', tested: 'Tested', untested: 'Not tested with this version', cnNote: 'Not supported', cnWhy: 'The tools find Prism\'s dialogs by their English titles, so the Chinese program cannot be used. Choose the English program of the same installation; the projects are the same.',
      other: 'Other location…', otherHint: 'Choose the folder Prism is installed in, such as C:\\Program Files\\GraphPad\\Prism10.',
      noExe: 'No Prism program was found in this folder. Choose another one.', custom: 'Chosen location',
      exports: 'Export', formats: 'File formats', formatsHint: 'The editable .pzfx project is always saved. Only Prism 10 and later open .prism.',
      project: 'Project', picture: 'Pictures', vector: 'Vector', always: 'always saved',
      dpi: 'Resolution', dpiHint: 'For PNG, TIF, JPG and BMP. Automatic: 600 dpi for new graphs, otherwise 300 dpi.', dpiAuto: 'Auto',
      folder: 'Save to', folderDefault: 'Default: the folder renders in the program folder', folderHint: 'Every call makes a new folder in it.',
      keep: 'Clean up', keepHint: 'Move the folders the tools made to the Recycle Bin when untouched for this long; they can be restored. At most once a day.', keepOff: 'Never', days: '{0} days',
      warm: 'Keep Prism open', warmHint: 'The hidden Prism stays open between calls, so each call is about 3 s faster. It never shows on screen and does not affect a Prism you open yourself.', warmOff: 'Close each time', minutes: '{0} min',
      preview: 'Preview in the chat', previewHint: 'Show each finished picture in the reply.', on: 'Show', off: 'Hide',
      browse: 'Browse…', reset: 'Reset',
      after: 'Replies and results', open: 'Open when finished', openHint: 'While Prism is open on your screen, the agent cannot edit graphs. Close it when done.',
      nothing: 'Nothing', projectFile: 'Prism project', pictures: 'Pictures', outFolder: 'Folder',
      language: 'Language of analysis reports', languageHint: 'Methods, results and legend written after an analysis.', both: 'Both', english: 'English', chinese: 'Chinese',
      noPicker: 'This DSH cannot open a folder chooser. Paste the full path below.', paste: 'Paste the full path, then press Enter', pickFailed: 'The folder chooser did not open: {0}',
      badPath: 'Enter a full path, such as D:\\figures.',
      save: 'Save', saving: 'Saving…', saveFailed: 'The settings were not accepted. Check them and save again.',
      readOnly: 'Settings are read-only here.', unavailable: 'The settings are not available at the moment.',
      lang: 'en', ready: 'Ready', readyText: 'Python {0}', notReady: 'Not ready yet',
    }
    const FULL = /^([A-Za-z]:[\\/]|\\\\[^\\/]+[\\/][^\\/]+)/
    const fill = (text, value) => text.replace('{0}', value)
    const short = (v) => (v || '').split('.').slice(0, 3).join('.')
    const label = (t, p) => `Prism ${short(p.version) || '?'}${p.language ? ` · ${t(p.language)}` : ''}`

    /** Opens DSH's own folder chooser: the Windows dialog on this computer, an in-page browser for a remote page. */
    function Picker({ open, renderFactorySlot, onPicked, onCancel, onError, onMissing }) {
      if (!open) return null
      if (typeof renderFactorySlot !== 'function') return h(Missing, { onMissing })
      return renderFactorySlot('directory.browser', { open, busy: false, onPicked, onCancel, onError }, { fallback: h(Missing, { onMissing }) })
    }
    function Missing({ onMissing }) {
      React.useEffect(() => { onMissing() }, [onMissing])
      return null
    }

    function Section({ title, children }) {
      return h('section', { className: 'gp-card' }, h('h3', { className: 'gp-card-title' }, title), children)
    }
    function Row({ title, hint, children, wide }) {
      return h('div', { className: wide ? 'gp-row gp-row-wide' : 'gp-row' },
        h('div', { className: 'gp-row-text' }, h('div', { className: 'gp-row-title' }, title), hint ? h('div', { className: 'gp-hint' }, hint) : null),
        h('div', { className: 'gp-row-control' }, children))
    }

    function Form({ t, form, renderFactorySlot }) {
      const state = React.useSyncExternalStore(form.subscribe, form.getSnapshot)
      const [edits, setEdits] = React.useState({})
      const [phase, setPhase] = React.useState('')
      const [picking, setPicking] = React.useState(null)
      const [manual, setManual] = React.useState(null)
      const [notice, setNotice] = React.useState('')
      const value = { ...(state.value ?? {}), ...edits }
      const found = state.value?.prism_found ?? []
      const bridge = state.value?.bridge ?? {}
      const formats = value.formats ?? []
      const disabled = !state.writable || phase === 'saving'
      const edit = (key, next) => { setPhase(''); setEdits((old) => ({ ...old, [key]: next })) }
      const picked = (path) => { if (picking) edit(picking, path); setPicking(null); setManual(null); setNotice('') }
      const browse = (key) => { setNotice(''); setPicking(key) }
      const save = async () => {
        setPhase('saving')
        const ops = Object.entries(edits).map(([key, next]) => ({ op: 'set', path: [key], value: typeof next === 'string' ? next.trim() : next }))
        const ok = await form.mutate(ops).catch(() => false)
        if (ok) setEdits({})
        setPhase(ok ? '' : 'failed')
      }
      const segmented = (id, key, options, aria) => h(SegmentedControl, {
        id: `gp-${id}`, label: aria, disabled, value: String(value[key]),
        options: options.map(([v, text]) => ({ value: String(v), label: text })),
        onChange: (next) => edit(key, options.find(([v]) => String(v) === next)[0]),
      })
      const manualBox = (key) => manual === key ? h('div', { className: 'gp-manual' },
        h('p', { className: 'gp-hint' }, t('noPicker')),
        h('input', {
          className: 'gp-input', autoFocus: true, placeholder: t('paste'),
          onKeyDown: (e) => { if (e.key === 'Enter') { const v = e.currentTarget.value.trim(); if (FULL.test(v)) { edit(key, v); setManual(null) } else setNotice(t('badPath')) } },
        })) : null

      const prismExe = value.prism_exe ?? ''
      const choice = prismExe === '' ? 'auto' : found.some((p) => p.path.toLowerCase() === prismExe.toLowerCase()) ? prismExe.toLowerCase() : 'custom'
      const english = found.filter((p) => p.language !== 'zh')
      const prismOption = (key, title, sub, tags, onPick, off) => h('button', {
        key, type: 'button', disabled: disabled || off, role: 'radio', 'aria-checked': choice === key,
        className: choice === key ? 'gp-option gp-option-on' : 'gp-option', onClick: onPick,
      },
      h('span', { className: 'gp-radio', 'aria-hidden': true }),
      h('span', { className: 'gp-option-text' }, h('span', { className: 'gp-option-title' }, title, ...tags), sub ? h('span', { className: 'gp-option-sub' }, sub) : null))
      const tagsFor = (p) => p.language === 'zh' ? [h(Tag, { key: 'l', tone: 'outline' }, t('cnNote'))]
        : [short(p.version).startsWith(TESTED) ? h(Tag, { key: 'v', tone: 'neutral' }, t('tested')) : h(Tag, { key: 'v', tone: 'outline' }, t('untested'))]
      const isChinese = /_cn\.exe$/i.test(prismExe)

      return h(SettingsForm, {
        labels: { unavailable: t('unavailable'), readOnly: t('readOnly'), saveFailed: t('saveFailed'), save: t('save'), saving: t('saving') },
        state: { available: state.status === 'ready', writable: state.writable, dirty: Object.keys(edits).length > 0, invalid: false, saving: phase === 'saving', failed: phase === 'failed' },
        onSave: save,
        onDiscard: () => {},
      },
      h('div', { className: 'gp-form' },
        bridge.problem
          ? h('div', { className: 'gp-status gp-status-bad', role: 'alert' }, h('strong', null, t('notReady')), h('span', null, bridge.message.split(' / ')[t('lang') === 'zh' ? 1 : 0] ?? bridge.message))
          : bridge.python ? h('div', { className: 'gp-status', title: `${bridge.python}\n${bridge.server}` }, h('span', { className: 'gp-dot', 'aria-hidden': true }), h('strong', null, t('ready')), h('span', { className: 'gp-hint' }, fill(t('readyText'), `${bridge.python_version} · ${bridge.python}`))) : null,
        h('p', { className: 'gp-hint' }, t('scope')),
        notice ? h('p', { className: 'gp-notice', role: 'status' }, notice) : null,

        h(Section, { title: t('prism') },
          h('p', { className: 'gp-hint gp-lead' }, t('prismHint')),
          h('div', { className: 'gp-options', role: 'radiogroup', 'aria-label': t('prism') },
            prismOption('auto', t('auto'), english[0] ? fill(t('autoNow'), `${label(t, english[0])} — ${english[0].path}`) : t('autoNone'), [], () => edit('prism_exe', '')),
            ...found.map((p) => prismOption(p.path.toLowerCase(), label(t, p), p.language === 'zh' ? t('cnWhy') : p.path, tagsFor(p), () => edit('prism_exe', p.path), p.language === 'zh')),
            choice === 'custom' ? prismOption('custom', t('custom'), prismExe, [], () => {}) : null),
          choice === 'custom' && !/\.exe$/i.test(prismExe) && !('prism_exe' in edits) ? h('p', { className: 'gp-warn', role: 'alert' }, t('noExe')) : null,
          isChinese ? h('p', { className: 'gp-warn', role: 'alert' }, t('cnWhy')) : null,
          h('div', { className: 'gp-actions' },
            h(Button, { variant: 'outline', size: 'sm', disabled, onClick: () => browse('prism_exe') }, t('other')),
            h('span', { className: 'gp-hint' }, t('otherHint'))),
          manualBox('prism_exe'),
          h(Row, { title: t('warm'), hint: t('warmHint') }, segmented('warm', 'keep_prism_open', [[0, t('warmOff')], [2, fill(t('minutes'), 2)], [5, fill(t('minutes'), 5)], [10, fill(t('minutes'), 10)]], t('warm')))),

        h(Section, { title: t('exports') },
          h(Row, { title: t('formats'), hint: t('formatsHint'), wide: true },
            h('div', { className: 'gp-groups' },
              h('div', { className: 'gp-group' }, h('span', { className: 'gp-group-name' }, t('project')),
                h(Pill, { active: true, title: t('always'), 'aria-pressed': true, 'aria-disabled': true, className: 'gp-pill gp-fixed' }, '.pzfx'),
                h(Pill, { className: 'gp-pill', active: formats.includes('prism'), disabled, 'aria-pressed': formats.includes('prism'), onClick: () => edit('formats', formats.includes('prism') ? formats.filter((x) => x !== 'prism') : [...formats, 'prism']) }, '.prism')),
              ...GROUPS.slice(1).map(([group, list]) => h('div', { key: group, className: 'gp-group' }, h('span', { className: 'gp-group-name' }, t(group)),
                ...list.map((f) => h(Pill, { className: 'gp-pill',
                  key: f, active: formats.includes(f), disabled, 'aria-pressed': formats.includes(f),
                  onClick: () => edit('formats', formats.includes(f) ? formats.filter((x) => x !== f) : [...formats, f]),
                }, `.${f}`)))))),
          h(Row, { title: t('dpi'), hint: t('dpiHint') }, segmented('dpi', 'png_dpi', [[0, t('dpiAuto')], [100, '100'], [300, '300'], [600, '600'], [1200, '1200']], t('dpi'))),
          h(Row, { title: t('folder'), hint: t('folderHint'), wide: true },
            h('div', { className: 'gp-path' },
              h('span', { className: value.output_folder ? 'gp-path-text' : 'gp-path-text gp-dim', title: value.output_folder || '' }, value.output_folder || t('folderDefault')),
              h(Button, { variant: 'outline', size: 'sm', disabled, onClick: () => browse('output_folder') }, t('browse')),
              value.output_folder ? h(Button, { variant: 'ghost', size: 'sm', disabled, onClick: () => edit('output_folder', '') }, t('reset')) : null),
            manualBox('output_folder')),
          h(Row, { title: t('keep'), hint: t('keepHint') }, segmented('keep', 'keep_days', [[0, t('keepOff')], [7, fill(t('days'), 7)], [30, fill(t('days'), 30)], [90, fill(t('days'), 90)]], t('keep')))),

        h(Section, { title: t('after') },
          h(Row, { title: t('preview'), hint: t('previewHint') }, segmented('preview', 'preview_in_chat', [[true, t('on')], [false, t('off')]], t('preview'))),
          h(Row, { title: t('open'), hint: t('openHint') }, segmented('open', 'open_when_done', [['nothing', t('nothing')], ['project', t('projectFile')], ['pictures', t('pictures')], ['folder', t('outFolder')]], t('open'))),
          h(Row, { title: t('language'), hint: t('languageHint') }, segmented('lang', 'report_language', [['both', t('both')], ['en', t('english')], ['zh', t('chinese')]], t('language'))))),

      h(Picker, {
        open: picking !== null, renderFactorySlot,
        onPicked: picked,
        onCancel: () => setPicking(null),
        onError: (error) => { setNotice(fill(t('pickFailed'), error?.message ?? String(error))); setManual(picking); setPicking(null) },
        onMissing: () => { setManual(picking); setPicking(null) },
      }))
    }

    return {
      inject: ['slots', 'locale', 'configForms'],
      apply(ctx) {
        ctx.effect(() => ctx.locale.register('graphpadPrism', { en, zh }))
        const shared = ctx.configForms.get(ENTRY)
        const form = { subscribe: (f) => shared.subscribe(f), getSnapshot: () => shared.getSnapshot(), mutate: (ops) => shared.mutate(ops) }
        ctx.slots.inject('plugins.bundle.config', () => ctx.slots.register(
          { name: 'plugins.bundle.config', key: NAME, locale: 'graphpadPrism' },
          ({ t, renderFactorySlot }) => h(Form, { t, form, renderFactorySlot })))
      },
    }
  },
})
})()
