import { escape as e, icon, attrs, tool, button, stamp, sequence, uid, now } from './ui.js'
import { excerpt } from './node-data.js'
import { field, dropdown, area } from './forms.js'

export function newRunId(n) {
  const id=sequence([...n.runs,{id:'R'+(n.runCounter||0)}],'R',2)
  n.runCounter=Number(id.slice(1))
  return id
}

export function appendComment(n,{author,text,replyTo},verification) {
  author=author.trim()
  text=text.trim()
  if(!author || !text) throw Error('请填写署名和评论内容')
  const comment={id:uid(),author,text,time:now()}
  if(replyTo) comment.replyTo=replyTo
  if(verification) {
    const {verifies}=verification
    const name=verification.name || (verifies==='node'?'节点复验':'复验 '+verifies)
    comment.runId=newRunId(n)
    n.runs.push({...verification,name,author,time:comment.time,id:comment.runId})
  }
  ;(n.comments??=[]).push(comment)
  n.updatedAt=comment.time
  return comment
}

export function verificationFields(n,target) {
  const runs=n.runs.filter(r=>r.status!=='运行中')
  const options=[['node','本次探索'],...runs.map(r=>[r.id,r.id+' · '+r.name])]
  const selected=runs.find(r=>r.id===target)
  return dropdown('verifies','复验对象',options,selected?.id||'node')+
    `<div class="pair">${field('author','署名','我','','required maxlength="100"')}${dropdown('status','复验状态',['已完成','失败'])}</div>`+
    field('metric','复验结果','','指标或观察到的现象')+
    area('text','复验评论','', '与原结果是否一致？有何差异？',3)+
    field('output','产出位置','','本次输出文件或目录')+
    `<details><summary>运行配置与备注</summary><div class="fields">
    ${field('name','运行名称','','默认使用复验对象命名')}
    ${area('params','参数',selected?.params)}
    ${field('code','代码位置与版本',selected?.code)}
    ${field('data','输入数据',selected?.data)}
    ${field('env','环境',selected?.env)}
    ${area('note','备注')}</div></details>
    <p class="tip">在外部运行后登记。系统会追加运行和评论，保留原结果，登记后不可改写。</p>`
}

function result(run,original) {
  const key=original?.id||'本节点'
  return `<div class="verification">
    <div class="flex">${icon('ClipboardCheck',15)}复验 · ${e(key)} → ${e(run.id)}
    <span class="spacer"></span>${e(run.status)}</div>
    ${[original,run].filter(Boolean).map(r=>`<button data-action="source" data-kind="run" ${attrs(r.id)}>
      <span class="num">${e(r.id)}</span><span>${e(excerpt(r.metric||r.name,90))}</span>${icon('ChevronRight',13)}</button>`).join('')}
  </div>`
}

export function feedback(n,draft) {
  const comments=n.comments||[], byId=new Map(comments.map(c=>[c.id,c]))
  const runs=new Map(n.runs.map(r=>[r.id,r]))
  const reply=byId.get(draft.replyTo)
  return `<section id="feedback" aria-label="评论和复验">
    <header class="flex"><h2>评论</h2><span class="comment-count">${comments.length}</span><span class="spacer"></span>
      ${button('verify','ClipboardCheck','登记复验','btn compact')}
      ${tool('hide-feedback','X','收起评论')}</header>
    <div id="thread">${comments.map(c=>{
      const parent=byId.get(c.replyTo), run=runs.get(c.runId)
      const color=c.author==='我'?0:c.author.codePointAt(0)%4
      return `<article class="comment" ${attrs(c.id)} tabindex="-1">
        <div class="flex"><span class="initial tone${color}">${e([...c.author][0])}</span><b>${e(c.author)}</b>
          <span class="spacer"></span><time title="${e(c.time)}">${stamp(c.time)}</time></div>
        ${parent?`<button class="quotation" data-action="jump-comment" ${attrs(parent.id)}>${e(parent.author)} · ${e(excerpt(parent.text,50))}</button>`:''}
        <p>${e(c.text)}</p>${run?result(run,runs.get(run.verifies)):''}
        <button class="reply" data-action="reply" ${attrs(c.id)}>回复</button>
      </article>`
    }).join('')||`<div class="no-comments">${icon('MessageSquare',18)}<strong>暂无评论</strong></div>`}</div>
    <form id="commentForm">
      ${reply?`<div class="flex replying"><span>回复 ${e(reply.author)} · ${e(excerpt(reply.text,35))}</span>${tool('reply','X','取消回复')}</div>`:''}
      <textarea aria-label="评论内容" name="text" required placeholder="写评论…" rows="3">${e(draft.text)}</textarea>
      <div class="flex"><label>署名<input aria-label="评论署名" name="author" required maxlength="100" placeholder="你或 Agent" value="${e(draft.author)}"></label>
      <button class="btn primary" title="Ctrl + Enter">发表</button></div>
    </form></section>`
}
