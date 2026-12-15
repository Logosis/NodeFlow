import test from 'node:test'
import assert from 'node:assert/strict'
import { fileMarkup } from '../web/node-files.js'
import { newNode,editFields,newBranch,projectFields } from '../web/forms.js'
import { inspect } from '../web/panel.js'

const folder='D:\\研究\\nodes\\N000'
const info={
  path:folder, readme:'本次探索 <script>正文</script>',
  files:[
    {kind:'readme',path:folder+'\\README.md',label:'节点指南'},
    {kind:'summary',path:folder+'\\SUMMARY.md',label:'探索记录'},
    {kind:'code',path:'src/one.py',label:'第一版'},
    {kind:'code',path:'src/two.py',label:'第二版'},
    {kind:'document',path:'说明 & 参数.md',label:'模型说明'},
    {kind:'output',path:'results.csv',label:'输出'},
    {kind:'record',path:folder+'\\runs\\R01.json',label:'实验记录'}
  ]
}
test('the preview foregrounds the README and related paths, all files remain discoverable',()=>{
  const preview=fileMarkup(info,false)
  assert.match(preview,/README\.md/)
  assert.ok(preview.includes('D:\\研究\\nodes\\N000\\README.md'))
  assert.ok(preview.includes('src/one.py'))
  assert.ok(preview.includes('说明 &amp; 参数.md'))
  assert.ok(preview.includes('results.csv'))
  assert.match(preview,/另有 1 个关联位置/)
  assert.ok(!preview.includes('R01.json'))
  const full=fileMarkup(info,true)
  assert.ok(full.includes('src/two.py'))
  assert.ok(full.includes('R01.json'))
  assert.match(full,/&lt;script&gt;正文&lt;\/script&gt;/)
  assert.equal(full.match(/data-action="copy-location"/g).length,info.files.length+1)
})
test('root and child share node fields and do not force a proposal or fixed topic on the root',()=>{
  const root={id:'N000',kind:'探索',title:'复查数据',parent:null,events:[],runs:[],materials:[]}
  const p={nodes:[root],review:{human:true,agents:0}}
  assert.match(newNode(),/name="title"/)
  assert.doesNotMatch(newNode(),/立项|评审|研究目的/)
  assert.ok(newBranch(p,root.id).startsWith(newNode()))
  assert.equal(editFields(root),editFields({...root,parent:'N001'}))
  const panel=inspect(p,root,'summary',{},true,{author:'我'})
  assert.match(panel,/data-action="copy-agent" class="btn primary"/)
  assert.match(panel,/复制给 Agent/)
  assert.match(panel,/更多复制选项/)
  assert.match(panel,/还没有研究记录/)
  assert.match(panel,/<details class="node-locations outline">/)
  const researched=inspect(p,{...root,summary:'已核对样本'},'summary',{},true,{author:'我'})
  assert.doesNotMatch(researched,/还没有研究记录|node-locations outline/)
  assert.match(researched,/已核对样本/)
  assert.match(panel,/class="node-locations"/)
  assert.ok(panel.indexOf('class="abstract"')<panel.indexOf('id="nodeFiles"'))
  assert.match(inspect(p,root,'summary',{},false,{}),/data-action="copy-agent"/)
  assert.match(panel,/class="editable-name"/)
  assert.match(panel,/id="nodeFiles"/)
  assert.doesNotMatch(panel,/blank-line|简述这次探索|有什么前因|还有什么值得探索|你和 Agent 都可以/)
  for(const label of ['摘要','实验背景','实验内容','实验总结','下一步']) {
    assert.ok(panel.includes('aria-label="编辑'+label+'"'))
  }
  assert.doesNotMatch(panel,/与 Agent 讨论|发送给|派发|查看任务/)
  assert.match(inspect(p,root,'messages',{},true,{}),/对话归档/)
})
test('direct branching policy skips approval checkbox and project settings allow disabling review',()=>{
  const root={id:'N000',kind:'探索',title:'基线',parent:null,events:[],runs:[],materials:[]}
  const free={title:'自由项目',question:'',nodes:[root],review:{human:false,agents:0}}
  const html=newBranch(free,root.id)
  assert.ok(html.startsWith(newNode()))
  assert.doesNotMatch(html,/name="approve"/)
  assert.match(html,/允许直接新建子节点/)
  const settings=projectFields(free)
  assert.doesNotMatch(settings,/name="human"[^>]*checked/)
  const gated={...free,review:{human:true,agents:1}}
  assert.match(newBranch(gated,root.id),/name="approve"/)
  assert.match(projectFields(gated),/name="human"[^>]*checked/)
})
