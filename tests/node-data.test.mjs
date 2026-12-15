import test from 'node:test'
import assert from 'node:assert/strict'
import {moveChapter,referencedBy,references,runTemplate,canBranch,nextNote,messages} from '../web/node-data.js'
import {readConversations} from '../web/conversations.js'
import {inspect} from '../web/panel.js'

test('research purpose is enough to begin, existing initiation work remains readable',()=>{
  const root={runs:[],events:[],materials:[]}
  assert.equal(canBranch(root),false)
  root.goal='可靠地测量校历效应'
  assert.equal(canBranch(root),true)
  root.next='明确研究问题'
  root.initiation={steps:{},messages:[{id:'old'}]}
  root.discussion={messages:[{id:'new'}]}
  assert.equal(nextNote(root),'')
  assert.deepEqual(messages(root).map(m=>m.id),['old','new'])
  assert.equal(canBranch(root),true)
})
test('citations follow record IDs after edits, reordering, and conflicting IDs',()=>{
  const ref={kind:'run',id:'1'}
  const n={runs:[{id:'1',name:'原运行'},{id:'2',name:'其他运行'}],events:[{id:'1',text:'观察'}],
    refs:[ref],sections:[{id:'A',title:'发现',refs:[ref]},{id:'B',refs:[{kind:'event',id:'1'}]}]}
  n.runs[0].name='重命名的运行'
  n.runs.reverse()
  moveChapter(n,'A',1)
  assert.deepEqual(n.sections.map(s=>s.id),['B','A'])
  assert.deepEqual(referencedBy(n,ref),[n,n.sections[1]])
  assert.equal(references(n,n.sections[0])[0].row.text,'观察')
  assert.equal(references(n,n.sections[1])[0].row.name,'重命名的运行')
  n.runs.pop()
  assert.equal(references(n,n)[0].row,undefined)
})
test('reusing an experiment copies its configuration only',()=>{
  const run={id:'R01',code:'repo@a8321c',env:'python',data:'v1',params:'lr=0.05',time:'2026',status:'已完成',name:'全量',note:'保留',metric:'0.8'}
  const template=runTemplate(run)
  assert.deepEqual(template,{code:run.code,env:'python',data:'v1',params:'lr=0.05',name:'全量',status:'运行中'})
  template.params='lr=0.01'
  assert.equal(run.params,'lr=0.05')
})
test('a named root can branch without a purpose or a particular kind',()=>{
  assert.equal(canBranch({title:'先复现论文',kind:'复现',goal:'',parent:null}),true)
})
test('a paste with many turns is one session, each selected file adds one more',async()=>{
  const data=new FormData()
  const text='  外部对话\n第二轮问答\n'
  data.set('transcript',text)
  data.set('conversationAuthor','Agent B')
  data.append('transcriptFiles',new File(['原文 A\r\n'],'讨论.md'))
  data.append('transcriptFiles',new File(['原文 B'],'复查.txt'))
  const sessions=await readConversations(data)
  assert.deepEqual(sessions.map(c=>c.title),['对话 1','讨论.md','复查.txt'])
  assert.deepEqual(sessions.map(c=>c.text),[text,'原文 A\r\n','原文 B'])
  assert.equal(new Set(sessions.map(c=>c.id)).size,3)
  assert.equal(sessions[1].author,'Agent B')
  data.append('transcriptFiles',new File([new Uint8Array([255])],'broken.txt'))
  await assert.rejects(readConversations(data),/broken.txt/)
})
test('conversation previews show metadata without leaking the transcript or counting individual legacy messages',async()=>{
  const data=new FormData()
  data.set('transcript','  原文 <img>\n第二行\n')
  data.set('conversationTitle','初次讨论')
  data.set('conversationSummary','核实 <细节>')
  const n={id:'N000',title:'节点',events:[],materials:[],runs:[],discussion:{messages:[{role:'agent',text:'历史记录'}]},
           conversations:await readConversations(data)}
  const p={nodes:[n]}
  const panel=inspect(p,n,'summary',{},true,{})
  const list=inspect(p,n,'messages',{},true,{})
  assert.match(panel,/对话归档/)
  assert.doesNotMatch(panel,/场对话|初次讨论|添加对话/)
  assert.doesNotMatch(panel+list,/原文 <img>|第二行/)
  assert.match(list,/初次讨论/)
  assert.match(list,/核实 &lt;细节&gt;/)
  assert.match(list,/历史对话/)
  const ref={kind:'conversation',id:n.conversations[0].id}
  assert.equal(references(n,{refs:[ref]})[0].row.text,data.get('transcript'))
  assert.deepEqual(messages(n).map(m=>m.text),['历史记录'])
})
