import { $, icon, escape as e, button, tool, attrs, badge, notes, kinds, symbol, mainPath,
  uid, now, sequence, day, clock, statuses, localInput, isImageAttachment } from './ui.js'
import { drawTree, clearTree, scale, fit, actual, focus } from './tree.js'
import { library, projectLabel } from './library.js'
import { appendComment, verificationFields, newRunId } from './feedback.js'
import { inspect, empty, fileAccess, fields, valueOfField } from './panel.js'
import * as forms from './forms.js'
import { exampleProject } from './example.js'
import { summaryOf, setField, isFrozen, canBranch, referencedBy, moveChapter, messages, sources, nextNote, runTemplate, sameSource, excerpt } from './node-data.js'
import { readConversations } from './conversations.js'
import { nodeHistory, versionPreview } from './versions.js'
import { showFiles, copyLocation } from './node-files.js'

let state, pid, nid, view='tree', tab='summary', reading=false, onlyMain=false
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
  if(!response.ok) throw Object.assign(new Error(data.error||'读取失败，请检查本地服务'),{status:response.status})
  return data
}

// Always compose an edit on a copy. A failed write leaves the current view and form intact.
async function save(change,message='已保存',{touchProject=true}={}) {
  if(writing) return
  const copy=structuredClone(state)
  const p=copy.projects.find(i=>i.id===pid)
  const n=p?.nodes.find(i=>i.id===nid)
  if(p&&touchProject) p.updatedAt=now()
  const after=change(p,n,copy)
  if(n && n.updatedAt!==node()?.updatedAt) n._edit??={author:'我'}
  writing=true
  document.body.classList.add('saving')
  try {
    const result=await request('/api/state',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(copy)})
    state={revision:result.revision,projects:result.projects}
    closeModal()
    if(typeof after==='function') after()
    render()
    if(result.warning||message) toast(result.warning||message,!!result.warning)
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
  tab='summary'
  reading=false
  document.body.classList.remove('show-panel','library-open','feedback-open')
}
function select(id,next,locate=false) {
  if(!project().nodes.some(n=>n.id===id)) return
  if(onlyMain&&!mainPath(project()).has(id)) onlyMain=false
  if(nid!==id) document.body.classList.remove('feedback-open')
  document.body.classList.remove('library-open')
  nid=id
  tab=next||'summary'
  reading=true
  document.body.classList.add('show-panel')
  render()
  if(locate && view==='tree') focus(id)
}
function render() {
  const p=project(), n=node()
  const route=new URLSearchParams()
  if(p) route.set('project',p.id)
  if(n&&reading) route.set('node',nid)
  history.replaceState(null,'',location.pathname+(p?'#'+route:''))
  const shelf=$('#library')
  const previousScroll=$('.nav-scroll')?.scrollTop||0
  shelf.innerHTML=library(state.projects,pid,nid)
  $('.nav-scroll').scrollTop=previousScroll
  $('.nav-node[aria-current]')?.scrollIntoView({block:'nearest'})
  document.body.classList.toggle('home',!p)
  document.title=p?`${p.title} · NodeFlow`:'NodeFlow'
  document.body.classList.toggle('blank',!n)
  document.body.classList.toggle('reading',!!n&&reading)
  $('#topbar').innerHTML=`${tool('show-library','Folder','项目列表')}
    <button class="brand" data-action="home"><img src="./mark.svg" width="22" height="22" alt="">NodeFlow</button>
    ${p?`<span class="divider"></span>
    <button class="project-select" data-action="return-tree" aria-label="查看探索树">
      ${icon('Network',17)}<span>${e(p.title)}</span>
    </button>${p.sample?'<span class="sample">示例</span>':''}`:''}
    <span class="spacer"></span>
    ${p?`<button class="search" data-action="search" aria-label="搜索节点">${icon('Search',16)}<span>搜索节点</span><kbd>Ctrl K</kbd></button>
      <button class="saved" data-action="sync" title="已保存到本机，点击检查其他窗口或命令行的更新">${icon('HardDrive',17)}本地已保存</button>
      ${tool('actions','Ellipsis','项目操作')}
      ${n&&!reading&&canBranch(n)?button('branch','GitBranch','延伸探索','btn primary'):''}`:''}`
  const panel=$('#inspector')
  const page=JSON.stringify([pid,nid,reading,tab])
  const scroll=panel.dataset.page===page?$('#details')?.scrollTop:0
  const feedScroll=panel.dataset.node===draftKey()?$('#thread')?.scrollTop:undefined
  panel.dataset.page=page
  panel.dataset.node=draftKey()
  if(!n) {
    clearTree()
    $('#inspector').innerHTML=''
    $('#canvas').innerHTML=p?`<div class="empty-project">
       <h1>还没有节点</h1>
       <p class="tip">新建首个研究节点，或复制项目入口给 Agent 开始探索。</p>
       <div class="empty-actions">${button('create-root','Plus','新建节点','btn primary')}
       ${button('copy-project-agent','Copy','复制项目给 Agent','btn')}</div></div>`:
      ''
    return
  }
  if(reading) clearTree()
  else drawTree(p,nid,view,onlyMain)
  panel.innerHTML=inspect(p,n,tab,draft(),reading,commentDraft())
  if($('#nodeFiles')) loadFiles(n)
  $('#details').scrollTop=scroll||0
  const thread=$('#thread')
  if(thread) thread.scrollTop=feedScroll??thread.scrollHeight
}

