import test from 'node:test'
import assert from 'node:assert/strict'
import {newBranch, newNode} from '../web/forms.js'
import {nodeHistory, versionBody, versionLog, versionPreview, staleBadge} from '../web/versions.js'

test('an independent research node has no required or suggested conversation',()=>{
  const n={id:'N001',title:'初测',conclusion:'旧摘要',initiation:{purpose:'原目的'},next:'查阅文献'}
  assert.doesNotMatch(newNode()+newBranch({nodes:[n],review:{}},n.id),/transcript|对话/)
  assert.equal(nodeHistory(n).length,1)
  const body=versionBody(n,1)
  assert.deepEqual([body.goal,body.summary,body.conclusion,body.next],['原目的','旧摘要','',''])
  assert.equal(n.summary,undefined)
  assert.equal(staleBadge(n),'')
  assert.throws(()=>versionBody(n,2))
})

test('preview preserves each author and the old summary without rendering embedded markup',()=>{
  const n={id:'N000',title:'修订',summary:'<img>',method:'复测结果',summaryStale:true,versions:[
    {number:1,author:'A',reason:'原始',changes:{}},
    {number:2,author:'B <script>',reason:'补测',changes:{
      summary:{before:'初步估计',after:'<img>'},method:{before:'初测',after:'复测结果'}
    }},
    {number:3,author:'C',reason:'研究改名',changes:{title:{before:'原名',after:'修订'}}}
  ]}
  const previous=versionBody(n,1)
  assert.deepEqual([previous.title,previous.summary,previous.method],['原名','初步估计','初测'])
  assert.equal(versionBody(n,2).title,'原名')
  const preview=versionPreview(n,2)
  assert.match(preview,/初步估计/)
  assert.match(preview,/&lt;img&gt;/)
  assert.doesNotMatch(preview+versionLog(n),/<img>|<script>/)
  assert.ok(versionLog(n).indexOf('研究改名')<versionLog(n).indexOf('补测'))
  assert.match(staleBadge(n),/摘要待更新/)
  assert.equal(n.summary,'<img>')
})
