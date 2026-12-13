import { escape as e, icon, materialIcons, notes, statuses, kinds, localInput, button, tool, stamp, badge } from './ui.js'

export function field(name,label,value='',placeholder='',opts='') {
  return `<label><span>${label}</span><input name="${name}" value="${e(value)}" placeholder="${e(placeholder)}" ${opts}></label>`
}
export function area(name,label,value='',placeholder='',lines=2) {
  return `<label><span>${label}</span><textarea name="${name}" rows="${lines}" placeholder="${e(placeholder)}">${e(value)}</textarea></label>`
}
export function dropdown(name,label,items,value) {
  return `<label><span>${label}</span><select name="${name}">${items.map(item=>{
    const [id,name]=Array.isArray(item)?item:[item,item]
    return `<option value="${e(id)}" ${id===value?'selected':''}>${e(name)}</option>`
  }).join('')}</select></label>`
}
export const tick=(name,label,checked=false)=>`<label class="tick"><input name="${name}" type="checkbox" ${checked?'checked':''}>${e(label)}</label>`
const paired=(a,b)=>`<div class="pair">${a}${b}</div>`
const titleField=(label,value,example)=>field('title',label,value,example,'required maxlength="100" autofocus')
const timeField=row=>field('time','记录时间',localInput(row.time),'','type="datetime-local" required')

export function projectFields(project={}) {
  return titleField('项目名称',project.title,'例如，轻量模型性能优化')+
    area('question','核心研究问题',project.question,'这项研究希望解决什么问题？',3)+
    `<details><summary>分支评审设置</summary><div class="fields">
    ${tick('human','需要我批准',project.review?.human!==false)}
    ${field('agents','额外需要的 Agent 评审数',project.review?.agents??0,'','type="number" min="0" max="99" required')}
    <p class="tip">每次分叉至少需一人或一个 Agent 同意。可手动登记 Agent 意见，所有正式评审都同意后才能推进。设置变更仅用于新提案。</p>
    </div></details>`
}

export function newBranch(project,parent,initial={}) {
  const policy=project.review
  return dropdown('parent','从哪个节点分叉',project.nodes.map(n=>[n.id,n.id+' · '+n.title]),parent)+
    titleField('节点名称',initial.title,'例如，验证不同学习率的影响')+
    paired(dropdown('kind','研究类型',Object.keys(kinds).slice(1),initial.kind||'实验'),
      dropdown('status','初始状态',statuses,initial.status||'待开始'))+
    area('goal','研究目的',initial.goal,'这一步要验证什么？')+
    area('reason','分支依据',initial.reason,'为什么要沿这个方向继续？')+
    tick('main','设为当前主线',initial.main??true)+
    `<div class="approval">${policy.human?tick('approve','我已评审，同意推进'):''}
      <p class="tip">${policy.agents?'还需 '+policy.agents+' 名 Agent 同意，提交后可登记评审意见。':'未批准时只保存提案，不创建正式节点。'}</p></div>`
}

