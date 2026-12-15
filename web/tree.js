import { $, escape as e, badge, outcomeBadge, icon, attrs, kinds, symbol, mainPath, stamp, tool, button } from './ui.js'

import { canBranch,summaryOf } from './node-data.js'

let W,H
const canvas=$('#canvas')
let positions, plane, zoom=1, tx=0, ty=0, drag=null, shown=null, centered=true

// Pack each subtree against the previous one's right contour, keeping parents centered.
function layout(nodes) {
  const compact=canvas.clientWidth<560
  W=compact?126:228
  H=compact?106:110
  const DX=W+(compact?12:48)
  const dy=H+(canvas.clientHeight<720?46:64)
  const children=new Map()
  for (const node of nodes) {
    if (!children.has(node.parent)) children.set(node.parent,[])
    children.get(node.parent).push(node)
  }
  function place(n) {
    const subs=(children.get(n.id)||[]).map(place)
    const l=[], r=[], offsets=[]
    for (const sub of subs) {
      let dx=0
      sub.left.forEach((x,i)=>{
        if (i<r.length) dx=Math.max(dx,r[i]-x+1)
      })
      offsets.push(dx)
      sub.left.forEach((x,i)=>{
        l[i]=Math.min(l[i]??Infinity,x+dx)
        r[i]=Math.max(r[i]??-Infinity,sub.right[i]+dx)
      })
    }
    const mid=(offsets.at(-1)||0)/2
    return {node:n,subs,offsets:offsets.map(x=>x-mid),
      left:[0,...l.map(x=>x-mid)], right:[0,...r.map(x=>x-mid)]}
  }
  const root=place(children.get(null)[0]), map=new Map()
  const xmin=Math.min(...root.left), xmax=Math.max(...root.right)
  function collect(tree,x,y) {
    map.set(tree.node.id,{node:tree.node,x:x*DX,y:y*dy})
    tree.subs.forEach((sub,i)=>collect(sub,x+tree.offsets[i],y+1))
  }
  collect(root,-xmin,0)
  return {map,width:(xmax-xmin)*DX+W,height:(root.left.length-1)*dy+H}
}

function edge(a,b,main) {
  const x=a.x+W/2, y=a.y+H, end=b.x+W/2, dir=Math.sign(end-x)
  const mid=(b.y+y)/2, radius=Math.min(17,Math.abs(end-x)/2)
  const d=!dir ? `M${x},${y} V${b.y}` :
    `M${x},${y} V${mid-radius} Q${x},${mid} ${x+radius*dir},${mid} H${end-radius*dir} Q${end},${mid} ${end},${mid+radius} V${b.y}`
  return `<path d="${d}" class="${main?'trunk':''}" />`
}
function card({node:n,x,y},active) {
  const count=n.runs.length
  const running=n.runs.filter(r=>r.status==='运行中').length
  return `<div class="node${active?' selected':''}" style="left:${x}px;top:${y}px;width:${W}px;height:${H}px">
    <button type="button" class="nodecard" data-action="select" ${attrs(n.id)} aria-pressed="${active}" title="${e(n.title)}">
      <span class="node-top">${symbol(kinds[n.kind] || kinds.实验,16)}
        <span class="node-titles"><span class="num">${e(n.id)}</span><strong>${e(n.title)}</strong></span>
      </span>
      <span class="node-foot"><span class="node-tags">${badge(n.status)}${outcomeBadge(n.outcome)}</span>
        <span class="counts" title="${running?`${running} 次运行中 · `:''}运行 · 评论">${running?`<span class="live-dot" title="${running} 次运行中"></span>`:''}${icon('Play',13)}${count} ${icon('MessageSquare',14)}${n.comments?.length||0}</span>
      </span>
    </button>
    ${canBranch(n)?`<button class="add-child" title="从此节点分叉" aria-label="从 ${e(n.id)} 新建节点" data-action="add-child" ${attrs(n.id)}>${icon('Plus',15)}</button>`:''}
  </div>`
}
function redraw() {
  if(!plane?.isConnected) return
  plane.style.transform=`translate(${tx}px,${ty}px) scale(${zoom})`
  canvas.style.backgroundPosition=`${tx}px ${ty}px`
  $('#zoomValue').textContent=Math.round(zoom*100)+'%'
}
export function fit() {
  if (!plane) return
  const w=canvas.clientWidth,h=canvas.clientHeight
  zoom=Math.max(.08,Math.min(1.1, (w-(w<560?22:48))/positions.width,(h-140)/positions.height))
  if (zoom>0.99 && zoom<1.04) zoom=1
  tx=(w-positions.width*zoom)/2
  ty=(h-positions.height*zoom)/2+2
  centered=true
  redraw()
}
export function scale(mult,x=canvas.clientWidth/2,y=canvas.clientHeight/2) {
  if (!plane) return
  const changed=Math.max(.08,Math.min(2,zoom*mult))
  tx=x-(x-tx)*changed/zoom
  ty=y-(y-ty)*changed/zoom
  zoom=changed
  centered=false
  redraw()
}
export function focus(id) {
  if(!plane || !positions.map.has(id)) return
  const point=positions.map.get(id)
  zoom=Math.max(.9,zoom)
  tx=canvas.clientWidth/2-(point.x+W/2)*zoom
  ty=canvas.clientHeight/2-(point.y+H/2)*zoom
  centered=false
  redraw()
}
let lastDraw
export function clearTree() {
  plane=positions=lastDraw=shown=drag=null
  canvas.className='welcome'
  canvas.style.backgroundPosition=''
  $('#tools').innerHTML=$('#navigator').innerHTML=''
}

