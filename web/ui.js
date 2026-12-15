import { icons } from './icons.js'

export const $ = selector => document.querySelector(selector)
export const escape = str => String(str ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c])
export const icon = (name, size = 18) =>
  `<svg class="icon" width="${size}" height="${size}" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${icons[name] || icons.CircleDot}</svg>`

export const button = (action, glyph, label, cls='btn', attrs='') =>
  `<button type="button" data-action="${action}" class="${cls}" ${attrs}>${glyph ? icon(glyph,17) : ''}${escape(label)}</button>`
export const tool = (action, glyph, label, attrs='') =>
  `<button type="button" data-action="${action}" class="tool" aria-label="${escape(label)}" title="${escape(label)}" ${attrs}>${icon(glyph)}</button>`
export const attrs = id => `data-id="${escape(id)}"`
export const statuses = ['待开始','进行中','已完成','已暂停','已终止']
export const outcomes = [['','未标注'],['支持假设','支持假设'],['否定假设','否定假设'],['证据不足','证据不足'],['待定','待定']]
export const outcomeColor = {'支持假设':'green','否定假设':'red','证据不足':'orange','待定':'slate'}
export function outcomeBadge(outcome) {
  if (!outcome) return ''
  return `<span class="outcome ${outcomeColor[outcome] || 'slate'}">${escape(outcome)}</span>`
}
export function runAge(run) {
  if (run?.status !== '运行中' || !run.time) return null
  const ms = Date.now() - new Date(run.time).getTime()
  if (!Number.isFinite(ms) || ms < 0) return null
  const mins = Math.floor(ms / 60000)
  if (mins < 60) return { text: `已运行 ${mins} 分钟`, stale: false }
  const hours = Math.floor(mins / 60)
  return { text: hours >= 4 ? `已运行 ${hours} 小时 · 请核实` : `已运行 ${hours} 小时`, stale: hours >= 4 }
}
export function isImageAttachment(row) {
  return /^\/api\/files\/[a-f0-9]{64}$/.test(row?.url || '') &&
    /\.(png|jpe?g|gif|webp)$/i.test(row?.filename || row?.title || '')
}
export const kinds = {
  探索: ['NotebookPen','green'],
  立项: ['BookOpen','purple'], 基线: ['ChartNoAxesCombined','blue'], 实验: ['FlaskConical','green'],
  分析: ['ChartColumn','orange'], 验证: ['ClipboardCheck','purple'], 复现: ['Copy','blue'],
  调研: ['FileSearch','blue'], 总结: ['Flag','orange']
}
export const notes = {
  记录:['NotebookPen','green'], 想法:['Lightbulb','orange'], 观察:['Eye','blue'],
  调整:['SlidersHorizontal','purple'], 结论:['Flag','green'], 讨论:['MessageSquare','blue']
}
export const eventIcons = {
  ...notes, 材料:['Paperclip','slate'], 运行:['Play','green'], 失败:['CircleAlert','red'],
  立项:['BookOpen','purple'], 分叉:['GitBranch','green'], 状态:['CircleDot','slate'], 评审:['ListChecks','purple']
}
export const materialIcons = {代码:'CodeXml',文档:'NotebookPen',数据:'Database',文献:'BookOpen',产出:'ChartColumn',附件:'Paperclip',链接:'Link2'}
export const stateColor = {'已完成':'green','进行中':'blue','运行中':'blue','待开始':'slate','失败':'red','已暂停':'orange','已终止':'slate'}
export function badge(status) {
  return `<span class="badge ${stateColor[status] || 'slate'}"><i></i>${escape(status)}</span>`
}
export function symbol([glyph, color], size=18) {
  return `<span class="symbol ${color}">${icon(glyph, size)}</span>`
}

export const uid = () => crypto.randomUUID()
export const now = () => new Date().toISOString()
export const pad = number => String(number).padStart(2,'0')
export function localInput(time=now()) {
  const date = new Date(time)
  return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16)
}
export function day(time) {
  return new Date(time).toLocaleDateString('zh-CN',{year:'numeric',month:'long',day:'numeric'})
}
export function clock(time) {
  const d=new Date(time)
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}
export function stamp(time) {
  const d=new Date(time)
  return `${d.getMonth()+1}月${d.getDate()}日 ${clock(time)}`
}
export const newest = rows => [...rows].sort((a,b) => new Date(b.time)-new Date(a.time))

export function mainPath(project) {
  const byId=new Map(project.nodes.map(n=>[n.id,n]))
  const path=new Set()
  let node=byId.get(project.mainId)
  while (node && !path.has(node.id)) {
    path.add(node.id)
    node=byId.get(node.parent)
  }
  return path
}
export function sequence(items, prefix, length) {
  const last=items.reduce((v,i)=>Math.max(v,Number(i.id.slice(1))||0),0)
  return prefix+String(last+1).padStart(length,'0')
}