// An older response must never populate a different node's file list.
const fileCache=new WeakMap()
const nodeFiles=(projectId,nodeId)=>request('/api/node-path?'+new URLSearchParams({project:projectId,node:nodeId}))
const projectFiles=projectId=>request('/api/project-path?'+new URLSearchParams({project:projectId}))
async function loadFiles(n,refresh=false) {
  const container=$('#nodeFiles')
  if(!container) return
  try {
    if(refresh || !fileCache.has(n)) {
      fileCache.set(n,nodeFiles(pid,n.id))
    }
    const files=await fileCache.get(n)
    if(container.isConnected) showFiles(container,files,tab==='files')
  } catch(error) {
    fileCache.delete(n)
    if(container.isConnected) container.innerHTML=`<div class="file-error">${e(error.message)} ${button('refresh-files','RefreshCw','重试','btn compact')}</div>`
  }
}
async function copyAgentText(text,pathOnly=false,scope='node') {
  try {
    await navigator.clipboard.writeText(text)
    closeModal()
    const target=scope==='project'?'项目':'节点'
    toast(pathOnly?`已复制${target} README.md 路径`:`已复制${target}地址和说明，可粘贴到 Agent 对话`)
  } catch {
    previewAgentText(text,pathOnly,true,scope)
  }
}
function previewAgentText(text,pathOnly=false,manual=false,scope='node') {
  const target=scope==='project'?'项目':'节点'
  const content=`<textarea readonly aria-label="复制内容" rows="${pathOnly?3:10}">${e(text)}</textarea>`
  dialog(pathOnly?`${target}路径`:`复制${scope==='project'?'项目':''}给 Agent`,content+(manual?'<p class="tip">已选中内容，请按 Ctrl+C 复制。</p>':''),
    manual?'完成':'复制',()=>manual?closeModal():copyAgentText(text,pathOnly,scope),{size:'writing-note'})
  if(manual) $('#editor textarea').select()
}
async function handoff(mode) {
  // Read again at copy time in case a collaborator just updated the node.
  const projectId=pid,nodeId=nid
  const info=await nodeFiles(projectId,nodeId)
  if(pid!==projectId||nid!==nodeId||modal.open) return
  const pathOnly=mode==='path'
  const text=pathOnly?info.files.find(f=>f.kind==='readme')?.path:info.handoff
  if(!text) throw Error('未找到交接说明，请检查本机服务版本')
  if(mode==='preview') return previewAgentText(text)
  return copyAgentText(text,pathOnly)
}
async function handoffProject(mode) {
  const projectId=pid
  if(!projectId) return
  const info=await projectFiles(projectId)
  if(pid!==projectId||modal.open) return
  const pathOnly=mode==='path'
  const text=pathOnly?info.readmePath:info.handoff
  if(!text) throw Error('未找到项目交接说明，请检查本机服务版本')
  if(mode==='preview') return previewAgentText(text,false,false,'project')
  return copyAgentText(text,pathOnly,'project')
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
    const title=data.title,question=edit?(data.question??value.question):''
    const review=edit?{human:!!data.human,agents:Number(data.agents)}:{human:false,agents:0}
    if(edit&&(!Number.isInteger(review.agents)||review.agents<0)) throw Error('Agent 评审数应为非负整数')
    if(!title) throw Error('请填写项目名称')
    return save((p,n,db)=>{
      if(edit) {
        Object.assign(p,{title,question,review})
      } else {
        const id=uid(), createdAt=now()
        db.projects.unshift({id,title,question,review,mainId:null,nodes:[],proposals:[],createdAt,updatedAt:createdAt})
        if(p) p.updatedAt=project().updatedAt
        return ()=>chooseProject(id)
      }
    },edit?'设置已保存':'项目已创建')
  })
}

