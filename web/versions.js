import { escape as e, attrs, button, icon, clock, day } from './ui.js'
import { backgroundOf, summaryOf, conclusionOf, nextNote, references } from './node-data.js'

const labels={title:'节点名称',summary:'摘要',goal:'实验背景',method:'实验内容',conclusion:'实验总结',next:'下一步',sections:'章节',refs:'摘要引用'}

export function nodeHistory(n) {
  if(n.versions?.length) return n.versions
  return [{number:1,author:'历史记录',reason:'初始记录',time:n.updatedAt||n.createdAt,changes:{}}]
}

export function versionBody(n,number) {
  const versions=nodeHistory(n)
  if(!Number.isInteger(number)||number<1||number>versions.length) throw Error('节点版本不存在')
  const body={title:n.title,summary:summaryOf(n),goal:backgroundOf(n),method:n.method||'',
    conclusion:conclusionOf(n),next:nextNote(n)||'',sections:n.sections||[],refs:n.refs||[]}
  for(let i=versions.length-1;i>=number;i--) {
    for(const [key,change] of Object.entries(versions[i].changes)) body[key]=change.before
  }
  return body
}

export function researchBar(n) {
  const latest=nodeHistory(n).at(-1)
  return `<div class="research-bar flex">
    ${button('tab','History','版本历史 · V'+latest.number,'book-origin',attrs('versions'))}
    ${n.versions?.length?`<small>${e(latest.author)}</small>`:''}
    <span class="spacer"></span>
    ${button('node-path','Folder','节点文件','book-origin')}
    ${button('update-research','Pencil','更新研究','book-origin')}</div>`
}

export function staleBadge(n) {
  return n.summaryStale?`<button class="stale" data-action="summary-edit">${icon('CircleAlert',14)}摘要待更新</button>`:''
}

function byline(v) {
  return e(v.author)+(v.time?' · '+day(v.time)+' '+clock(v.time):'')
}

export function versionLog(n) {
  const versions=nodeHistory(n)
  return `<h2 class="book-subheading">版本历史</h2>${[...versions].reverse().map(v=>{
    const changed=Object.keys(v.changes).map(key=>labels[key]).join('、')
    const source=v.restoredFrom?'恢复自 V'+v.restoredFrom:''
    return `<button type="button" class="version-entry" data-action="node-version" ${attrs(v.number)}>
      <span class="num">V${v.number}</span><span><b>${e(v.reason)}</b>
      ${source||changed?`<small>${[source,changed].filter(Boolean).join(' · ')}</small>`:''}
      <small>${byline(v)}</small></span>${v.number===versions.length?'<span class="latest">当前</span>':''}
      ${icon('ChevronRight',16)}</button>`
  }).join('')}`
}

function display(n,key,value) {
  if(key==='refs') return references(n,{refs:value}).map(r=>r.label+' · '+r.id).join('\n')
  if(key==='sections') return value.map(s=>[s.title,s.text,display(n,'refs',s.refs||[])].filter(Boolean).join('\n')).join('\n\n')
  return value
}

export function versionPreview(n,number) {
  const v=nodeHistory(n)[number-1]
  const body=versionBody(n,number)
  const full=Object.keys(labels).map(key=>{
    const text=display(n,key,body[key])
    return text?`<section><b>${labels[key]}</b><p class="book-text">${e(text)}</p></section>`:''
  }).join('')
  const diff=number===1?'':Object.entries(v.changes).map(([key,{before,after}])=>
    `<section><b>${labels[key]}</b>
      <p class="book-text was"><small>修改前</small>${e(display(n,key,before)||'（空）')}</p>
      <p class="book-text became"><small>修改后</small>${e(display(n,key,after)||'（空）')}</p></section>`).join('')
  return `<div class="version-preview"><small>${byline(v)}</small><p class="book-text">${e(v.reason)}</p>
    ${diff?diff+`<details><summary>查看这版全文</summary>${full}</details>`:full}</div>`
}