export function editFields(n) {
  return titleField('节点名称',n.title)+
    paired(dropdown('kind','研究类型',n.parent?Object.keys(kinds).slice(1):['立项'],n.kind),
      dropdown('status','节点状态',statuses,n.status))+
    area('goal','研究目的',n.goal,'要回答什么问题？')+
    area('method','方法与过程',n.method,'采用什么方法，如何对照？')+
    area('conclusion','当前结论',n.conclusion,'结果如何，有什么局限？可注明运行编号。',3)+
    area('next','下一步',n.next,'还有哪些问题没有解决？')+
    dropdown('repeat','重复研究',['禁止重复','允许并行','允许复现','重复前需批准'],n.repeat)
}
export function eventFields(row) {
  const types=Object.keys(notes)
  if(!types.includes(row.type)) types.push(row.type)
  return paired(dropdown('type','类型',types,row.type),field('author','记录人',row.author,'例如，我','required'))+
    area('text','记录内容',row.text,'',5)+timeField(row)
}
export function runFields(row) {
  return field('name','运行名称',row.name,'例如，第 1 组基线参数','required autofocus maxlength="120"')+
    paired(dropdown('status','运行状态',['运行中','已完成','失败'],row.status||'已完成'),timeField(row))+
    area('params','参数设置',row.params,'学习率、随机种子、配置文件…')+
    field('metric','结果与指标',row.metric,'例如，MAE 94 kWh')+
    area('note','观察与备注',row.note,'改动原因、异常信息或下一步')+
    `<details ${row.code||row.data||row.env?'open':''}><summary>代码、数据与环境</summary><div class="fields">
    ${field('code','代码版本',row.code,'仓库地址、Git 提交、启动命令')}
    ${field('data','数据版本',row.data,'数据来源、版本和划分')}
    ${field('env','运行环境',row.env,'依赖版本、硬件、操作系统')}</div></details>`
}
export function materialFields(row) {
  return dropdown('type','材料类型',Object.keys(materialIcons),row.type||'附件')+
    `<label class="file-input">${icon('Upload',19)}<span>${row.filename?'选择替换文件':'从电脑添加文件'}</span>
    <input type="file" name="attachment"></label><p class="tip" id="fileHint">${e(row.filename)||'文件将复制到本地记录目录，单个文件最大 64 MB。'}</p>`+
    field('title','材料名称',row.title,'例如，第一版数据划分','maxlength="256" required')+
    (row.filename?'':field('url','网址或本地路径',row.url,'也可以直接记录路径，不复制文件'))+
    area('note','备注',row.note,'用途、来源或版本信息')
}
export function comparison(n) {
  const props=[['name','运行'],['status','状态'],['time','时间'],['metric','结果'],['params','参数'],['code','代码'],['data','数据'],['env','环境'],['note','备注']]
  return `<p class="tip">浅绿色标出内容不同的项目。可横向滚动查看所有运行。</p><div class="compare">
    <table><thead><tr><th>对比项</th>${n.runs.map(row=>`<th>${e(row.id)}</th>`).join('')}</tr></thead>
    <tbody>${props.map(([key,label])=>{
      const different=new Set(n.runs.map(r=>r[key])).size>1
      return `<tr class="${different&&key!=='time'&&key!=='name'?'different':''}"><th>${label}</th>
        ${n.runs.map(r=>`<td>${key==='time'?e(stamp(r.time)):key==='status'?badge(r.status):e(r[key])||'—'}</td>`).join('')}</tr>`
    }).join('')}</tbody></table></div>`
}
export function reviewFields(proposal) {
  const {reviews,review}=proposal
  return `<div class="proposal">
    <small>${e(proposal.parent)} · ${e(proposal.kind)}</small>
    <h3>${e(proposal.title)}</h3><p>${e(proposal.goal)}</p><p>${e(proposal.reason)}</p>
    <p class="tip">需 ${review.human?'本人同意':'全体通过'}${review.agents?' · '+review.agents+' 名 Agent 同意':''}</p>
    ${reviews.map(r=>`<div class="opinion"><b>${e(r.author)} · ${e(r.decision)}</b>　${e(r.text)}</div>`).join('')}</div>
    ${paired(dropdown('role','评审者',[['human','本人'],['agent','Agent']],review.human&&!reviews.some(r=>r.role==='human')?'human':'agent'),
    field('author','Agent 名称','','记录实际评审者'))}
    ${dropdown('decision','评审意见',['同意','要求修改','反对'])}
    ${area('text','说明','','理由、证据或修改建议')}
    <p class="tip">同一评审者的新意见替代旧意见。条件全部满足后自动创建节点。</p>`
}

export function modalFrame(title,content,submit,extra='') {
  return `<form id="editor"><div class="modal-head"><h2 id="dialogTitle">${e(title)}</h2>${tool('close','X','关闭')}</div>
    <div class="modal-body fields">${content}</div>
    ${submit?`<div class="modal-foot">${extra}<span class="spacer"></span>${button('close','','取消')}<button class="btn primary" id="submit">${e(submit)}</button></div>`:''}
  </form>`
}