function createRoot() {
  if(!project() || project().nodes.length) return
  dialog('新建节点',forms.newNode({goal:project().question}),'创建节点',({title,goal})=>{
    if(!title) throw Error('请填写节点名称')
    return save(p=>{
      const createdAt=now()
      const root={id:'N000',kind:'探索',title,goal,_edit:{author:'我'},parent:null,method:'',summary:'',conclusion:'',next:'',comments:[],reason:'',
        status:'进行中',repeat:'允许并行',createdAt,updatedAt:createdAt,events:[],runs:[],materials:[]}
      p.nodes.push(root)
      p.mainId=root.id
      return ()=>{
        nid=root.id
        tab='summary'
        reading=true
      }
    },'已创建节点')
  })
}
async function importEntries(raw,offset=0) {
  const editor=$('#editor')
  const entries=await readConversations(raw,offset)
  if(!editor?.isConnected) throw Error('已取消导入')
  return entries
}
function archiveConversation() {
  dialog('归档对话',forms.conversationFields(),'归档对话',async (_,raw)=>{
    const entries=await importEntries(raw,node().conversations?.length||0)
    if(!entries.length) throw Error('请粘贴对话或选择文件')
    await changeNode(n=>{
      n.conversations??=[]
      n.conversations.push(...entries)
    },`已归档 ${entries.length} 场对话`)
  },{size:'writing-note'})
  $('#editor textarea').focus()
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
      if(data.status) updateStatus(n,data.status)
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
function versionFields() {
  return '<div class="pair">'+forms.field('author','署名','我','','required maxlength="120"')+
    forms.field('reason','修改说明（可选）','','','maxlength="240"')+'</div>'
}
function editInfo({author,reason}) {
  if(!author) throw Error('请填写署名')
  return {author,reason}
}
function editField(key) {
  const label=fields[key], old=valueOfField(node(),key)
  dialog('编辑'+label,forms.area(key,label,old,'',key==='method'?12:6)+versionFields(),'保存',data=>
    changeNode(n=>{
      n._edit=editInfo(data)
      setField(n,key,data[key])
    }),{size:'writing-note'})
  $('#editor textarea').focus()
}
function updateResearch() {
  const n=node()
  const original={summary:summaryOf(n)}
  for(const key in fields) original[key]=valueOfField(n,key)||''
  const editors=Object.entries(original).map(([key,text])=>
    forms.area(key,fields[key]||'摘要',text,'',key==='method'?6:key==='summary'?3:2)).join('')
  const review=original.summary.trim()?forms.tick('reviewed','已核对，沿用原摘要'):''
  dialog('更新研究',versionFields()+editors+review,'保存新版本',(data,raw)=>{
    const changed=Object.keys(original).filter(key=>raw.get(key)!==original[key].replace(/\r\n?/g,'\n'))
    if(!changed.length && !(data.reviewed&&n.summaryStale)) throw Error('正文没有变化')
    return changeNode(item=>{
      item._edit={...editInfo(data),summaryReviewed:!!data.reviewed}
      for(const key of changed) setField(item,key,raw.get(key))
    },'研究已更新')
  },{size:'writing-note'})
  if(review) {
    const {summary,reviewed}=$('#editor').elements
    summary.oninput=()=>{
      reviewed.disabled=summary.value!==summary.defaultValue
      if(reviewed.disabled) reviewed.checked=false
    }
  }
}
function showNodeVersion(number) {
  const n=node(), latest=nodeHistory(n).length
  const preview=versionPreview(n,number)
  dialog('版本 V'+number+(number===latest?' · 当前':''),preview,number<latest?'恢复此版本':'',()=>{
    dialog('恢复到 V'+number+'？',
      '<p class="confirm-message">标题、正文、章节和引用会恢复到这一版，并保存为 V'+(latest+1)+'。运行、材料、评论、复验、对话和子节点都会保留。</p>'+
      versionFields(),'确认恢复',data=>save((p,item)=>{
        item._edit={...editInfo(data),restore:number}
        item.updatedAt=now()
        return ()=>{tab='summary'}
      },'已恢复为新版本，请核对摘要'))
  },{size:'writing-note'})
}
function citationPicker(item) {
  const all=sources(node())
  if(!all.length) return ''
  return `<details class="citation-picker"><summary>关联原始记录 · ${item.refs?.length||0}</summary><div>
    ${all.map((ref,index)=>`<label class="tick"><input type="checkbox" name="cite" value="${index}" ${item.refs?.some(r=>sameSource(r,ref))?'checked':''}>
      ${icon(ref.icon,15)}<span>${e(excerpt(ref.label,78))}</span></label>`).join('')}</div></details>`
}
function picked(form) {
  const all=sources(node())
  return form.getAll('cite').map(i=>({kind:all[i].kind,id:all[i].id}))
}
function editSummary(review) {
  const n=node()
  const current=summaryOf(n)
  const text=review?n.discussion.draft:current
  const before=review && current?`<details><summary>对照当前摘要</summary><p class="book-text">${e(current)}</p></details>`:''
  const cited={refs:[...(n.refs||[])]}
  if(review && n.discussion.draftSource) {
    const ref={kind:'message',id:n.discussion.draftSource}
    if(!cited.refs.some(r=>sameSource(r,ref))) cited.refs.push(ref)
  }
  function clearDraft(item) {
    delete item.discussion.draft
    delete item.discussion.draftSource
  }
  const remove=review?()=>changeNode(clearDraft,'已放弃草稿，原对话仍保留'):null
  dialog(review?'审阅摘要草稿':'编辑摘要',before+forms.area('summary','摘要',text,'',6)+
    citationPicker(cited)+versionFields(),review?'采用摘要':n.summaryStale?'确认摘要':'保存摘要', (data,form)=>{
    if(review&&!data.summary) throw Error('请输入摘要，或放弃草稿')
    const refs=picked(form)
    return changeNode(item=>{
      item._edit={...editInfo(data),summaryReviewed:true}
      setField(item,'summary',data.summary)
      item.refs=refs
      if(review) clearDraft(item)
    },'摘要已保存')
  },{remove,size:'writing-note'})
  if(remove) $('#editor [data-action=remove-record]').textContent='放弃草稿'
  $('#editor textarea').focus()
}
function editSection(id) {
  const s=node().sections?.find(item=>item.id===id)||{}
  const remove=id?()=>confirmAction('移除章节','移除「'+s.title+'」后，引用的原始记录仍会保留。','移除章节',()=>
    save((p,n)=>{
      n.sections=n.sections.filter(row=>row.id!==id)
      n.updatedAt=now()
      return ()=>{tab='summary'}
    },'章节已移除')):null
  dialog(id?'编辑章节':'新建章节',forms.field('title','标题',s.title,'给这部分内容起个名字','autofocus required maxlength="140"')+
    forms.area('text','正文',s.text,'自由整理研究内容…',9)+citationPicker(s),'保存章节',(data,form)=>{
    if(!data.title) throw Error('请填写标题')
    const refs=picked(form)
    return save((p,n)=>{
      n.sections??=[]
      const chapter=n.sections.find(row=>row.id===id)||{id:uid(),createdAt:now()}
      Object.assign(chapter,{title:data.title,text:data.text,refs,updatedAt:now()})
      if(!id) n.sections.push(chapter)
      n.updatedAt=now()
      return ()=>{tab='chapter/'+chapter.id}
    },'章节已保存')
  },{remove,size:'writing-note'})
}
function showSource(kind,id) {
  const row=sources(node()).find(s=>s.kind===kind && s.id===id)?.row
  if(!row) throw Error('未找到关联记录')
  const fields={event:[['类型','type'],['记录人','author'],['内容','text']],
    conversation:[['标题','title'],['参与者或来源','author'],['简述','summary'],['文件','filename'],['原文','text']],
    comment:[['署名','author'],['评论','text'],['关联复验','runId']],
    run:[['运行','name'],['署名','author'],['复验对象','verifies'],['产出','output'],['状态','status'],['结果','metric'],['参数','params'],['代码版本','code'],['数据','data'],['环境','env'],['备注','note']],
    material:[['材料','title'],['类型','type'],['文件','filename'],['路径','url'],['说明','note']],
    paper:[['文献','title'],['出处','source'],['原文位置','locator'],['发现','finding'],['备注','notes']],
    message:[['发言人','author'],['原文','text'],['完整任务','prompt']]}[kind]
  const content=fields.filter(([,key])=>row[key]).map(([label,key])=>
    `<div><small>${label}</small><p class="book-text">${e(row[key])}</p></div>`).join('')
  const preview=kind==='material'&&isImageAttachment(row)?`<img class="material-preview" src="${e(row.url)}?inline=1" alt="${e(row.title||'')}">`:''
  dialog(kind==='conversation'?'对话原文':'原始记录'+(kind==='run'?' · '+id:''),preview+content+(kind==='material'?fileAccess(row):'')+
    (row.time?`<small>${e(day(row.time))} ${e(clock(row.time))}</small>`:''))
}
function reuseRun() {
  dialog('复用运行配置',forms.dropdown('run','从已有运行载入参数、代码版本、数据和环境',node().runs.map(r=>[r.id,r.id+' · '+r.name]),node().runs.at(-1).id),
    '打开新运行',data=>recordEditor('run',null,runTemplate(node().runs.find(row=>row.id===data.run))))
}
function workId(row) {return row.role==='human'?'human':'agent:'+row.author.toLowerCase()}
function approved(q) {
  const policy=q.review||{human:false,agents:0}
  if(!policy.human && !(policy.agents>0)) return true
  const human=q.reviews.some(r=>r.role==='human')
  return q.reviews.length>0 && q.reviews.every(r=>r.decision==='同意') &&
    (!policy.human||human) && q.reviews.filter(r=>r.role==='agent').length>=(policy.agents||0)
}
function applyProposal(p,q) {
  if(!canBranch(p.nodes.find(n=>n.id===q.parent))) throw Error('请选择已有节点')
  p.proposals=p.proposals.filter(r=>r.id!==q.id)
  if(!approved(q)) {
    p.proposals.push(q)
    return
  }
  const {conversations=[],...proposal}=q
  const {parent,title,kind,goal,reason,status}=proposal
  const id=sequence([...p.nodes,{id:'N'+(p.nodeCounter||0)}],'N',3)
  p.nodeCounter=Number(id.slice(1))
  const text=`从 ${parent} 分叉。${reason || goal || title}`
  p.nodes.push({id,parent,title,kind,goal,reason,status,method:'',summary:'',conclusion:'',next:'',comments:[],repeat:'允许复现',createdAt:now(),updatedAt:now(),
    _edit:{author:'我'},conversations,approvals:q.reviews,proposal,events:[event('分叉',text)],runs:[],materials:[]})
  if(q.main) p.mainId=id
  return ()=>{
    nid=id
    tab='summary'
    reading=true
    onlyMain=onlyMain&&q.main
    document.body.classList.add('show-panel')
  }
}
function branch(parent) {
  if(!canBranch(project().nodes.find(n=>n.id===parent))) throw Error('请选择已有节点')
  const review=project().review||{human:false,agents:0}
  const needsReview=!!(review.human||review.agents>0)
  dialog('新建节点',forms.newBranch(project(),parent),needsReview?'提交评审':'创建节点',data=>{
    if(!data.title) throw Error('请填写节点名称')
    const {title,kind,goal,reason,status,parent}=data
    const q={id:uid(),title,kind,goal,reason,status,parent,main:!!data.main,review,createdAt:now(),reviews:[]}
    if(needsReview&&data.approve) q.reviews.push({role:'human',author:'我',decision:'同意',text:'',time:now()})
    return save(p=>applyProposal(p,q),approved(q)?(needsReview?'已批准并创建节点':'已创建节点'):'分支提案已保存，可在待评审中查看')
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

function recordEditor(kind,id,initial) {
  const [key,label,make]={
    event:['events','记录',forms.eventFields],run:['runs','运行',forms.runFields],material:['materials','材料',forms.materialFields]
  }[kind]
  const row=node()[key].find(r=>r.id===id)
  if(kind==='run'&&row&&isFrozen(node(),row)) return showSource(kind,id)
  const remove=row?()=>referencedBy(node(),{kind,id}).length?
    toast('这条记录已被引用，请先在摘要或章节中解除关联',true):confirmAction('删除'+label,'确认从此节点移除这条'+label+'吗？历史版本中的记录会保留。','确认删除',
    ()=>changeNode(n=>{
      if(kind==='run') n.runCounter=Math.max(n.runCounter||0,Number(id.slice(1)))
      n[key]=n[key].filter(r=>r.id!==id)
    },'记录已移除')):null
  dialog((row?'编辑':kind==='run'?'登记':'添加')+label,make(row||initial||{}),'保存'+label,async (data,form)=>{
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
        const newId=kind==='run'?newRunId(n):uid()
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
      const comment=n.comments?.find(c=>has(c.author,c.text))
      const conversation=n.conversations?.find(c=>has(c.title,c.author,c.text,c.summary,c.filename))
      const found=has(n.id,n.title,n.goal,n.kind,n.method,n.summary,n.conclusion,n.next,n.reason,n.status,p.title) ? 'summary':
        comment?'comments':
        (n.sections||[]).some(s=>has(s.title,s.text))?'chapter/'+n.sections.find(s=>has(s.title,s.text)).id:
        conversation||messages(n).some(m=>has(m.author,m.text,m.summary))?'messages':
        (n.initiation?.papers||[]).some(it=>has(...Object.values(it)))?'legacy':
        n.events.some(it=>has(it.text,it.author))?'timeline':
        n.runs.some(it=>has(...Object.values(it)))?'runs':
        n.materials.some(it=>has(...Object.values(it)))?'materials':''
      if(found) matches.push(`<button type="button" class="choice" data-action="match" data-project="${e(p.id)}" data-tab="${e(found)}" data-comment="${e(comment?.id)}" data-conversation="${e(conversation?.id)}" ${attrs(n.id)}>
        ${symbol(kinds[n.kind])}<span><b>${e(n.title)}</b>
        <small>${e(p.title)} · ${e(n.id)} · ${{summary:'节点',comments:'评论',timeline:'记录',runs:'运行',materials:'材料',messages:'对话',legacy:'立项存档'}[found]||'章节'}</small></span>${badge(n.status)}</button>`)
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
  const preview=old.projects.map(p=>`<div class="preview"><strong>${e(projectLabel(p,old.projects))}</strong> · ${p.nodes.length} 个节点
    <p>${e(p.question)}</p>
    ${p.nodes.map(n=>`<div>${e(n.id)} · ${e(n.title)} · ${e(n.status)}<small>${e(summaryOf(n))}</small></div>`).join('')}</div>`).join('')
  dialog('版本 V'+id,forms.dropdown('source','要恢复的项目',old.projects.map(p=>[p.id,projectLabel(p,old.projects)]),pid)+
    `<p class="tip">生成独立副本，不会覆盖现有记录。运行状态来自旧版，仅供核对。</p>${preview}`,'恢复为副本',data=>
    save((p,n,db)=>{
      const copy=old.projects.find(q=>q.id===data.source)
      copy.id=uid()
      copy.title=copy.title+' · V'+id+' 副本'
      copy.updatedAt=now()
      for(const node of copy.nodes) {
        if(node.initiation) delete node.initiation.pending
        if(node.discussion) delete node.discussion.pending
      }
      copy.nodes.find(r=>!r.parent)?.events.push(event('记录','从版本 V'+id+' 恢复副本。请核对旧实验状态和后续发现。'))
      db.projects.unshift(copy)
      return ()=>chooseProject(copy.id)
    },'已恢复为副本'))
}

function openProjects(el) {
  menu(el,`<div class="menu-label">我的项目</div>${state.projects.map(p=>item('choose','Folder',p.title+(p.sample?' · 示例':''),p.id,p.id===pid)).join('')}
    <hr>${item('new-project','FolderPlus','新建项目')}${item('history','History','工作区历史')}
    <a href="/api/backup">${icon('Download',16)}<span>导出完整备份 (.zip)</span></a>
    ${item('quit','Square','停止本地服务')}`)
}
function projectMenu(el) {
  const p=project()
  menu(el,`${item('copy-project-agent','Copy','复制项目给 Agent')+item('preview-project-agent','Eye','预览项目交接内容')+item('copy-project-readme','Link2','仅复制项目 README.md 路径')}<hr>${item('settings','Settings','项目设置')+item('proposals','ListChecks','分支评审 · '+p.proposals.length)+item('history','History','工作区历史')}
    <a href="/api/export?id=${encodeURIComponent(pid)}" download="${e(p.title)}.md">${icon('Download',16)}导出 Markdown</a>
    <hr>${item('delete-project','Trash2',p.sample?'移除示例项目':'删除项目',p.id,false,'danger')}`)
}
function deleteProject(id) {
  const target=state.projects.find(p=>p.id===id)
  if(!target) throw Error('找不到这个项目，请刷新后重试')
  const label=target.sample?'移除示例项目':'删除项目'
  const scope=target.nodes.length?`及其 ${target.nodes.length} 个节点`:'（空项目）'
  const revision=state.revision
  dialog(label,`<p class="confirm-message">确定从工作区删除「${e(projectLabel(target,state.projects))}」${scope}？</p>
    <p class="tip">可在「工作区历史」的 V${revision} 中恢复为副本。仅保留最近 30 份快照。外部文件和附件将保留。</p>`,
    target.sample?'确认移除':'确认删除',()=>save((p,n,db)=>{
      if(db.revision!==revision) throw Error('工作区已更新，请重新核对后删除')
      db.projects=db.projects.filter(q=>q.id!==id)
      if(pid===id) return ()=>chooseProject(undefined)
    },`已删除「${excerpt(target.title,32)}」`,{touchProject:false}),{size:'narrow delete-project'})
  $('#editor .modal-foot [data-action=close]').focus()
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
    return ()=>{nid=source.parent;tab='summary'}
  },'已移除节点'))
}
function quit() {
  confirmAction('停止本地服务','所有窗口将停止同步。已保存的记录保留在本机，双击“启动 NodeFlow.cmd”可重新打开。','停止服务',async()=>{
    await request('/api/stop',{method:'POST',headers:{'X-NodeFlow':'stop'}})
    state=null
    closeModal()
    document.body.className='blank'
    $('#topbar').innerHTML='<div class="brand"><img src="./mark.svg" width="22" height="22" alt="">NodeFlow</div>'
    clearTree()
    $('#inspector').innerHTML=''
    $('#library').innerHTML=''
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

const commentKey=()=>draftKey()+'.comment'
function commentDraft() {
  return JSON.parse(sessionStorage.getItem(commentKey())||'null')||{author:'我',text:''}
}
function showFeedback() {
  document.body.classList.toggle('feedback-open',matchMedia('(max-width:1040px)').matches)
}
function editComment(change) {
  sessionStorage.setItem(commentKey(),JSON.stringify({...commentDraft(),...change}))
  render()
  showFeedback()
  $('#commentForm textarea').focus()
}
function jumpComment(id) {
  showFeedback()
  const el=Array.from(document.querySelectorAll('.comment')).find(item=>item.dataset.id===id)
  el?.focus({preventScroll:true})
  el?.scrollIntoView({block:'nearest'})
}
async function publishComment(data,verification) {
  const key=commentKey()
  let posted
  const send=()=>save((p,n)=>{
    posted=appendComment(n,data,verification)
    if(!verification) return ()=>sessionStorage.removeItem(key)
  },verification?'已追加复验与评论':'已发表评论')
  try { await send() }
  catch(error) {
    // An independent comment can be appended to newer data. A run needs
    // the same original configuration the researcher actually reviewed.
    if(error.status!==409) throw error
    const next=await request('/api/state')
    const updated=next.projects.find(p=>p.id===pid)?.nodes.find(n=>n.id===nid)
    if(!updated || key!==commentKey()) throw error
    const original=n=>n.runs.find(r=>r.id===verification?.verifies)
    if(verification && JSON.stringify(original(node()))!==JSON.stringify(original(updated)))
      throw Error('原运行已变化，请同步后核对复验配置')
    state=next
    await send()
  }
  if(posted&&key===commentKey()) jumpComment(posted.id)
}
function verify(id) {
  dialog('登记复验',verificationFields(node(),id),'追加复验与评论',({author,text,...run})=>
    publishComment({author,text},run))
  const controls=$('#editor').elements
  controls.verifies.onchange=()=>{
    const source=node().runs.find(r=>r.id===controls.verifies.value)
    for(const key of ['params','code','data','env']) controls[key].value=source?.[key]||''
  }
}

const actions={
  home:()=>{chooseProject(undefined);render()},
  'show-library':()=>document.body.classList.toggle('library-open'),
  'hide-library':()=>document.body.classList.remove('library-open'),
  'show-feedback':showFeedback,
  'hide-feedback':()=>document.body.classList.remove('feedback-open'),
  reply:(_,id)=>editComment({replyTo:id}),
  'jump-comment':(_,id)=>jumpComment(id),
  verify:(_,id)=>verify(id),
  'create-root':createRoot,
  'open-book':()=>select(nid),
  'return-tree':()=>{reading=false;tab='summary';document.body.classList.remove('show-panel','feedback-open','library-open');render();focus(nid)},
  'archive-conversation':archiveConversation,
  'update-research':updateResearch,'node-version':(_,id)=>showNodeVersion(Number(id)),
  field:(_,key)=>editField(key),section:(_,id)=>editSection(id),
  'summary-edit':()=>editSummary(false),'review-draft':()=>editSummary(true),
  'node-path':()=>select(nid,'files'),
  'copy-agent':()=>handoff('copy'),
  'agent-options':el=>menu(el,item('preview-agent','Eye','预览交接内容')+item('copy-readme','Link2','仅复制 README.md 路径')+'<hr>'+item('copy-project-agent','Folder','复制整个项目给 Agent')),
  'preview-agent':()=>handoff('preview'),
  'copy-readme':()=>handoff('path'),
  'copy-project-agent':()=>handoffProject('copy'),
  'preview-project-agent':()=>handoffProject('preview'),
  'copy-project-readme':()=>handoffProject('path'),
  'refresh-files':()=>loadFiles(node(),true),
  'copy-location':async el=>{
    await copyLocation(el)
    toast('已复制路径')
  },
  'reuse-run':reuseRun,
  up:(_,id)=>changeNode(n=>moveChapter(n,id,-1),'已上移'),
  down:(_,id)=>changeNode(n=>moveChapter(n,id,1),'已下移'),
  source:(el,id)=>showSource(el.dataset.kind,id),
  quit,'remove-node':removeLeaf,
  sync:()=>sync(true),
  projects:openProjects,actions:projectMenu,search,history:versions,
  version:(_,id)=>snapshot(id),
  choose:(_,id)=>{chooseProject(id);render()},
  'new-project':()=>projectEditor(false),settings:()=>projectEditor(true),'delete-project':(_,id)=>deleteProject(id),
  example:()=>save((p,n,db)=>{
    db.projects.push(exampleProject())
    return ()=>chooseProject('example')
  }),
  close:closeModal, back:()=>document.body.classList.remove('show-panel'),
  select:(_,id)=>select(id),tab:(_,id)=>select(nid,id),
  match:(el,id)=>{
    closeModal()
    if(el.dataset.project!==pid) chooseProject(el.dataset.project)
    const match=el.dataset.tab
    select(id,match==='comments'?'summary':match)
    if(match==='comments') jumpComment(el.dataset.comment)
    if(match==='messages' && el.dataset.conversation)
      Array.from(document.querySelectorAll('.conversation-row')).find(row=>row.dataset.id===el.dataset.conversation)?.focus()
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
  'node-actions':el=>menu(el,(canBranch(node())?item('branch','GitBranch','新建子节点'):'')+item('main','Flag',project().mainId===nid?'当前主线终点':'设为主线终点')+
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
  if(event.target.matches('#commentForm textarea,#commentForm input')) {
    sessionStorage.setItem(commentKey(),JSON.stringify({...commentDraft(),[event.target.name]:event.target.value}))
  }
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
  if(submit?.disabled) return
  try {
    if(form.id==='commentForm') return await publishComment({...commentDraft(),...Object.fromEntries(new FormData(form))})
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
  if(event.key==='Escape'&&!modal.open) {
    if(pop.className) closeMenu()
    else document.body.classList.remove('library-open','feedback-open')
  }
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
function busyReading() {
  return document.hidden || !pid || pop.className || !window.getSelection()?.isCollapsed ||
    document.activeElement.matches('textarea,input') || !!$('#details details[open]')
}
async function sync(manual=false,idle=false) {
  if(!state || writing || modal.open || (idle&&busyReading())) return
  const next=await request('/api/state'+(idle?'?since='+state.revision:''))
  if(!state || writing || modal.open || (idle&&busyReading())) return
  if(next.revision<=state.revision) {
    if(manual) toast('已是本地最新版本')
    return
  }
  const input=document.activeElement
  const editing=input.matches('#composer textarea,#commentForm textarea,#commentForm input')
  const selector=editing?'#'+input.form.id+' [name="'+input.name+'"]':''
  const cursor=editing&&input.selectionStart
  const previousKey=draftKey()
  state=next
  if(!project()) chooseProject(undefined)
  if(!node()) nid=project()?.mainId
  if(onlyMain && project() && !mainPath(project()).has(nid)) onlyMain=false
  closeMenu()
  render()
  const current=editing&&$(selector)
  if(editing && current && previousKey===draftKey()) {
    current.focus()
    current.setSelectionRange(cursor,cursor)
  }
  toast('已同步本地更新')
}
window.addEventListener('focus',()=>sync().catch(report))
// Only check local saves. A hidden tab or an active editor can wait.
async function watchWorkspace() {
  try { await sync(false,true) }
  catch { /* Explicit refresh and focus surface connection errors. */ }
  if(state) setTimeout(watchWorkspace,5000)
}
async function start() {
  state=await request('/api/state')
  const url=new URLSearchParams(location.hash.slice(1))
  const id=url.get('project'), selected=url.get('node')
  chooseProject(state.projects.find(p=>p.id===id)?.id,selected)
  reading=!!node() && selected===nid
  render()
  setTimeout(watchWorkspace,5000)
}
start().catch(err=>{
  $('#canvas').innerHTML=empty('CircleAlert','无法打开工作区',err.message)+button('reload','RefreshCw','重新加载')
  actions.reload=()=>location.reload()
  report(err)
})
