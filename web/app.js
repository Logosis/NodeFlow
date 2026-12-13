import { $, icon, escape as e, button, tool, attrs, badge, notes, kinds, symbol, mainPath,
  uid, now, sequence, day, clock, statuses, localInput } from './ui.js'
import { drawTree, scale, fit, actual, focus } from './tree.js'
import { inspect, empty } from './panel.js'
import * as forms from './forms.js'
import { exampleProject } from './example.js'

let state, pid, nid, view='tree', tab='timeline', onlyMain=false
let writing=false, timer, submitEditor=null, removeRecord=null
const modal=$('#dialog'), pop=$('#pop')
const project=()=>state.projects.find(p=>p.id===pid)
const node=()=>project()?.nodes.find(n=>n.id===nid)
const draftKey=()=>`nodeflow.draft.${pid}.${nid}`
function draft() {
  return JSON.parse(localStorage.getItem(draftKey()) || 'null')||{type:'记录',text:''}
}
function toast(text,fail=false) {
  clearTimeout(timer)
  const root=$('#notice')
  root.innerHTML=icon(fail?'CircleAlert':'CircleCheck',17)+e(text)
  ;(modal.open?modal:document.body).append(root)
  root.className=fail?'visible fail':'visible'
  timer=setTimeout(()=>{root.className=''},fail?5500:2450)
}

async function request(path,options={}) {
  const response=await fetch(path,options)
  const data=await response.json()
  if(!response.ok) throw new Error(data.error||'读取失败，请检查本地服务')
  return data
}

// Always compose an edit on a copy. A failed write leaves the current view and form intact.
async function save(change,message='已保存') {
  if(writing) return
  const copy=structuredClone(state)
  const p=copy.projects.find(i=>i.id===pid)
  const n=p?.nodes.find(i=>i.id===nid)
  if(p) p.updatedAt=now()
  const after=change(p,n,copy)
  writing=true
  document.body.classList.add('saving')
  try {
    const result=await request('/api/state',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(copy)})
    state={revision:result.revision,projects:result.projects}
    closeModal()
    if(typeof after==='function') after()
    render()
    toast(result.warning||message,!!result.warning)
  } finally {
    writing=false
    document.body.classList.remove('saving')
  }
}
function chooseProject(id,item) {
  pid=id
  const p=project()
  nid=p?.nodes.find(n=>n.id===item)?.id || p?.mainId
  view='tree'
  onlyMain=false
  tab='timeline'
  document.body.classList.remove('show-panel')
}
function select(id,next='timeline',locate=false) {
  if(!project().nodes.some(n=>n.id===id)) return
  if(onlyMain&&!mainPath(project()).has(id)) onlyMain=false
  nid=id
  tab=next
  document.body.classList.add('show-panel')
  render()
  if(locate && view==='tree') focus(id)
}
function render() {
  const p=project(), n=node()
  localStorage.setItem('nodeflow.last',JSON.stringify({pid,nid}))
  document.title=p?`${p.title} · NodeFlow`:'NodeFlow'
  document.body.classList.toggle('blank',!p)
  $('#topbar').innerHTML=`<div class="brand"><img src="./mark.svg" width="33" height="33" alt="">NodeFlow</div>
    <span class="divider"></span>
    <button class="project-select" data-action="projects" aria-label="切换项目">
      ${icon('Folder',18)}<span>${e(p?.title||'我的项目')}</span>${icon('ChevronDown',15)}
    </button>${p?.sample?'<span class="sample">示例</span>':''}
    <span class="spacer"></span>
    ${p?`<button class="search" data-action="search" aria-label="搜索节点">${icon('Search',16)}<span>搜索节点</span><kbd>Ctrl K</kbd></button>
      <button class="saved" data-action="sync" title="已保存到本机，点击检查其他窗口或命令行的更新">${icon('HardDrive',17)}本地已保存</button>
      ${tool('actions','Ellipsis','项目操作')}
      ${button('branch','Plus','新建节点','btn primary')}`:button('new-project','Plus','新建项目','btn primary')}`
  if(!p) {
    $('#tools').innerHTML=$('#navigator').innerHTML=$('#inspector').innerHTML=''
    $('#canvas').className='welcome'
    $('#canvas').innerHTML=`<div>${icon('Network',44)}<h1>开始一项研究</h1>
       <p>从一个想弄清楚的问题开始，逐步记录每一次实验。</p>
       ${button('new-project','Plus','新建项目','btn primary')} ${button('example','','查看示例')}</div>`
    return
  }
  drawTree(p,nid,view,onlyMain)
  $('#inspector').innerHTML=inspect(p,n,tab,draft())
}