export function drawTree(project,current,view,onlyMain,reset=false) {
  lastDraw={project,current,view,onlyMain}
  const path=mainPath(project)
  const nodes=project.nodes.filter(n=>!onlyMain||path.has(n.id))
  const key=project.id+':'+view+':'+nodes.map(n=>n.id).join(',')
  const before=shown
  shown=key
  $('#tools').innerHTML=`<div class="switch">
    ${button('tree','Network','探索树',view==='tree'?'active':'')}
    ${button('list','List','列表',view==='list'?'active':'')}
    </div><div class="view-options">
    ${button('copy-project-agent','Copy','复制项目给 Agent','btn compact')}
    ${project.proposals?.length ? button('proposals','ListChecks','待评审 '+project.proposals.length,'btn pending') : ''}
    <button class="toggle ${onlyMain?'on':''}" data-action="main-only" aria-pressed="${onlyMain}"><span></span>仅看主线</button></div>`
  canvas.className=view
  plane=null
  $('#navigator').innerHTML=''
  if(view==='list') {
    canvas.innerHTML=`<div class="rows">${nodes.map(n=>`<button class="node-row ${n.id===current?'chosen':''}" data-action="select" ${attrs(n.id)}>
      ${symbol(kinds[n.kind]||kinds.实验)}<span class="row-info"><b><span class="num">${e(n.id)}</span> ${e(n.title)}</b>
      <small>${e(summaryOf(n)||n.goal||'暂无摘要')}</small></span>
        <small>${n.runs.length} 次运行 · ${n.comments?.length||0} 条评论</small> ${outcomeBadge(n.outcome)} ${badge(n.status)}
      <small>${stamp(n.updatedAt)}</small></button>`).join('')}</div>`
    return
  }
  positions=layout(nodes)
  canvas.classList.toggle('compact',W===126)
  const points=[...positions.map.values()]
  const edges=points.filter(p=>p.node.parent).sort((a,b)=>Number(path.has(a.node.id))-Number(path.has(b.node.id)))
  canvas.innerHTML=`<div id="plane" style="width:${positions.width}px;height:${positions.height}px">
    <svg class="edges" width="${positions.width}" height="${positions.height}">${edges.map(p=>edge(positions.map.get(p.node.parent),p,path.has(p.node.id))).join('')}</svg>
    ${points.map(p=>card(p,p.node.id===current)).join('')}</div>`
  plane=$('#plane')
  $('#navigator').innerHTML=`<div class="zoom">
    ${tool('zoom-out','Minus','缩小')}<button data-action="actual" id="zoomValue" title="重置为 100%"></button>
    ${tool('zoom-in','Plus','放大')}<span class="divider"></span>${tool('fit','Maximize','适合窗口')}
    </div>${tool('focus','LocateFixed','定位所选节点')}
    <div class="legend"><span></span>主线<span></span>分支</div>`
  if(reset || key!==before) {
    fit()
    // On a narrow screen start at a legible size and leave "fit" for the overview.
    if(zoom<.72) focus(current)
  }
  else redraw()
}
export const actual=()=>scale(1/zoom)

canvas.addEventListener('wheel',event=>{
  if(!plane) return
  event.preventDefault()
  const box=canvas.getBoundingClientRect()
  scale(Math.exp(-Math.sign(event.deltaY)*.1),event.clientX-box.left,event.clientY-box.top)
},{passive:false})
canvas.addEventListener('pointerdown',event=>{
  if(!plane || event.button!==0 || event.target.closest('button')) return
  canvas.setPointerCapture(event.pointerId)
  drag={x:event.clientX-tx,y:event.clientY-ty}
  canvas.classList.add('grabbing')
})
canvas.addEventListener('pointermove',event=>{
  if(!drag) return
  tx=event.clientX-drag.x
  ty=event.clientY-drag.y
  centered=false
  redraw()
})
canvas.addEventListener('lostpointercapture',()=>{
  drag=null
  canvas.classList.remove('grabbing')
})
canvas.addEventListener('keydown',event=>{
  if (!plane) return
  const move={ArrowLeft:[45,0],ArrowRight:[-45,0],ArrowUp:[0,45],ArrowDown:[0,-45]}[event.key]
  if(!move) return
  event.preventDefault()
  tx+=move[0]
  ty+=move[1]
  centered=false
  redraw()
})
new ResizeObserver(()=>{
  if(!plane?.isConnected) return
  if(canvas.classList.contains('compact')!==(canvas.clientWidth<560)) {
    const {project,current,view,onlyMain}=lastDraw
    drawTree(project,current,view,onlyMain,true)
  } else if(centered) fit()
}).observe(canvas)
