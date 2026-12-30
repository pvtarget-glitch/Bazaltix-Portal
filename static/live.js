'use strict'
// Message bodies and attachments stay in the authenticated HTTP API.
function liveChat({hello,team,refresh,root,room=null,url='/api/live',alerts=true,onNotify=null}){
  let socket,stopped=false,ready=false,online=false,retries=0,reconnect,timeout,pulse,poll
  let typingTimer,typing=false,lastTyped=0,dirty=false,busy=false,scheduled
  const bar=document.createElement('div')
  bar.className='live-bar'
  const state=document.createElement('small'),peer=document.createElement('span')
  peer.setAttribute('aria-live','polite')
  bar.append(state,peer)
  root.prepend(bar)
  const label=document.title.split(' · ')[0]
  const pref='live.'+document.documentElement.dataset.bz
  const prefs={sound:false,desktop:false}
  try{Object.assign(prefs,JSON.parse(localStorage.getItem(pref)||'{}'))}catch{}
  let audio
  function save(){try{localStorage.setItem(pref,JSON.stringify(prefs))}catch{}}
  function unlock(){
    if(!prefs.sound||!window.AudioContext)return
    audio??=new AudioContext()
    audio.resume().catch(()=>{})
  }
  function beep(){
    if(!audio||audio.state!=='running')return
    const osc=audio.createOscillator(),gain=audio.createGain(),now=audio.currentTime
    osc.frequency.value=740;gain.gain.setValueAtTime(.055,now)
    gain.gain.exponentialRampToValueAtTime(.001,now+.16)
    osc.connect(gain);gain.connect(audio.destination);osc.start();osc.stop(now+.16)
  }
  function notify(){
    if(onNotify)return onNotify()
    if(prefs.sound)beep()
    if(prefs.desktop&&document.hidden&&window.Notification?.permission==='granted'){
      try{
        const alert=new Notification(label,{body:'Новое сообщение',tag:pref,silent:true})
        alert.onclick=()=>{window.focus();alert.close()}
      }catch{}
    }
  }
  if(alerts){
    document.addEventListener('pointerdown',unlock)
    document.addEventListener('keydown',unlock)
    for(const [name,title] of [['sound','Звук'],['desktop','Уведомления']]){
      const b=document.createElement('button')
      b.type='button'
      const render=()=>{
        b.textContent=title+(prefs[name]?' · вкл':' · выкл')
        b.setAttribute('aria-pressed',String(prefs[name]))
      }
      b.onclick=async()=>{
        if(name==='desktop'&&!prefs.desktop){
          try{
            if(!window.Notification||await Notification.requestPermission()!=='granted')throw Error()
          }catch{return notice('Браузер не разрешил уведомления')}
        }
        prefs[name]=!prefs[name];render();save()
        if(name==='sound'&&prefs.sound){unlock();beep()}
      }
      render();bar.append(b)
    }
  }
  function status(){
    state.textContent=ready?'На связи':'Автообновление'
    state.classList.toggle('connected',ready)
    peer.textContent=room&&ready?(typing?'Печатает…':(team?'Клиент':'Поддержка')+(online?' в сети':' не в чате')):''
  }
  function send(data){
    if(socket?.readyState===WebSocket.OPEN)socket.send(JSON.stringify(data))
  }
  function watch(id){
    if(id===room)return
    room=id;online=typing=false;status()
    if(ready&&team)send({type:'watch',room})
  }
  function type(){
    if(!ready||!room||Date.now()-lastTyped<1100)return
    lastTyped=Date.now();send({type:'typing',room})
  }
  function update(){
    dirty=true
    if(busy||scheduled||stopped)return
    scheduled=setTimeout(async()=>{
      scheduled=null;busy=true;dirty=false
      try{await refresh()}catch{if(!stopped)setTimeout(update,3500)}
      finally{busy=false;if(dirty)update()}
    },55)
  }
  function fallback(){
    ready=online=typing=false;status()
    if(!poll)poll=setInterval(()=>{if(!document.hidden)update()},5000)
  }
  function reset(){
    clearTimeout(timeout);clearInterval(pulse)
    if(socket){
      socket.onclose=socket.onmessage=socket.onopen=null
      socket.close();socket=null
    }
  }
  function retry(){
    reset();fallback()
    clearTimeout(reconnect)
    if(!stopped)reconnect=setTimeout(connect,Math.min(30000,800*2**retries++)+Math.random()*350)
  }
  function connect(){
    if(stopped)return
    reset();clearTimeout(reconnect)
    try{socket=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+url)}
    catch{return retry()}
    timeout=setTimeout(retry,8000)
    socket.onopen=()=>send(hello())
    socket.onclose=e=>{
      if(e.code===4401){
        stop()
        refresh().catch(()=>{location.reload()})
      }else retry()
    }
    socket.onmessage=e=>{
      const data=JSON.parse(e.data)
      clearTimeout(timeout);timeout=setTimeout(retry,40000)
      if(data.type==='ready'){
        clearInterval(poll);poll=null;ready=true;retries=0;status()
        if(team)send({type:'watch',room})
        pulse=setInterval(()=>send({type:'ping'}),18000)
        update()
      }else if(data.type==='presence'&&data.room===room){
        online=data.online;if(!online)typing=false;status()
      }else if(data.type==='typing'&&data.room===room){
        clearTimeout(typingTimer);typing=true;status()
        typingTimer=setTimeout(()=>{typing=false;status()},2800)
      }else if(['client','reply','change','read','auth'].includes(data.type)){
        if(data.type===(team?'client':'reply')){
          notify()
          if(data.room===room){typing=false;status()}
        }
        update()
      }
    }
  }
  function resume(){if(!document.hidden){if(!ready)connect();update()}}
  function stop(){
    stopped=true;reset();clearInterval(poll);clearTimeout(typingTimer)
    clearTimeout(reconnect);clearTimeout(scheduled)
    document.removeEventListener('pointerdown',unlock)
    document.removeEventListener('keydown',unlock)
    document.removeEventListener('visibilitychange',resume)
    window.removeEventListener('online',resume)
    bar.remove()
  }
  document.addEventListener('visibilitychange',resume)
  window.addEventListener('online',resume)
  fallback();connect()
  return {watch,type,stop,update,notify}
}

// A receipt requires the latest incoming bubble to be visible in the foreground.
function readObserver(){
  let current=null,pending='',timer
  const io=new IntersectionObserver(check,{threshold:[0,.1,.5,1]})
  function check(){
    clearTimeout(timer)
    const item=current
    if(!item||document.hidden||pending===item.key)return
    timer=setTimeout(async()=>{
      const box=item.node.getBoundingClientRect(),list=item.node.parentElement?.getBoundingClientRect()
      if(item!==current||!list||document.hidden||!box.height||box.bottom>Math.min(innerHeight,list.bottom)+2||
         box.bottom<=Math.max(0,list.top)+4||document.querySelector('dialog[open]')&&!item.node.closest('dialog'))return
      pending=item.key
      try{await item.send()}catch{
        setTimeout(()=>{if(item===current)check()},5000)
      }finally{pending=''}
    },350)
  }
  document.addEventListener('visibilitychange',check)
  document.addEventListener('scroll',check,true)
  document.addEventListener('close',check,true)
  return (node,key,send)=>{
    io.disconnect()
    current=node?{node,key,send}:null
    if(node){io.observe(node);check()}
  }
}

document.addEventListener('keydown',e=>{
  if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing&&!e.repeat&&
     e.target.matches('#message,#send textarea,#modal.dialogue textarea')){
    e.preventDefault()
    e.target.form?.requestSubmit()
  }
})
