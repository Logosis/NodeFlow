import test from 'node:test'
import assert from 'node:assert/strict'
import { appendComment, feedback } from '../web/feedback.js'
import { summaryOf, backgroundOf, conclusionOf, nextNote, setField, isFrozen, references } from '../web/node-data.js'

test('editing a legacy record separates summary, conclusion, and a free-form plan',()=>{
  const n={conclusion:'已有摘要',initiation:{purpose:'目的'},next:'查阅文献'}
  assert.equal(summaryOf(n),'已有摘要')
  assert.equal(conclusionOf(n),'')
  assert.equal(backgroundOf(n),'目的')
  assert.equal(nextNote(n),'')
  setField(n,'conclusion','新的判断')
  assert.equal(summaryOf(n),'已有摘要')
  assert.equal(conclusionOf(n),'新的判断')
  assert.equal(n.goal,'目的')
  assert.equal(n.next,'')
  setField(n,'summary','')
  setField(n,'next','查阅文献')
  assert.equal(nextNote(n),'查阅文献')
  assert.equal(summaryOf(n),'')
  assert.equal(conclusionOf(n),'新的判断')
})

test('a verification and a reply preserve the original and their authors',()=>{
  const original={id:'R01',name:'基线',status:'已完成',metric:'100'}
  const n={runs:[structuredClone(original)],runCounter:5}
  const c=appendComment(n,{author:'观察者',text:'复验结果不同'},
    {verifies:'R01',metric:'102',status:'已完成',output:'results/b'})
  const reply=appendComment(n,{author:'我',replyTo:c.id,text:'检查种子 <img>'})
  assert.deepEqual(n.runs[0],original)
  assert.equal(c.runId,'R06')
  assert.equal(n.runs[1].author,c.author)
  assert.ok(n.runs.every(r=>isFrozen(n,r)))
  assert.deepEqual(n.comments,[c,reply])
  assert.equal(reply.replyTo,c.id)
  assert.equal(references(n,{refs:[{kind:'comment',id:c.id}]})[0].row,c)
  assert.match(feedback(n,{}),/检查种子 &lt;img&gt;/)
})

test('no prior run is required to verify a node, but a signed opinion is required',()=>{
  const n={runs:[]}
  const check={verifies:'node',status:'失败'}
  assert.throws(()=>appendComment(n,{author:'',text:'缺少署名'},check))
  assert.throws(()=>appendComment(n,{author:'我',text:'   '},check))
  assert.equal(n.runs.length,0)
  const entry=appendComment(n,{author:'Agent B',text:'无法复现'},check)
  assert.equal(entry.runId,'R01')
  assert.equal(n.runs[0].verifies,'node')
  assert.equal(n.runs[0].status,'失败')
})