function menu(target,content) {
  pop.innerHTML=content
  pop.className='shown'
  const rect=target.getBoundingClientRect()
  const x=rect.left+Math.min(0,rect.width-pop.offsetWidth)
  pop.style.left=Math.max(9,Math.min(innerWidth-pop.offsetWidth-9,target.dataset.action==='projects'?rect.left:x))+'px'
  pop.style.top=(rect.bottom+8+pop.offsetHeight<innerHeight ? rect.bottom+6 : Math.max(8,rect.top-pop.offsetHeight-7))+'px'
}
function closeMenu() {
  pop.className=''
  pop.innerHTML=''
}
const item=(action,name,label,id,checked=false,css='')=>
  `<button data-action="${action}" ${id?attrs(id):''} class="${css}">${icon(name,16)}<span>${e(label)}</span>${checked?icon('Check',16):''}</button>`

function closeModal() {
  if(modal.open) modal.close()
  if($('#notice').parentNode===modal) document.body.append($('#notice'))
  modal.innerHTML=''
  submitEditor=null
  removeRecord=null
}
function dialog(title,fields,submit='',handler=null,opts={}) {
  closeModal()
  modal.className=opts.size||''
  modal.innerHTML=forms.modalFrame(title,fields,submit,opts.remove?button('remove-record','Trash2','删除','btn danger text-btn'):'')
  submitEditor=handler
  removeRecord=opts.remove
  modal.showModal()
  modal.querySelector('[autofocus]')?.focus()
}
function confirmAction(title,message,label,runner) {
  dialog(title,`<p class="confirm-message">${e(message)}</p>`,label,runner,{size:'narrow'})
}
function projectEditor(edit) {
  const value=edit?project():undefined
  const initial=forms.projectFields(value)
  dialog(edit?'项目设置':'新建项目',initial,edit?'保存设置':'创建项目',data=>{
    const title=data.title,question=data.question
    const review={human:!!data.human,agents:Number(data.agents)}
    if(!review.human&&!review.agents) throw Error('请保留至少一项评审要求')
    if(!title) throw Error('请填写项目名称')
    return save((p,n,db)=>{
      if(edit) {
        const root=p.nodes.find(r=>!r.parent)
        if(root.goal===p.question) root.goal=question
        Object.assign(p,{title,question,review})
      } else {
        const id=uid(), createdAt=now()
        const root={id:'N000',kind:'立项',title:'立项研究',goal:question,parent:null,method:'',conclusion:'',next:'',reason:'',
          status:'进行中',repeat:'允许并行',createdAt,updatedAt:createdAt,events:[],runs:[],materials:[]}
        db.projects.unshift({id,title,question,review,mainId:root.id,nodes:[root],proposals:[],createdAt,updatedAt:createdAt})
        if(p) p.updatedAt=project().updatedAt
        return ()=>{chooseProject(id);document.body.classList.add('show-panel')}
      }
    },edit?'设置已保存':'项目已创建')
  })
}

