import { escape as e, button, icon, tool } from './ui.js'

const kinds={
  folder:['Folder','节点目录'], readme:['BookOpen','README.md'], summary:['NotebookPen','SUMMARY.md'],
  code:['CodeXml','代码'], document:['BookOpen','文档'], data:['Database','数据'],
  output:['ChartColumn','产出'], file:['Paperclip','文件'], record:['History','记录'],
  guide:['BookOpen','说明']
}
const related=['code','document','data','output','file']

function row(file,compact=false) {
  const [glyph,type]=kinds[file.kind]||kinds.file
  const label=compact||!file.label||file.kind==='readme'||file.kind==='summary'?type:file.label
  return `<div class="path-row" data-kind="${e(file.kind)}">
    <span class="path-label" title="${e(file.label||type)}">${icon(glyph,15)}${e(label)}</span>
    <code dir="auto">${e(file.path)}</code>
    ${tool('copy-location','Copy','复制'+label+'路径')}
  </div>`
}
function group(name,rows) {
  if(!rows.length) return ''
  return `<section class="path-group"><h3>${e(name)}</h3>${rows.map(file=>row(file)).join('')}</section>`
}
export function fileMarkup({path,files=[],readme},full) {
  const refs=files.filter(f=>related.includes(f.kind))
  const guide=files.find(f=>f.kind==='readme')
  const folder={kind:'folder',path}
  if(!full) {
    // Give each type a chance to appear even when one file has many references.
    const selected=related.map(type=>refs.find(f=>f.kind===type)).filter(Boolean).slice(0,3)
    const rest=refs.length-selected.length
    return `<div class="path-preview">
      ${row(guide||folder,true)}
      ${selected.map(f=>row(f,true)).join('')}
      ${rest?button('node-path','ChevronRight','另有 '+rest+' 个关联位置','more-files'):''}
    </div>`
  }
  return `<div class="file-page">
    <div class="flex"><h2>节点文件</h2><span class="spacer"></span>${tool('refresh-files','RefreshCw','刷新文件地址')}</div>
    ${row(folder)}
    ${guide?row(guide):''}
    ${readme?`<details class="readme-preview"><summary>查看 README.md 与 Agent 协作约定</summary><pre>${e(readme)}</pre></details>`:''}
    ${group('代码、文档与数据',refs)||'<div class="no-paths">暂无关联文件</div>'}
    ${group('记录与说明',files.filter(f=>!related.includes(f.kind)&&f!==guide))}
  </div>`
}
export function showFiles(container,info,full) {
  container.innerHTML=fileMarkup(info,full)
}
export async function copyLocation(button) {
  const code=button.closest('.path-row').querySelector('code')
  try {
    await navigator.clipboard.writeText(code.textContent)
  } catch {
    const range=document.createRange()
    range.selectNodeContents(code)
    const selection=window.getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
    throw Error('路径已选中，可以按 Ctrl+C 复制')
  }
}
