import { escape as e, icon, attrs, button, tool, badge, outcomeBadge, runAge, isImageAttachment, symbol, kinds, notes, eventIcons, materialIcons, newest, clock, day, stamp } from './ui.js'
import { renderMarkdown } from './markdown.js'
import { researchBar, staleBadge, versionLog } from './versions.js'
import { feedback } from './feedback.js'
import { summaryOf, backgroundOf, conclusionOf, references, messages, nextNote, excerpt, legacyTitles, hasArchive } from './node-data.js'

export function empty(glyph,title,desc='') {
  return `<div class="empty">${icon(glyph,30)}<b>${e(title)}</b><p>${e(desc)}</p></div>`
}
function timeline(n) {
  const items=newest([
    ...n.events.map(row=>({...row,kind:'event'})),
    ...n.runs.map(row=>({...row,kind:'run',type:row.status==='失败'?'失败':'运行'})),
    ...n.materials.map(row=>({...row,kind:'material',type:'材料'}))
  ])
  if(!items.length) return empty('NotebookPen','暂无记录')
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
    <textarea aria-label="记录内容" maxlength="12000" name="text" rows="2" placeholder="写记录…">${e(draft.text)}</textarea>
    <div class="flex"><button type="button" class="note-kind" data-action="note-kind">${icon(notes[draft.type][0],15)}${draft.type}${icon('ChevronDown',13)}</button>
    ${tool('material','Paperclip','添加材料')}
    ${tool('run','Play','登记运行')}
    <span class="spacer"></span><small>Ctrl + Enter</small>
    <button class="send" aria-label="保存记录" title="保存记录" ${draft.text.trim()?'':'disabled'}>${icon('ArrowUp',19)}</button></div>
  </form>`
}
function runs(n) {
  return `<div class="section-actions">
    ${n.runs.length?button('reuse-run','Copy','复用配置'):''}
    ${button('compare','GitCompare','对比运行','btn',n.runs.length<2?'disabled title="至少需要两次运行"':'')}
    ${button('run','Plus','登记运行','btn primary')}</div>
    ${!n.runs.length?empty('FlaskConical','暂无运行记录'):
      newest(n.runs).map(r=>{
        const age=runAge(r)
        return `<div class="run-card"><button class="record" data-action="run" ${attrs(r.id)}>
        <span class="flex"><span class="num">${e(r.id)}</span>${badge(r.status)}${age?`<span class="run-age${age.stale?' stale-run':''}">${e(age.text)}</span>`:''}<time>${stamp(r.time)}</time></span>
        <strong>${e(r.name)}</strong>${r.author?`<small>${e(r.author)}${r.verifies?' · 复验 '+e(r.verifies==='node'?'本节点':r.verifies):''}</small>`:''}${r.params?`<small>${e(r.params)}</small>`:''}
        ${r.metric?`<b class="result">${e(r.metric)}</b>`:''}
        ${r.output?`<small>产出 · ${e(r.output)}</small>`:''}
      </button>${r.status==='运行中'?'':button('verify','ClipboardCheck','登记复验','btn compact',attrs(r.id))}</div>`}).join('')}`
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
    ${!n.materials.length?empty('Paperclip','暂无材料'):
      newest(n.materials).map(r=>`<div class="record material">
        <div class="flex">${symbol([materialIcons[r.type]||'Paperclip','blue'])}
        <strong>${e(r.title)}</strong><span class="spacer"></span>${tool('material','Pencil','编辑材料',attrs(r.id))}</div>
        ${isImageAttachment(r)?`<button type="button" class="material-thumb" data-action="source" data-kind="material" ${attrs(r.id)} title="查看大图"><img src="${e(r.url)}?inline=1" alt="${e(r.title)}" loading="lazy"></button>`:''}
        <small>${e(r.note)}</small><small>${e(r.filename||r.url)}</small>
        <div class="flex"><small>${e(r.type)} · ${stamp(r.time)}</small><span class="spacer"></span>${fileAccess(r)}</div>
        </div>`).join('')}`
}

const page=(id,glyph,label,count,active)=>`<button data-action="tab" ${attrs(id)} class="book-link${id===active?' current':''}" ${id===active?'aria-current="page"':''}>
    ${icon(glyph,16)}<span>${e(label)}</span>${count?`<small>${count}</small>`:''}</button>`