function event(type,text,author='我') {
  return {id:uid(),time:now(),type,text,author}
}
function updateStatus(n,status) {
  if(n.status===status) return
  n.events.push(event('状态',`节点状态由「${n.status}」改为「${status}」`))
  n.status=status
}
function editNode() {
  dialog('编辑节点',forms.editFields(node()),'保存更改',data=>{
    if(!data.title) throw Error('请填写节点名称')
    return save((p,n)=>{
      updateStatus(n,data.status)
      if(data.conclusion&&n.conclusion!==data.conclusion) n.events.push(event('结论',data.conclusion))
      Object.assign(n,data,{updatedAt:now()})
    })
  })
}
function changeNode(change,message) {
  return save((p,n)=>{
    n.updatedAt=now()
    change(n,p)
  },message)
}
function workId(row) {return row.role==='human'?'human':'agent:'+row.author.toLowerCase()}
function approved(q) {
  const human=q.reviews.some(r=>r.role==='human')
  return q.reviews.length>0 && q.reviews.every(r=>r.decision==='同意') &&
    (!q.review.human||human) && q.reviews.filter(r=>r.role==='agent').length>=q.review.agents
}
function applyProposal(p,q) {
  p.proposals=p.proposals.filter(r=>r.id!==q.id)
  if(!approved(q)) {
    p.proposals.push(q)
    return
  }
  const {parent,title,kind,goal,reason,status}=q
  const id=sequence([...p.nodes,{id:'N'+(p.nodeCounter||0)}],'N',3)
  p.nodeCounter=Number(id.slice(1))
  const text=`从 ${parent} 分叉。${reason || goal || title}`
  p.nodes.push({id,parent,title,kind,goal,reason,status,method:'',conclusion:'',next:'',repeat:'禁止重复',createdAt:now(),updatedAt:now(),
    approvals:q.reviews,proposal:q,events:[event('分叉',text)],runs:[],materials:[]})
  if(q.main) p.mainId=id
  return ()=>{
    nid=id
    tab='timeline'
    onlyMain=onlyMain&&q.main
    document.body.classList.add('show-panel')
  }
}
function branch(parent) {
  const review=project().review
  dialog('新建节点',forms.newBranch(project(),parent),'提交评审',data=>{
    if(!data.title) throw Error('请填写节点名称')
    const {title,kind,goal,reason,status,parent}=data
    const q={id:uid(),title,kind,goal,reason,status,parent,main:!!data.main,review,createdAt:now(),reviews:[]}
    if(data.approve) q.reviews.push({role:'human',author:'我',decision:'同意',text:'',time:now()})
    return save(p=>applyProposal(p,q),approved(q)?'已批准并创建节点':'分支提案已保存，可在待评审中查看')
  })
  const check=$('[name=approve]')
  if(check) check.onchange=()=>{$('#submit').textContent=check.checked&&!review.agents?'批准并创建':'提交评审'}
}
function proposals() {
  const qs=project().proposals
  dialog('待评审的分支',qs.length ? qs.map(q=>`<button type="button" class="choice" data-action="review" ${attrs(q.id)}>
    ${symbol(kinds[q.kind])}<span><b>${e(q.title)}</b><small>源自 ${e(q.parent)} · 已收到 ${q.reviews.length} 份意见</small></span>${icon('ChevronRight')}</button>`).join(''):empty('ListChecks','没有待评审的分支'))
}
function reviewProposal(id) {
  const q=project().proposals.find(row=>row.id===id)
  dialog('登记分支评审',forms.reviewFields(q),'提交意见',data=>{
    if(data.role==='human') data.author='我'
    if(!data.author) throw Error('请填写 Agent 名称')
    data.time=now()
    const previous=q.reviews.find(r=>workId(r)===workId(data))
    const next={...q,reviews:[...q.reviews.filter(r=>r!==previous),data],history:[...(q.history||[]),...(previous?[previous]:[])]}
    return save(p=>applyProposal(p,next),approved(next)?'评审通过，已创建节点':'已登记意见，尚未满足推进条件')
  },{remove:()=>confirmAction('撤回提案','撤回后不再参与评审，会在父节点中留下一条记录。','撤回提案',()=>save(p=>{
    p.proposals=p.proposals.filter(q=>q.id!==id)
    const n=p.nodes.find(n=>n.id===q.parent)
    n.events.push({...event('评审',`已撤回分支提案「${q.title}」`),proposal:q})
    n.updatedAt=now()
  },'已撤回提案'))})
  $('#editor [data-action="remove-record"]').textContent='撤回提案'
  const role=$('[name=role]')
  const toggle=()=>{$('[name=author]').disabled=role.value==='human'}
  role.onchange=toggle
  toggle()
}

