import { escape as e, icon, attrs, button, tool, badge, symbol, notes, eventIcons, materialIcons, newest, clock, day, stamp } from './ui.js'

export function empty(glyph,title,desc='') {
  return `<div class="empty">${icon(glyph,30)}<b>${e(title)}</b><p>${e(desc)}</p></div>`
}
function timeline(n) {
  const items=newest([
    ...n.events.map(row=>({...row,kind:'event'})),
    ...n.runs.map(row=>({...row,kind:'run',type:row.status==='失败'?'失败':'运行'})),
    ...n.materials.map(row=>({...row,kind:'material',type:'材料'}))
  ])
  if(!items.length) return empty('NotebookPen','开始第一条记录','记下灵感、实验变化或新发现。')
  let prev=''
  return `<div class="timeline">${items.map(row=>{
    const date=day(row.time)
    const marker=date!==prev ? `<div class="day">${e(date)}</div>` : ''
    prev=date
    const kind=row.kind
    const heading=kind==='run' ? '运行 '+row.id : kind==='material' ? '添加材料' : row.type
    const content=kind==='event' ? row.text : kind==='run' ? row.name : row.title
    return marker+`<button class="entry" data-action="${kind}" ${attrs(row.id)}>
      ${symbol(eventIcons[row.type]||notes.记录,16)}
      <span class="event-body">
        <span class="event-meta"><strong>${e(heading)}</strong>
          ${kind==='run'?badge(row.status):''}
          ${kind==='event'&&row.author&&row.author!=='我'?`<small>${e(row.author)}</small>`:''}
          <time>${clock(row.time)}</time>
        </span>
        <span class="event-text">${e(content)}${row.metric ? `<b> · ${e(row.metric)}</b>` : ''}</span>
      </span></button>`
  }).join('')}</div>`
}
function composer(draft) {
  return `<form id="composer">
    <textarea aria-label="记录内容" maxlength="12000" name="text" rows="2" placeholder="记录想法、观察或实验进展…">${e(draft.text)}</textarea>
    <div class="flex"><button type="button" class="note-kind" data-action="note-kind">${icon(notes[draft.type][0],15)}${draft.type}${icon('ChevronDown',13)}</button>
    ${tool('material','Paperclip','添加材料')}
    ${tool('run','Play','登记运行')}
    <span class="spacer"></span><small>Ctrl + Enter</small>
    <button class="send" aria-label="保存记录" title="保存记录" ${draft.text.trim()?'':'disabled'}>${icon('ArrowUp',19)}</button></div>
  </form>`
}
function summary(n,p) {
  const parent=p.nodes.find(row=>row.id===n.parent)
  return `<div class="summary">
    ${parent?`<button class="parent" data-action="select" ${attrs(parent.id)}>${icon('GitBranch',16)} 源自 ${e(parent.id)} · ${e(parent.title)} ${icon('ArrowUpRight',14)}</button>`:''}
    ${[['goal','研究目的'],['reason','分支依据'],['method','实验方法'],['conclusion','当前结论'],['next','下一步'],['repeat','重复研究']].map(([key,label])=>
       (key==='reason'&&!n[key])?'':`<section><h4>${label}</h4><p>${e(n[key])||'尚未填写'}</p></section>`).join('')}
    ${n.approvals?.length?`<section><h4>分支评审</h4>${n.approvals.map(r=>`<p>${e(r.author)} · ${e(r.decision)}　${e(r.text)}</p>`).join('')}</section>`:''}
    ${button('edit','Pencil','编辑摘要')}
  </div>`
}
function runs(n) {
  return `<div class="section-actions">
    ${button('compare','GitCompare','对比运行','btn',n.runs.length<2?'disabled title="至少需要两次运行"':'')}
    ${button('run','Plus','登记运行','btn primary')}</div>
    ${!n.runs.length?empty('FlaskConical','还没有运行记录','登记参数、代码版本和运行结果。'):
      newest(n.runs).map(r=>`<button class="record" data-action="run" ${attrs(r.id)}>
        <span class="flex"><span class="num">${e(r.id)}</span>${badge(r.status)}<time>${stamp(r.time)}</time></span>
        <strong>${e(r.name)}</strong>${r.params?`<small>${e(r.params)}</small>`:''}
        ${r.metric?`<b class="result">${e(r.metric)}</b>`:''}
      </button>`).join('')}`
}
export function fileAccess(row) {
  const url=row.url||''
  if(/^\/api\/files\/[a-f0-9]{64}$/.test(url)) return `<a class="btn" href="${e(url)}" download="${e(row.filename||row.title)}">${icon('Download',16)}下载</a>`
  if(/^https?:\/\//i.test(url)) return `<a class="btn" href="${e(url)}" target="_blank" rel="noopener noreferrer">${icon('ExternalLink',16)}打开</a>`
  if(url) return button('copy-path','Copy','复制路径','btn',attrs(row.id))
  return ''
}
function materials(n) {
  return `<div class="section-actions">${button('material','Plus','添加材料','btn primary')}</div>
    ${!n.materials.length?empty('Paperclip','还没有实验材料','保存代码、数据、文献或本地附件。'):
      newest(n.materials).map(r=>`<div class="record material">
        <div class="flex">${symbol([materialIcons[r.type]||'Paperclip','blue'])}
        <strong>${e(r.title)}</strong><span class="spacer"></span>${tool('material','Pencil','编辑材料',attrs(r.id))}</div>
        <small>${e(r.note)}</small><small>${e(r.filename||r.url)}</small>
        <div class="flex"><small>${e(r.type)} · ${stamp(r.time)}</small><span class="spacer"></span>${fileAccess(r)}</div>
        </div>`).join('')}`
}

export function inspect(p,n,tab,draft) {
  const tabs=[['timeline','时间线'],['summary','摘要'],['runs','运行',n.runs.length],['materials','材料',n.materials.length]]
  const content={timeline,summary,runs,materials}[tab](n,p)
  return `<div class="panel-head">
    <div class="flex cap">
      ${tool('back','ArrowLeft','返回科研树','id="back"')}
      <span class="num">${e(n.id)}</span><span class="dot">·</span>${e(n.kind)}
      <button class="node-status" data-action="status" aria-label="修改节点状态">${badge(n.status)}${icon('ChevronDown',13)}</button>
      <span class="spacer"></span>
      ${tool('edit','Pencil','编辑节点')}${tool('node-actions','Ellipsis','更多节点操作')}
    </div>
    <h1>${e(n.title)}</h1>
    ${n.goal ? `<p title="${e(n.goal)}">${e(n.goal)}</p>`:''}
    </div>
    <nav class="tabs">${tabs.map(([key,name,count])=>`<button type="button" data-action="tab" ${attrs(key)} class="${tab===key?'active':''}">${name}${count!==undefined?`<span>${count}</span>`:''}</button>`).join('')}</nav>
    <div class="scroll" id="details">${content}</div>
    ${tab==='timeline'?composer(draft):''}`
}
