// Stable record IDs, independent of order, title and file location.
export function sources(n) {
  const out=[]
  function add(kind,icon,rows,label) {
    for(const row of rows||[]) {
      if(row.id) out.push({kind,icon,id:row.id,row,label:label(row)})
    }
  }
  add('run','Play',n.runs,r=>r.id+' · '+r.name)
  add('material','Paperclip',n.materials,r=>r.title)
  add('paper','BookOpen',n.initiation?.papers,r=>r.title)
  add('event','NotebookPen',n.events,r=>r.type+' · '+r.text)
  add('conversation','MessageSquare',n.conversations,r=>r.title)
  add('message','MessageSquare',messages(n),r=>r.author+' · '+(r.summary||r.text))
  add('comment','MessageSquare',n.comments,r=>r.author+' · '+r.text)
  return out
}
export function messages(n) {
  return [...(n.initiation?.messages||[]),...(n.discussion?.messages||[])]
}
export function sameSource(a,b) { return a.kind===b.kind && a.id===b.id }
export function references(n,item) {
  const all=sources(n)
  return (item.refs||[]).map(ref=>all.find(s=>sameSource(s,ref))||{...ref,label:'原记录已移除',icon:'CircleAlert'})
}
export function referencedBy(n,ref) {
  return [n,...(n.sections||[])].filter(item=>item.refs?.some(r=>sameSource(r,ref)))
}
export function moveChapter(n,id,delta) {
  const i=n.sections.findIndex(s=>s.id===id)
  if(i<0||!n.sections[i+delta]) return
  const [chapter]=n.sections.splice(i,1)
  n.sections.splice(i+delta,0,chapter)
}
export function runTemplate(run) {
  const {params,code,env,data,name}=run
  return {params,code,env,data,name,status:'运行中'}
}
export const canBranch=n=>!!(n?.title||n?.goal)
export const summaryOf=n=>n.summary??n.conclusion??''
export const backgroundOf=n=>n.goal||(n.summary==null?n.initiation?.purpose:'')||''
export const conclusionOf=n=>n.summary==null?'':n.conclusion||''
export function setField(n,key,value) {
  // Old files used conclusion for the short summary. Split them only on edit.
  if(n.summary==null) {
    n.goal=backgroundOf(n)
    n.next=nextNote(n)||''
    n.summary=summaryOf(n)
    n.conclusion=''
  }
  n[key]=value
}
export const isFrozen=(n,run)=>!!(run.verifies||n.runs.some(other=>other.verifies===run.id))
export const legacyTitles={question:'研究问题',literature:'文献现状',gap:'解决程度',replication:'复现查证',value:'研究价值'}
export const hasArchive=n=>!!(n.initiation?.papers?.length||Object.keys(n.initiation?.steps||{}).length||n.initiation?.originalPurpose)
export const nextNote=n=>n.summary==null && n.initiation && !n.initiation.decision && ['明确研究问题','查阅文献','评估解决程度','复现查证','判断研究价值'].includes(n.next)?'':n.next
export const excerpt=(value,length=65)=>{
  const s=(value||'').replace(/\s+/g,' ').trim()
  return s.length>length?s.slice(0,length)+'…':s
}