function recordEditor(kind,id) {
  const [key,label,make]={
    event:['events','记录',forms.eventFields],run:['runs','运行',forms.runFields],material:['materials','材料',forms.materialFields]
  }[kind]
  const row=node()[key].find(r=>r.id===id)
  const remove=row?()=>confirmAction('删除'+label,'确认从此节点移除这条'+label+'吗？历史版本中的记录会保留。','确认删除',
    ()=>changeNode(n=>{
      if(kind==='run') n.runCounter=Math.max(n.runCounter||0,Number(id.slice(1)))
      n[key]=n[key].filter(r=>r.id!==id)
    },'记录已移除')):null
  dialog((row?'编辑':kind==='run'?'登记':'添加')+label,make(row||{}),'保存'+label,async (data,form)=>{
    const file=form.get('attachment')
    if(kind==='material') {
      if(!data.title) throw Error('请填写材料名称')
      if(file?.name) {
        if(file.size>64*1024*1024) throw Error('单个附件不能超过 64 MB，可改用本地路径')
        const upload=await request('/api/files',{method:'POST',body:file})
        Object.assign(data,{url:upload.url,filename:file.name,size:file.size})
      } else if(!row?.filename&&!data.url&&!data.note) throw Error('请添加文件，或填写路径、备注')
    }
    if(kind==='event'&&!data.text) throw Error('记录内容不能为空')
    if(kind==='run'&&!data.name) throw Error('请填写运行名称')
    if(data.time===undefined || (!row && data.time===localInput())) data.time=row?.time||now()
    else if(row&&data.time===localInput(row.time)) data.time=row.time
    else data.time=new Date(data.time).toISOString()
    return changeNode(n=>{
      if(row) {
        if(kind==='run'&&row.status!==data.status) n.events.push(event('记录',`${row.id} · ${data.name} 更新为${data.status}${data.metric?'，'+data.metric:''}`))
        Object.assign(n[key].find(r=>r.id===id),data)
      } else {
        let newId=uid()
        if(kind==='run') {
          newId=sequence([...n.runs,{id:'R'+(n.runCounter||0)}],'R',2)
          n.runCounter=Number(newId.slice(1))
        }
        n[key].push({id:newId,...data})
        if(kind==='run'&&n.status==='待开始') updateStatus(n,'进行中')
      }
    })
  },{remove})
  const file=$('[name=attachment]')
  if(file) file.onchange=()=>{
    if(!file.files.length) return
    const selected=file.files[0], title=$('#editor [name=title]')
    $('#fileHint').textContent=selected.name+' · '+Math.ceil(selected.size/1024)+' KB'
    if(!title.value) title.value=selected.name
  }
}
function search() {
  dialog('搜索节点与记录',`<div class="find-input">${icon('Search')}<input id="query" autocomplete="off" placeholder="搜索编号、名称、内容、参数…" autofocus></div><div class="matches"></div>`)
  const lookup=()=>{
    const q=$('#query').value.trim().toLowerCase()
    const matches=[]
    const has=(...values)=>values.some(a=>typeof a==='string'&&a.toLowerCase().includes(q))
    for(const p of state.projects) for(const n of p.nodes){
      const found=has(n.id,n.title,n.goal,n.kind,n.method,n.conclusion,n.next,n.status,p.title) ? 'summary':
        n.events.some(it=>has(it.text,it.author))?'timeline':
        n.runs.some(it=>has(...Object.values(it)))?'runs':
        n.materials.some(it=>has(...Object.values(it)))?'materials':''
      if(found) matches.push(`<button type="button" class="choice" data-action="match" data-project="${e(p.id)}" data-tab="${q?found:'timeline'}" ${attrs(n.id)}>
        ${symbol(kinds[n.kind])}<span><b>${e(n.title)}</b>
        <small>${e(p.title)} · ${e(n.id)} · ${{summary:'摘要',timeline:'记录',runs:'运行',materials:'材料'}[found]}</small></span>${badge(n.status)}</button>`)
    }
    $('.matches').innerHTML=matches.join('')||empty('Search','没有匹配的节点')
  }
  $('#query').oninput=lookup
  lookup()
}
async function versions() {
  const {versions}=await request('/api/history')
  dialog('工作区历史',`<p class="tip">当前版本 V${state.revision}。最近 30 份历史快照保存在本机，选择版本后可将其中的项目恢复为副本。</p>
    <div>${versions.map(v=>`<button type="button" class="choice" data-action="version" ${attrs(v.revision)}>${icon('History')}
      <span><b>V${v.revision}</b><small>${day(v.time)} ${clock(v.time)}</small></span>${icon('ChevronRight')}</button>`).join('')||empty('History','暂无历史快照')}</div>`)
}
async function snapshot(id) {
  const old=await request('/api/history/'+encodeURIComponent(id))
  if(!old.projects.length) return dialog('V'+id,empty('Folder','此版本中没有项目'))
  const preview=old.projects.map(p=>`<div class="preview"><strong>${e(p.title)}</strong> · ${p.nodes.length} 个节点
    <p>${e(p.question)}</p>
    ${p.nodes.map(n=>`<div>${e(n.id)} · ${e(n.title)} · ${e(n.status)}<small>${e(n.conclusion)}</small></div>`).join('')}</div>`).join('')
  dialog('版本 V'+id,forms.dropdown('source','要恢复的项目',old.projects.map(p=>[p.id,p.title]),pid)+
    `<p class="tip">生成独立副本，不会覆盖现有记录。运行状态来自旧版，仅供核对。</p>${preview}`,'恢复为副本',data=>
    save((p,n,db)=>{
      const copy=old.projects.find(q=>q.id===data.source)
      copy.id=uid()
      copy.title=copy.title+' · V'+id+' 副本'
      copy.updatedAt=now()
      copy.nodes.find(r=>!r.parent).events.push(event('记录','从版本 V'+id+' 恢复副本。请核对旧实验状态和后续发现。'))
      db.projects.unshift(copy)
      return ()=>chooseProject(copy.id)
    },'已恢复为副本'))
}

