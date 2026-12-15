import test from 'node:test'
import assert from 'node:assert/strict'
import {library} from '../web/library.js'

test('each project can be deleted by ID without opening it, even with identical names',()=>{
  const projects=['first','second'].map(id=>({id,title:'同名 <实验>',nodes:[]}))
  projects.push({id:'example',title:'示例',sample:true,nodes:[]})
  for(const selected of [undefined,'second']) {
    const html=library(projects,selected)
    assert.equal(html.match(/data-action="delete-project"/g).length,projects.length)
    for(const p of projects) {
      const label=p.sample?'移除示例项目「示例」':`删除项目「同名 &lt;实验&gt; · ${p.id}」`
      assert.ok(html.includes(`aria-label="${label}"`))
      assert.match(html,new RegExp(`data-action="delete-project"[^>]*data-id="${p.id}"`))
    }
    assert.doesNotMatch(html,/<实验>/)
  }
})