function links(n) {
  return `<div class="record-links">${page('runs','Play','运行',n.runs.length)}${page('materials','Paperclip','材料',n.materials.length)}
    ${page('timeline','History','过程',n.events.length)}
    ${page('messages','MessageSquare','对话归档',n.conversations?.length)}
    ${hasArchive(n)?page('legacy','History','立项存档'):''}</div>`
}
function cited(n,item) {
  if(!item.refs?.length) return ''
  return `<div class="book-refs">${references(n,item).map(ref=>`<button data-action="source" data-kind="${e(ref.kind)}" ${attrs(ref.id)} title="${e(excerpt(ref.label,120))}" ${ref.row?'':'disabled'}>
    ${icon(ref.icon,14)}${e(excerpt(ref.label,26))}</button>`).join('')}</div>`
}
function fileList() {
  return '<div id="nodeFiles" aria-label="节点文件地址"><small>正在读取文件地址…</small></div>'
}
function handoffButton() {
  return `<div class="agent-actions">
    ${button('copy-agent','Copy','复制给 Agent','btn primary','title="复制节点地址和协作说明"')}
    ${tool('agent-options','ChevronDown','更多复制选项')}</div>`
}
export const fields={goal:'实验背景',method:'实验内容',conclusion:'实验总结',next:'下一步'}
export function valueOfField(n,key) {
  if(key==='goal') return backgroundOf(n)
  return key==='conclusion'?conclusionOf(n):key==='next'?nextNote(n):n[key]
}
function part(n,key,extra='',action='') {
  const label=fields[key], text=valueOfField(n,key)
  return `<section class="part"><div class="flex"><h2>${label}</h2>${tool('field','Pencil','编辑'+label,attrs(key))}<span class="spacer"></span>${action}</div>
    ${text?`<div class="book-text md">${renderMarkdown(text)}</div>`:''}${extra}</section>`
}
function overview(p,n) {
  const children=p.nodes.filter(row=>row.parent===n.id)
  const summary=summaryOf(n)
  const background=[n.reason,...(n.approvals||[]).map(r=>r.author+' · '+r.decision+'　'+r.text)].filter(Boolean)
  const blank=!summary&&!n.summaryStale&&!n.discussion?.draft&&!hasArchive(n)&&
    !Object.keys(fields).some(key=>valueOfField(n,key))&&
    ![children,background,n.sections,n.events,n.runs,n.materials,n.comments,n.conversations,n.refs,messages(n)].some(rows=>rows?.length)
  const method=`<div class="chapters">${(n.sections||[]).map(s=>page('chapter/'+s.id,'NotebookPen',s.title)).join('')}</div>${blank?'':links(n)}`
  const content=`${n.discussion?.draft?`<div class="book-draft flex">${icon('MessageSquare',16)}有一份摘要草稿<span class="spacer"></span>${button('review-draft','','查看草稿')}</div>`:''}
    <section class="abstract">
      <div class="flex"><h2>摘要</h2>${tool('summary-edit','Pencil','编辑摘要')}${staleBadge(n)}</div>
      ${summary?`<div class="book-text md">${renderMarkdown(summary)}</div>`:''}${cited(n,n)}
    </section>
    ${part(n,'goal',background.length?`<details class="book-meta"><summary>分支依据与评审</summary>${background.map(s=>`<p class="book-text">${e(s)}</p>`).join('')}</details>`:'')}
    ${part(n,'method',method,button('section','Plus','添加章节','btn text-btn'))}
    ${part(n,'conclusion')}
    ${part(n,'next',children.map(c=>pageChild(c)).join(''),button('branch','GitBranch','延伸探索','btn text-btn'))}`
  const start=`<section class="first-note">
      <h2>还没有研究记录</h2>
      <p>点击「复制给 Agent」，粘贴到对话中开始讨论。</p>
    </section>${links(n)}
    <details class="node-locations outline"><summary>研究正文</summary>${content}</details>`
  return `${blank?start:content}
    <details class="node-locations"><summary>文件地址</summary>${fileList()}</details>`
}
function pageChild(c) {
  return `<button class="child-link flex" data-action="select" ${attrs(c.id)}>${icon('GitBranch',15)}<span class="num">${e(c.id)}</span>${e(c.title)}<span class="spacer"></span>${badge(c.status)}${icon('ChevronRight',14)}</button>`
}
function chapter(n,section) {
  const i=n.sections.indexOf(section)
  return `<div class="flex book-subheading"><h2>${e(section.title)}</h2><span class="spacer"></span>
    ${i?tool('up','ArrowUp','上移章节',attrs(section.id)):''}
    ${i<n.sections.length-1?tool('down','ArrowUp','下移章节',attrs(section.id)):''}
    ${tool('section','Pencil','编辑章节',attrs(section.id))}</div>
    <div class="book-text md">${renderMarkdown(section.text)}</div>${cited(n,section)}
    <button class="write-summary" data-action="section" ${attrs(section.id)}>${icon('Pencil',16)}继续整理</button>`
}
function rawHistory(n) {
  const list=messages(n)
  const entries=n.conversations||[]
  const logs=list.length?`<div class="book-logs"><h3>历史对话</h3>${list.map(m=>`<details>
    <summary>${e(m.author||'Agent')} <time>${stamp(m.time)}</time>
      ${m.summary?`<span>${e(excerpt(m.summary,100))}</span>`:''}</summary>
    <p>${e(m.text)}</p>${m.prompt?`<details><summary>查看完整任务</summary><p>${e(m.prompt)}</p></details>`:''}</details>`).join('')}</div>`:''
  return `<div class="flex book-subheading"><h2>对话归档</h2><span class="spacer"></span>
    ${button('archive-conversation','Plus','归档对话','btn primary')}</div>
    ${entries.map((c,i)=>`<button class="conversation-row" data-action="source" data-kind="conversation" ${attrs(c.id)}>
      <span class="num">${String(i+1).padStart(2,'0')}</span>
      <span><b>${e(c.title)}</b>
      <small>${c.author?e(c.author)+' · ':''}${stamp(c.time)}</small>
      ${c.summary?`<span class="conversation-note">${e(excerpt(c.summary,180))}</span>`:''}</span>
      ${icon('ChevronRight',16)}</button>`).join('')}
    ${logs}${list.length||entries.length?'':empty('MessageSquare','暂无对话')}`
}
function legacy(n) {
  const init=n.initiation
  return `<div class="book-logs">${init.originalPurpose?`<p>${e(init.originalPurpose)}</p>`:''}
    ${Object.entries(init.steps||{}).map(([key,s])=>`<details><summary>${e(legacyTitles[key]||key)} · ${s.confirmedAt?'已确认':'草稿'}</summary>
      <p>${e([s.choice,s.summary,s.details].filter(Boolean).join('\n\n'))}</p></details>`).join('')}
    ${(init.papers||[]).map(p=>`<details><summary>${e(p.title)} · ${p.verified?'已核对':'待核对'}</summary><p>${e([p.authors,p.year,p.source,p.locator,p.coverage,p.finding,p.notes].filter(Boolean).join('\n'))}</p></details>`).join('')}</div>`
}
function status(n) {
  return `<button class="node-status" data-action="status" aria-label="修改节点状态">${badge(n.status)}${icon('ChevronDown',13)}</button>`
}
export function inspect(p,n,tab,draft,reading,commentDraft) {
  const parent=p.nodes.find(item=>item.id===n.parent)
  if(!reading) return `<div class="panel-head">
    <div class="flex cap"><span class="num">${e(n.id)}</span> · ${e(n.kind)} ${status(n)} ${outcomeBadge(n.outcome)}
      <span class="spacer"></span>${tool('edit','Pencil','编辑节点')}${tool('node-actions','Ellipsis','更多节点操作')}</div>
    <h1>${e(n.title)}</h1></div>
    <div class="scroll" id="details"><div class="summary">
      <section><h4>${summaryOf(n)?'摘要':'实验背景'} ${staleBadge(n)}</h4><p>${e(excerpt(summaryOf(n)||backgroundOf(n),320))}</p></section>
      ${nextNote(n)?`<section><h4>下一步</h4><p>${e(excerpt(n.next,160))}</p></section>`:''}
      <div class="preview-open flex">${button('open-book','BookOpen','打开节点')}${handoffButton()}</div>
      ${links(n)}</div></div>`
  const section=(n.sections||[]).find(s=>'chapter/'+s.id===tab)
  const label={timeline:'过程记录',runs:'运行与复验',materials:'材料',legacy:'立项存档'}[tab]
  const body=tab==='versions'?versionLog(n):tab==='messages'?rawHistory(n):tab==='files'?fileList():section?chapter(n,section):!label?overview(p,n):
    `<h2 class="book-subheading">${label}</h2>${tab==='timeline'?composer(draft):''}${({timeline,runs,materials,legacy})[tab](n)}`
  return `<div class="book-pane" id="details"><article class="book-page">
      <header class="book-title">
        <div class="flex book-line">
          ${tab!=='summary'?button('open-book','ArrowLeft','返回节点','book-origin'):button('return-tree','Network','探索树','book-origin')}
          ${parent?`<span>/</span><button class="book-origin" title="${e(parent.title)}" data-action="select" ${attrs(parent.id)}>${e(parent.id)}</button>`:''}
          / <span class="num">${e(n.id)}</span> ${status(n)} ${outcomeBadge(n.outcome)}
          <span class="spacer"></span>${tool('node-actions','Ellipsis','更多节点操作')}</div>
        <div class="flex book-heading">${symbol(kinds[n.kind]||kinds.探索,17)}
          <h1><button class="editable-name" data-action="edit" title="编辑节点名称和类型">${e(n.title)} ${icon('Pencil',15)}</button></h1>
          <div class="flex node-commands">${handoffButton()}
            ${button('show-feedback','MessageSquare','评论 '+(n.comments?.length||0),'btn comment-toggle')}</div></div>
        ${tab==='summary'?researchBar(n):tab==='files'?button('material','Plus','添加材料','btn compact file-add'):''}
      </header>${body}
      <footer class="book-footer">${e(n.repeat)}　·　更新于 ${stamp(n.updatedAt)}</footer>
    </article></div>${feedback(n,commentDraft)}`
}