function openProjects(el) {
  menu(el,`<div class="menu-label">我的项目</div>${state.projects.map(p=>item('choose','Folder',p.title+(p.sample?' · 示例':''),p.id,p.id===pid)).join('')}
    <hr>${item('new-project','FolderPlus','新建项目')}${item('history','History','工作区历史')}
    ${item('quit','Square','停止本地服务')}`)
}
function projectMenu(el) {
  const p=project()
  menu(el,`${item('settings','Settings','项目设置')+item('proposals','ListChecks','分支评审 · '+p.proposals.length)+item('history','History','版本历史')}
    <a href="/api/export?id=${encodeURIComponent(pid)}" download="${e(p.title)}.md">${icon('Download',16)}导出 Markdown</a>
    <hr>${item('delete-project','Trash2',p.sample?'移除示例项目':'删除项目',null,false,'danger')}`)
}
function deleteProject() {
  confirmAction('移除项目',`确认移除「${project().title}」及其 ${project().nodes.length} 个节点？近期历史中仍保留副本。`,
    '确认移除',()=>save((p,n,db)=>{
      db.projects=db.projects.filter(q=>q.id!==pid)
      return ()=>chooseProject(db.projects[0]?.id)
    },'已从工作区移除'))
}
function removeLeaf() {
  const source=node()
  if(!source.parent || project().nodes.some(n=>n.parent===nid) || project().proposals.some(q=>q.parent===nid)) {
    throw Error('只能移除没有子节点和待评审提案的非根节点')
  }
  if(source.runs.some(r=>r.status==='运行中')) throw Error('有运行中的实验，请先核对运行状态')
  confirmAction('移除末端节点',`确认从当前树移除「${source.title}」及关联记录？仍可在近期历史中查看。保留失败研究时，建议改用“已终止”状态。`,'确认移除',()=>save(p=>{
    p.nodeCounter=Math.max(p.nodeCounter||0,Number(source.id.slice(1)))
    p.nodes=p.nodes.filter(n=>n.id!==source.id)
    if(p.mainId===source.id) p.mainId=source.parent
    const parent=p.nodes.find(n=>n.id===source.parent)
    parent.events.push(event('记录',`移除了末端节点 ${source.id} · ${source.title}`))
    parent.updatedAt=now()
    return ()=>{nid=source.parent;tab='timeline'}
  },'已移除节点'))
}
function quit() {
  confirmAction('停止本地服务','所有窗口将停止同步。已保存的记录保留在本机，双击“启动 NodeFlow.cmd”可重新打开。','停止服务',async()=>{
    await request('/api/stop',{method:'POST',headers:{'X-NodeFlow':'stop'}})
    state=null
    closeModal()
    document.body.className='blank'
    $('#topbar').innerHTML='<div class="brand"><img src="./mark.svg" width="33" alt="">NodeFlow</div>'
    $('#tools').innerHTML=$('#navigator').innerHTML=$('#inspector').innerHTML=''
    $('#canvas').className='welcome'
    $('#canvas').innerHTML=empty('HardDrive','本地服务已停止','双击“启动 NodeFlow.cmd”重新打开。')
  })
}
function recordInline() {
  const {type,text}=draft(), key=draftKey()
  if(!text.trim()) return
  return save((p,n)=>{
    n.events.push(event(type,text.trim()))
    n.updatedAt=now()
    return ()=>localStorage.removeItem(key)
  },'已添加记录')
}
function setKind(id) {
  localStorage.setItem(draftKey(),JSON.stringify({...draft(),type:id}))
  $('.note-kind').innerHTML=icon(notes[id][0],15)+id+icon('ChevronDown',13)
  $('#composer textarea').focus()
}

