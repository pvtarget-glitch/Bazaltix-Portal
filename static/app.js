'use strict'
const $=id=>document.getElementById(id)
let credentials={},toastTimer
function el(tag,text,cls=''){
  const node=document.createElement(tag)
  node.textContent=text;node.className=cls;return node
}
function button(text,action,cls=''){
  const b=el('button',text,cls);b.type='button';b.onclick=action;return b
}
function notice(text){
  $('toast').textContent=text;$('toast').hidden=false
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,5000)
}
window.onunhandledrejection=e=>{notice(e.reason?.message||'Ошибка запроса');e.preventDefault()}
async function api(route,body,download=false){
  const res=await fetch('/api/'+route,{method:body?'POST':'GET',headers:{...credentials,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
  if(!res.ok){
    if(res.status===401&&credentials.Authorization){sessionStorage.removeItem('portal');location.reload()}
    const data=await res.json().catch(()=>({}))
    throw Error(({413:'Слишком большой файл',429:'Повторите через минуту'})[res.status]||data.detail||'Не удалось выполнить запрос')
  }
  return download?res.blob():res.json()
}
function submit(id,action){
  const form=$(id)
  form.onsubmit=async e=>{
    e.preventDefault()
    if(form.inert)return
    form.inert=true
    try{await action(Object.fromEntries(new FormData(form)),form)}
    finally{form.inert=false}
  }
}
function theme(light){
  document.documentElement.dataset.theme=light?'light':'dark'
  $('theme').textContent=light?'☾ Тёмная':'☀ Светлая'
  try{localStorage.setItem('portal.theme',document.documentElement.dataset.theme)}catch{}
}
try{theme(localStorage.getItem('portal.theme')==='light')}catch{theme(false)}
$('theme').onclick=()=>theme(document.documentElement.dataset.theme!=='light')
const date=ts=>new Date(ts*1000).toLocaleString('ru',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})
const observeRead=readObserver()
let realtime,me,client,room,tab='feed',sequence=0,action
const names={active:'Активен',pending:'Приглашён',disabled:'Доступ закрыт'}
const stages={new:'Новый',active:'В работе',done:'Выполнен',cancelled:'Отменён',waiting:'Ждём ответа',closed:'Закрыто'}
const path=(id=client.id)=>'v1/clients/'+id
function modal(title,hint,fields,caption,callback){
  $('heading').textContent=title;$('hint').textContent=hint;$('error').textContent=''
  $('extra').replaceChildren();$('fields').replaceChildren()
  for(const [name,label,type='text',limit=140] of fields){
    const row=el('label',label),input=el(type==='area'?'textarea':type==='format'?'select':'input','')
    input.name=name;input.required=true
    if(type==='format')input.append(new Option('PDF','pdf'),new Option('DOCX','docx'))
    else{
      if(type==='area')input.rows=5
      else input.type=type
      input.maxLength=limit
    }
    row.append(input);$('fields').append(row)
  }
  $('action').hidden=!callback;$('confirm').textContent=caption||''
  action=callback
  if(!$('modal').open)$('modal').showModal()
}
$('close').onclick=()=>{if(!$('action').inert)$('modal').close()}
$('modal').oncancel=e=>{if($('action').inert)e.preventDefault()}
$('modal').onclose=()=>{$('fields').replaceChildren();$('extra').replaceChildren();action=null}
submit('action',async data=>{
  $('error').textContent=''
  try{
    if(await action(data)!==false)$('modal').close()
  }catch(error){$('error').textContent=error.message}
})
async function invitation(result){
  await load(result.id)
  modal('Приглашение готово','Логин · '+client.login+'. Передайте личную ссылку клиенту. Она действует 24 часа и открывается один раз.',[])
  const input=el('input','');input.readOnly=true;input.value=location.origin+'/#invite='+result.key
  const copy=button('Скопировать ссылку',async()=>{
    input.select()
    try{await navigator.clipboard.writeText(input.value);copy.textContent='Скопировано'}
    catch{$('error').textContent='Скопируйте выделенную ссылку вручную'}
  },'primary wide')
  $('extra').append(input,copy)
  return false
}
$('new').onclick=()=>modal('Пригласить клиента','Укажите имя и уникальный логин латиницей.',[
  ['name','Имя или организация','text',100],['login','Логин или почта','text',100]],'Создать приглашение',async data=>invitation(await api('v1/clients',data)))
$('renew').onclick=()=>modal('Новое приглашение',client.name+' · Старый пароль, сессии и ссылки на активацию перестанут работать.',[],'Выпустить ссылку',async()=>invitation(await api(path()+'/invite',{})))
$('revoke').onclick=()=>modal('Отозвать доступ',client.name+' · Сеансы завершатся. История сохранится.',[],'Отозвать доступ',async()=>{
  await api(path()+'/revoke',{});await load()
})
$('announce').onclick=()=>modal('Объявление','Увидят все текущие и будущие клиенты.',[['title','Заголовок'],['text','Текст','area',4000]],'Опубликовать для всех',async data=>{
  await api('v1/news',data);await load();show('feed')
})
$('docs').onclick=()=>modal('Публикация из Docs','Получатель · '+client.name+' ('+client.login+'). Проверьте номер документа и адрес '+me.docs+'. Пароль не сохраняется.',[
  ['number','Номер документа в архиве Docs'],['fmt','Формат','format'],['password','Пароль Docs','password',256]],'Опубликовать копию',async data=>{
  $('fields').querySelector('[type=password]').value=''
  await api(path()+'/docs',data);await load()
})
$('flowCode').onclick=async()=>{
  const {code}=await api('v1/flow/code',{})
  modal('Код для заявки','Вставьте код в поле portal вашей анкеты. Код действует один час для одного заказа. Новый код отменяет предыдущий неиспользованный.',[])
  const input=el('input','')
  input.readOnly=true;input.value=code
  $('extra').append(input,button('Скопировать код',async()=>{
    input.select()
    try{await navigator.clipboard.writeText(code);notice('Код скопирован')}
    catch{notice('Скопируйте выделенный код')}
  }))
}
$('attach').onclick=()=>modal('Привязать заказ','Получатель · '+client.name+' ('+client.login+'). Сверьте ID и клиента в CRM перед публикацией.',[
  ['oid','UUID заказа в CRM'],['title','Название для клиента']],'Привязать',async data=>{
  await api(path()+'/orders',data);await load()
})
$('ask').onclick=()=>modal('Написать в поддержку','В Desk будут переданы имя, контакт из профиля и вопрос.',[
  ['subject','Тема'],['text','Сообщение','area',4000]],'Отправить в Desk',async data=>{
  await api(path()+'/tickets',data);await load()
})
async function save(route,filename){
  const blob=await api(route,null,true)
  const a=el('a','');a.href=URL.createObjectURL(blob);a.download=filename;a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
function show(next){
  tab=next
  document.querySelectorAll('#room section').forEach(n=>n.hidden=n.id!==tab)
  document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab))
  if(tab==='chat')$('messages').scrollTop=$('messages').scrollHeight
  const incoming=room?.items.find(i=>i.kind==='message'&&i.author!==me.uid)
  const read=me.uid?room?.customerRead:room?.teamRead
  const url=client&&path()
  observeRead(tab==='chat'&&incoming?.id>read?$('messages').querySelector('[data-id="'+incoming.id+'"]'):null,
    'message-'+incoming?.id,async()=>{
      await api(url+'/read',{last:incoming.id})
      realtime?.update()
    })
}
let checking=false,cursor=0
async function checkOrders(){
  if(checking||tab!=='orders'||document.hidden||!client||!me.services.crm||!room.orders.length)return
  checking=true
  const url=path(),orders=room.orders
  let failed=0
  try{
    for(let i=0;i<Math.min(5,orders.length);i++){
      if(document.hidden||tab!=='orders'||!client||path()!==url)return
      const order=orders[cursor++%orders.length]
      try{await api(url+'/orders/'+order.id,{})}catch{failed++}
    }
    if(client&&path()===url){
      $('orderCheck').textContent=failed?'Часть заказов не обновилась. Показаны сохранённые этапы.':'Проверяем до 5 заказов каждые 60 секунд, пока вкладка открыта.'
      await load()
    }
  }finally{checking=false}
}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{
  show(b.dataset.tab)
  if(tab==='orders')checkOrders()
})
setInterval(checkOrders,60000)
async function publishOrder(url,o){
  const recipient=client.name+' ('+client.login+')'
  const route=url+'/orders/'+o.id+'/documents'
  const {items}=await api(route)
  if(!client||path()!==url||$('modal').open)return
  if(!items.length)return notice('Для этого заказа пока нет документов из Docs')
  modal('Передать PDF',o.title+' → '+recipient+'. Сверьте номер документа и получателя.',[])
  for(const doc of items){
    const row=el('div','','entry')
    const send=button('Передать',async()=>{
      if(!confirm(doc.number+' · '+doc.title+' → '+recipient+'?'))return
      send.disabled=true
      try{
        await api(route,{document:doc.id,number:doc.number})
        if(row.isConnected)$('modal').close()
        notice('PDF передан · '+recipient)
        await load()
      }finally{send.disabled=false}
    })
    row.append(el('div',doc.number+' · '+doc.title),send)
    $('extra').append(row)
  }
}
function clients(){
  const target=$('clients');target.replaceChildren()
  for(const c of me.clients){
    if(!(c.name+' '+c.login).toLowerCase().includes($('search').value.toLowerCase()))continue
    const b=button('',()=>load(c.id),'person'+(client?.id===c.id?' active':''))
    b.append(el('strong',c.name),el('small',c.login+' · '+names[c.state]))
    if(c.unread)b.append(el('b',c.unread))
    target.append(b)
  }
}
$('search').oninput=clients
function entry(target,title,sub,text,actions=[],fresh=false){
  const row=el('div','','entry'+(fresh?' fresh':'')),info=el('div',''),controls=el('div','','row')
  info.append(el('strong',title),el('small',sub))
  if(text)info.append(el('div',text,'text'))
  controls.append(...actions);row.append(info,controls);$(target).append(row)
}
let supportLive
const observeSupport=readObserver()
$('modal').addEventListener('close',()=>{
  supportLive?.stop();supportLive=null;observeSupport(null)
  $('modal').classList.remove('dialogue')
})
async function ticket(t){
  const cid=client.id,url=path(cid)+'/tickets/'+t.id
  let data=await api(url),step=0
  if(cid!==client?.id||$('modal').open)return
  modal('#'+t.remote+' · '+t.subject,stages[data.status],me.uid?[['text','Ваш ответ','area',4000]]:[],'Отправить',me.uid?async body=>{
    const result=await api(url,body)
    step++;data=result
    $('action').reset();render(true)
    return false
  }:null)
  $('modal').classList.add('dialogue')
  const container=$('extra')
  function render(force=false){
    const top=container.scrollTop
    const follow=force||container.scrollHeight-top-container.clientHeight<50
    container.replaceChildren()
    $('hint').textContent=stages[data.status]
    const slot=room.tickets.find(x=>x.id===t.id)
    if(slot&&slot.status!==data.status){
      slot.status=data.status;draw()
    }
    let incoming
    for(const m of data.messages){
      const bubble=el('article','',m.kind==='client'?'mine':'')
      bubble.append(el('small',m.author+' · '+date(m.created)),el('div',m.body,'text'))
      if(m.filename)bubble.append(button('↓ '+m.filename,()=>save(url+'/files/'+m.id,m.filename)))
      if(m.kind==='client'&&data.teamRead!=null)bubble.append(el('small',m.id<=data.teamRead?'✓✓ Прочитано':'✓ Отправлено','receipt'))
      if(m.kind==='reply'&&m.id>data.customerRead)incoming={bubble,id:m.id}
      container.append(bubble)
    }
    container.scrollTop=follow?container.scrollHeight:top
    observeSupport(me.uid&&data.customerRead!=null?incoming?.bubble:null,url+incoming?.id,async()=>{
      await api(url+'/read',{last:incoming.id})
    })
  }
  render(true)
  if(!me.uid)return
  const root=el('div','')
  $('hint').after(root)
  $('modal').addEventListener('close',()=>root.remove(),{once:true})
  supportLive=liveChat({root,room:t.remote,team:false,url:'/api/live/desk/'+t.id,alerts:false,onNotify:()=>realtime.notify(),
    hello:()=>({token:sessionStorage.getItem('portal')}),
    refresh:async()=>{
      const n=++step,next=await api(url)
      if(!root.isConnected||n!==step||!$('modal').open)return
      data=next;render()
    }})
  $('fields').querySelector('textarea').oninput=e=>{if(e.target.value)supportLive?.type()}
}
function draw(){
  const id=client.id,url=path()
  const pane=$('messages'),top=pane.scrollTop
  const follow=pane.dataset.cid!==String(id)||pane.scrollHeight-top-pane.clientHeight<52
  pane.dataset.cid=id
  realtime?.watch(id)
  const read=me.uid?room.customerRead:room.teamRead
  const other=me.uid?room.teamRead:room.customerRead
  const count=room.items.filter(i=>i.kind==='message'&&i.author!==me.uid&&i.id>read).length
  document.querySelector('[data-tab=chat]').textContent='Переписка'+(count?' · '+count:'')
  $('name').textContent=me.uid?'Личный кабинет':client.name
  $('info').textContent=me.uid?'Добро пожаловать, '+client.name:[client.login,client.contact,client.state==='pending'&&client.expires<Date.now()/1000?'Приглашение истекло':names[client.state]].filter(Boolean).join(' · ')
  $('access').hidden=!!me.uid;$('revoke').hidden=client.state==='disabled'
  $('badge').textContent=client.unread||'';$('seen').hidden=!client.unread
  $('docs').hidden=!!me.uid||!me.services.docs
  $('ask').hidden=!me.uid||!me.services.desk
  $('flowCode').hidden=!me.uid||!me.flow
  $('attach').hidden=!!me.uid||!me.services.crm
  $('uploadButton').textContent=me.uid?'Передать компании':'Опубликовать клиенту'
  for(const [name,available] of [['orders',me.services.crm||room.orders.length],['support',me.services.desk||room.tickets.length]]){
    document.querySelector('[data-tab='+name+']').hidden=!available
    if(!available&&tab===name)tab='feed'
  }
  const expanded=new Set(Array.from($('orderList').querySelectorAll('details[open]'),d=>d.dataset.order))
  for(const target of ['timeline','documents','messages','orderList','ticketList'])$(target).replaceChildren()
  for(const item of room.items){
    const author=item.author?client.name:'Компания'
    const fresh=item.id>room.seen&&item.author!==me.uid&&(item.kind!=='message'||item.id>read)
    const actions=[]
    if(item.filename&&!item.removed)actions.push(button('↓ Скачать',()=>save('v1/files/'+item.id,item.filename)))
    if(!me.uid&&!item.author&&!item.removed&&['news','file'].includes(item.kind)){
      actions.push(button('Отозвать',async()=>{
        if(!confirm(item.kind==='news'?'Скрыть объявление у всех клиентов?':'Отозвать этот файл? Скачанные копии останутся у получателя.'))return
        await api('v1/items/'+item.id+'/withdraw',{});await load()
      }))
    }
    const sub=[author,date(item.created),item.size?Math.ceil(item.size/1024)+' КБ':'',item.removed?'Отозвано '+date(item.removed):''].filter(Boolean).join(' · ')
    entry('timeline',item.title,sub,item.body,item.kind==='file'?[button('К файлам',()=>show('files'))]:actions,fresh)
    $('timeline').lastElementChild.id='activity-'+item.id
    if(item.kind==='file')entry('documents',item.title,sub,'',actions,fresh)
    if(item.kind==='message'){
      const bubble=el('article','',item.author===me.uid?'mine':'')
      bubble.dataset.id=item.id
      bubble.append(el('small',sub),el('div',item.body,'text'))
      if(item.author===me.uid)bubble.append(el('small',item.id<=other?'✓✓ Прочитано':'✓ Отправлено','receipt'))
      $('messages').prepend(bubble)
    }
  }
  if(!me.services.crm)$('orderCheck').textContent='CRM отключена. Показаны сохранённые этапы.'
  for(const o of room.orders){

    const buttons=[]
    if(me.services.crm)buttons.push(button('Обновить этап',async()=>{await api(url+'/orders/'+o.id,{});await load()}))
    if(!me.uid&&me.services.crm)buttons.push(button('Передать PDF',()=>publishOrder(url,o)))
    for(const id of o.files){
      const file=room.items.find(f=>f.id===id)
      if(file)buttons.push(button('↓ '+file.title,()=>save('v1/files/'+id,file.filename)))
    }
    if(!me.uid)buttons.push(button('Отвязать',async()=>{
      if(confirm('Скрыть заказ и отозвать переданные через него PDF? Скачанные копии останутся у клиента.')){await api(url+'/orders/'+o.id+'/detach',{});await load()}
    }))
    entry('orderList',o.title,o.oid+' · '+date(o.updated),stages[o.stage]||o.stage,buttons)
    const details=el('details','')
    details.dataset.order=String(o.id)
    details.open=expanded.has(details.dataset.order)
    details.append(el('summary','История этапов в кабинете'))
    for(const h of o.history)details.append(el('small',date(h.observed)+' · '+(stages[h.stage]||h.stage)))
    $('orderList').lastChild.firstChild.append(details)
  }
  for(const t of room.tickets)entry('ticketList','#'+t.remote+' · '+t.subject,date(t.updated),stages[t.status],me.services.desk?[button('Переписка',()=>ticket(t))]:[])
  for(const [key,text] of Object.entries({timeline:'Здесь появятся публикации и сообщения.',documents:'Загруженных документов пока нет.',messages:'Начните переписку.',orderList:'Нет привязанных заказов.',ticketList:'Обращений пока нет.'})){
    if(!$(key).children.length)$(key).append(el('p',text,'blank'))
  }
  show(tab)
  if(!follow)pane.scrollTop=top
}
const drafts=new Map()
const activity=location.hash.match(/^#activity=(\d+)\.(\d+)$/)
let selectedId=Number(activity?.[1])||undefined
async function load(id=selectedId){
  selectedId=id
  const step=++sequence
  const data=await api('v1/me')
  const target=data.clients.find(c=>c.id===id)||data.clients[0]
  const detail=target?await api(path(target.id)):null
  if(step!==sequence)return
  if(client?.id!==target?.id){
    const input=$('send').elements.text
    if(client)drafts.set(client.id,input.value)
    $('send').reset();$('upload').reset();tab='feed'
    input.value=drafts.get(target?.id)||''
  }
  selectedId=target?.id
  me=data;client=target;room=detail
  $('auth').hidden=true;$('app').hidden=false
  $('version').textContent='v'+me.version;$('role').textContent=me.uid?'Клиент':'Администратор'
  $('admin').hidden=!!me.uid;$('profile').hidden=!me.uid
  $('room').hidden=!client;$('empty').hidden=!!client
  if(!realtime)realtime=liveChat({team:!me.uid,root:$('room'),room:client?.id||null,
    hello:()=>({token:sessionStorage.getItem('portal')}),refresh:()=>load()})
  if(me.uid){
    $('avatar').textContent=client.name.slice(0,1).toUpperCase()
    $('myName').textContent=client.name;$('myLogin').textContent=client.login
    if(document.activeElement!==$('contact'))$('contact').value=client.contact
  }else clients()
  if(client)draw()
  if(activity&&location.hash===activity[0]&&client?.id===Number(activity[1])){
    history.replaceState(null,'','/')
    const row=$('activity-'+activity[2])
    if(row){row.tabIndex=-1;row.focus();row.scrollIntoView({block:'center'})}
  }
}
$('seen').onclick=async()=>{await api(path()+'/seen',{last:room.items[0].id});await load()}
submit('edit',async data=>{await api(path()+'/profile',data);await load();notice('Контакт сохранён')})
submit('send',async(data,form)=>{
  const id=client.id
  await api(path(id)+'/messages',data)
  if(drafts.get(id)===data.text)drafts.delete(id)
  if(client?.id===id&&form.elements.text.value===data.text)form.reset()
  await load()
})
submit('upload',async(_,form)=>{
  const url=path(),file=$('file').files[0]
  if(!file?.size||file.size>10485760)return notice('Выберите непустой файл до 10 МиБ')
  if(!confirm('Передать '+file.name+' → '+(me.uid?'Компания':client.name+' ('+client.login+')')+'?'))return
  const data=await new Promise((ok,fail)=>{
    const reader=new FileReader()
    reader.onload=()=>ok(reader.result.split(',')[1]);reader.onerror=fail;reader.readAsDataURL(file)
  })
  await api(url+'/files',{filename:file.name,data});form.reset();await load()
})
function authorize(token){
  credentials={Authorization:'Bearer '+token};sessionStorage.setItem('portal',token)
}
submit('login',async(data,form)=>{
  form.reset();authorize((await api('login',data)).token);await load()
})
const invite=location.hash.match(/^#invite=([a-zA-Z0-9_-]+)$/)?.[1]
window.onhashchange=()=>location.reload()
submit('activate',async(data,form)=>{
  if(data.password!==data.again)return notice('Пароли не совпадают')
  authorize((await api('activate',{key:invite,password:data.password})).token)
  form.reset();history.replaceState(null,'','/');await load()
})
$('logout').onclick=async()=>{
  try{await api('logout',{})}finally{sessionStorage.removeItem('portal');location.replace('/')}
}
if(invite)$('activate').hidden=false
else if(sessionStorage.getItem('portal')){authorize(sessionStorage.getItem('portal'));load()}
else $('login').hidden=false
$('send').querySelector('textarea').oninput=e=>{if(e.target.value)realtime?.type()}
