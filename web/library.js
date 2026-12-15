import { escape as e, icon, button, attrs, tool, stateColor } from './ui.js'

export function projectLabel(p,projects) {
  return projects.some(other=>other.id!==p.id&&other.title===p.title)
    ? p.title+' · '+p.id.slice(0,8)
    : p.title
}

function tree(project,selected) {
  const children=new Map()
  for(const n of project.nodes) {
    const key=n.parent||null
    if(!children.has(key)) children.set(key,[])
    children.get(key).push(n)
  }
  const render=id=>(children.get(id)||[]).map(n=>`<li>
    <button class="nav-node flex" data-action="select" ${attrs(n.id)} title="${e(n.id+' · '+n.title+' · '+n.status)}"
      ${selected===n.id?'aria-current="page"':''}>
      <i class="${stateColor[n.status]||'slate'}"></i><span>${e(n.title)}</span>
      ${n.summaryStale?`<small class="needs-review" title="摘要待更新" aria-label="摘要待更新">${icon('CircleAlert',14)}</small>`:''}</button>
    ${children.has(n.id)?`<ul>${render(n.id)}</ul>`:''}</li>`).join('')
  return `<ul class="nav-tree">${render(null)}</ul>`
}

export function library(projects,pid,nid) {
  return `<header class="flex"><strong>我的项目</strong><span class="spacer"></span>${tool('projects','Ellipsis','工作区操作')}</header>
    ${button('new-project','Plus','新建项目','btn new-project')}
    <div class="nav-scroll">${projects.map(p=>`<div class="project-row${p.id===pid?' active':''}">
      <button class="nav-project flex" data-action="choose" ${attrs(p.id)} title="${e(projectLabel(p,projects))}">
        ${icon(p.id===pid?'ChevronDown':'ChevronRight',14)}${icon('Folder',16)}<span>${e(p.title)}</span>${p.sample?'<small>示例</small>':''}</button>
      ${tool('delete-project','Trash2',(p.sample?'移除示例项目':'删除项目')+'「'+projectLabel(p,projects)+'」',attrs(p.id))}</div>
      ${p.id===pid&&p.nodes.length?tree(p,nid):''}`).join('')}</div>
    <footer>${projects.some(p=>p.id==='example')?'':button('example','BookOpen','查看示例','nav-utility')}
    ${button('history','History','工作区历史','nav-utility')}</footer>`
}