const actions={
  quit,'remove-node':removeLeaf,
  sync:()=>sync(true),
  projects:openProjects,actions:projectMenu,search,history:versions,
  version:(_,id)=>snapshot(id),
  choose:(_,id)=>{chooseProject(id);render()},
  'new-project':()=>projectEditor(false),settings:()=>projectEditor(true),'delete-project':deleteProject,
  example:()=>save((p,n,db)=>{
    db.projects.push(exampleProject())
    return ()=>chooseProject('example')
  }),
  close:closeModal, back:()=>document.body.classList.remove('show-panel'),
  select:(_,id)=>select(id),tab:(_,id)=>select(nid,id),
  match:(el,id)=>{
    closeModal()
    if(el.dataset.project!==pid) chooseProject(el.dataset.project)
    select(id,el.dataset.tab,true)
  },
  tree:()=>{view='tree';render()},list:()=>{view='list';render()},
  'main-only':()=>{
    onlyMain=!onlyMain
    if(onlyMain&&!mainPath(project()).has(nid)) nid=project().mainId
    render()
  },
  fit,focus:()=>focus(nid),actual,'zoom-in':()=>scale(1.15),'zoom-out':()=>scale(1/1.15),
  edit:editNode,branch:()=>branch(nid),'add-child':(_,id)=>branch(id),proposals,
  review:(_,id)=>reviewProposal(id),
  status:el=>menu(el,statuses.map(s=>item('set-status','CircleDot',s,s,node().status===s)).join('')),
  'set-status':(_,id)=>changeNode(n=>updateStatus(n,id)),
  'node-actions':el=>menu(el,item('branch','GitBranch','新建子节点')+item('main','Flag',project().mainId===nid?'当前主线终点':'设为主线终点')+
    item('run','Play','登记运行')+item('material','Paperclip','添加材料')+item('proposals','ListChecks','分支评审')+
    (node().parent&&!project().nodes.some(n=>n.parent===nid)?'<hr>'+item('remove-node','Trash2','移除末端节点',null,false,'danger'):'')),
  main:()=>project().mainId!==nid&&changeNode((n,p)=>{
    n.events.push(event('记录',`主线终点从 ${p.mainId} 切换至 ${n.id}`))
    p.mainId=n.id
  },'已调整主线'),
  'note-kind':el=>menu(el,Object.entries(notes).map(([name,[glyph]])=>item('set-kind',glyph,name,name,draft().type===name)).join('')),
  'set-kind':(_,id)=>setKind(id),
  material:(_,id)=>recordEditor('material',id),run:(_,id)=>recordEditor('run',id),
  event:(_,id)=>recordEditor('event',id),'remove-record':()=>removeRecord?.(),
  'copy-path':async (_,id)=>{
    await navigator.clipboard.writeText(node().materials.find(v=>v.id===id).url)
    toast('已复制路径')
  },
  compare:()=>dialog('运行对比',forms.comparison(node()),'',null,{size:'wide'})
}
function report(error) {
  console.error(error)
  toast(error.message||'未能完成操作，请检查本地服务',true)
}
document.addEventListener('click',async event=>{
  const el=event.target.closest('[data-action]')
  const same=pop.anchor===el && pop.className==='shown'
  closeMenu()
  pop.anchor=null
  if(!el||same||writing) return
  try {
    await actions[el.dataset.action]?.(el,el.dataset.id)
    if(pop.className==='shown') pop.anchor=el
  } catch(error) { report(error) }
})
document.addEventListener('input',event=>{
  if(event.target.matches('#composer textarea')){
    const text=event.target.value
    localStorage.setItem(draftKey(),JSON.stringify({...draft(),text}))
    $('.send').disabled=!text.trim()
  }
})
document.addEventListener('submit',async event=>{
  event.preventDefault()
  if(writing) return
  const form=event.target
  const submit=form.querySelector('button:not([type])')
  try {
    if(form.id==='composer') return await recordInline()
    if(!submitEditor) return
    const raw=new FormData(form)
    const fields=Object.fromEntries([...raw.entries()].filter(([,v])=>typeof v==='string').map(([k,v])=>[k,v.trim()]))
    if(submit) submit.disabled=true
    await submitEditor(fields,raw)
  } catch(error){ report(error) }
  finally { if(submit) submit.disabled=false }
})
modal.addEventListener('cancel',event=>{event.preventDefault();if(!writing)closeModal()})
document.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&pop.className) closeMenu()
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'&&state&&project()&&!modal.open) {
    event.preventDefault()
    closeMenu()
    search()
  }
  if(event.key==='Enter'&&event.target.id==='query') {
    event.preventDefault()
    $('.matches button')?.click()
  }
  if((event.ctrlKey||event.metaKey)&&event.key==='Enter'&&event.target.form) {
    event.preventDefault()
    event.target.form.requestSubmit()
  }
})
window.addEventListener('resize',closeMenu)
// Bring in notes from other windows and the CLI, without interrupting a form.
async function sync(manual=false) {
  if(!state || writing || modal.open) return
  const next=await request('/api/state')
  if(writing || modal.open) return
  if(next.revision<=state.revision) {
    if(manual) toast('已是本地最新版本')
    return
  }
  const input=$('#composer textarea')
  const editing=input&&document.activeElement===input
  const cursor=editing&&input.selectionStart
  const previousKey=draftKey()
  state=next
  if(!project()) chooseProject(state.projects[0]?.id)
  if(!node()) nid=project()?.mainId
  if(onlyMain && project() && !mainPath(project()).has(nid)) onlyMain=false
  closeMenu()
  render()
  const current=$('#composer textarea')
  if(editing && current && previousKey===draftKey()) {
    current.focus()
    current.setSelectionRange(cursor,cursor)
  }
  toast('已同步本地更新')
}
window.addEventListener('focus',()=>sync().catch(report))
async function start() {
  state=await request('/api/state')
  if(!state.revision&&!state.projects.length) {
    try {
      state=await request('/api/state',{method:'PUT',body:JSON.stringify({revision:0,projects:[exampleProject()]})})
    } catch(error) {
      state=await request('/api/state')
      if(!state.revision) throw error
    }
  }
  const last=JSON.parse(localStorage.getItem('nodeflow.last') || '{}')
  chooseProject(state.projects.find(p=>p.id===last.pid)?.id||state.projects[0]?.id,last.nid)
  render()
}
start().catch(err=>{
  $('#canvas').innerHTML=empty('CircleAlert','无法打开工作区',err.message)+button('reload','RefreshCw','重新加载')
  actions.reload=()=>location.reload()
  report(err)
})
