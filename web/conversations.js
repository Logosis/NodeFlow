import { uid, now } from './ui.js'

// One paste or one file is a whole conversation, independent of turn syntax.
export async function readConversations(form,offset=0) {
  const pasted=form.get('transcript')||''
  const files=form.getAll('transcriptFiles').filter(f=>f.name)
  const author=form.get('conversationAuthor')?.trim()||''
  const title=form.get('conversationTitle')?.trim()||''
  const summary=form.get('conversationSummary')?.trim()||''
  const count=files.length+Number(!!pasted.trim())
  if(!count && (title||author||summary)) throw Error('请粘贴对话或选择文件')
  if(count>1 && (title||summary)) throw Error('多场对话请留空单场标题和简述，将按文件名归档')
  if(files.reduce((size,f)=>size+f.size,0)>32*1024*1024) throw Error('对话文件超过工作区容量（32 MB）')
  const entries=[]
  function add(text,filename) {
    if(!text.trim() || text.includes('\0')) throw Error((filename||'对话')+' 需要非空的 UTF-8 文本')
    entries.push({
      id:uid(),time:now(),title:title||filename||'对话 '+(offset+entries.length+1),text,
      ...(filename?{filename}:{}),...(author?{author}:{}),...(summary?{summary}:{})
    })
  }
  if(pasted.trim()) add(pasted)
  for(const file of files) {
    let text
    try {
      text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())
    } catch {
      throw Error('无法读取 '+file.name+'，请选择 UTF-8 文本')
    }
    add(text,file.name)
  }
  return entries
}
