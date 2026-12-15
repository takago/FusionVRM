// Transparent, click-through HUD. Plain text only; comic animation is CSS.
const labels={retry:'やり直しています',tool_failed:'ツール実行に失敗しました',listen:'聴いています',recognize:'音声を認識中',think:'考え中',tool:'ツール処理中',board:'ボードの内容を作成中',board_read:'ボードの内容を確認中',motion:'モーションを生成中',answer:'回答を準備中',error:'応答エラー'};
const thoughts=['うーん','えーと','そうですねぇ','ちょっと考え中','どうかな'];
export function statusFontSize(headPixels){
    return Math.max(11,Math.min(28,18*Math.sqrt(Math.max(1,Number(headPixels)||60)/60)));
}
export function createRealtimeStatus(random=Math.random, clock=()=>performance.now()){
    const hud=document.createElement('div');hud.id='realtime-status';hud.setAttribute('aria-hidden','true');
    const line=document.createElement('div'),label=document.createElement('span');line.append(label);
    const dots=document.createElement('span');dots.className='status-dots';
    for(let i=0;i<3;i++){const dot=document.createElement('span');dot.textContent='.';dot.style.animationDelay=`${i*.2}s`;dots.append(dot);}
    const supplemental=document.createElement('span');supplemental.className='notice-secondary';supplemental.hidden=true;
    line.append(dots,supplemental);hud.append(line);document.body.append(hud);
    let phase='',start=0,position=null,lastThought=null,statusText='',notice=null,notification='',hoverText='',activity='' ;
    function chooseThought(){const candidates=thoughts.filter(t=>t!==lastThought);lastThought=candidates[Math.floor(random()*candidates.length)];return lastThought;}
    function current(){
        const seconds=Math.max(0,(clock()-start)/1000);
        if(notice&&clock()>=notice.until)notice=null;
        if(phase==='error'&&seconds<4)return {phase,text:statusText,ready:true};
        if(notification&&!['listen','recognize','tool_failed'].includes(phase))return {phase:notification.startsWith('⚠')?'critical':'notification',text:notification,ready:true};
        if(activity&&!['listen','recognize','tool_failed'].includes(phase))return {phase:'activity',text:activity,ready:true};
        if(notice)return {phase:notice.style,text:notice.text,ready:true};
        if(hoverText&&['think','answer','tool','board','board_read','motion','retry'].includes(phase))return {phase:'count',text:hoverText,ready:true};
        return phase&&phase!=='error'?{phase,text:statusText,ready:['listen','recognize','retry','tool_failed'].includes(phase)||seconds>=1}:null;
    }
    function paint(value){
        if(!value){hud.classList.remove('visible');position=null;return;}
        const extra=['listen','recognize','error','tool_failed'].includes(value.phase)?(notification||activity):'';
        if(supplemental.hidden!==!extra)supplemental.hidden=!extra;
        if(supplemental.textContent!==extra)supplemental.textContent=extra;
        const critical=extra.startsWith('⚠')?'yes':'no';if(supplemental.dataset.critical!==critical)supplemental.dataset.critical=critical;
        if(label.textContent!==value.text)label.textContent=value.text;
        if(hud.dataset.phase!==value.phase)hud.dataset.phase=value.phase;
    }
    function set(value,seconds=0){
        const previous=phase;phase=Object.hasOwn(labels,value)?value:'';
        start=clock()-Math.max(0,Number(seconds)||0)*1000;
        if(['listen','recognize','retry','tool_failed','error'].includes(phase))notice=null;
        if(phase==='think'){if(previous!=='think')statusText=chooseThought();}
        else if(phase)statusText=labels[phase];
        paint(current());
    }
    function message(text,duration=5,style='normal'){
        if(typeof text!=='string'||!text.trim()||Array.from(text).length>40||!Number.isFinite(duration)||duration<1||duration>15||!['normal','summary','comic'].includes(style))throw Error('invalid head message');
        notice={text,style,until:clock()+duration*1000};paint(current());
    }
    // Ambient text never occupies the regular notice slot.
    let remark=null, pose=null;
    function showRemark(text){
        if(current())return false;
        remark={phase:'normal',text,ready:true,until:clock()+2500};
        return true;
    }
    function update(anchor,dt,resting=false){
        const active=current();
        if(active || !resting || (remark && clock()>=remark.until))remark=null;
        const value=active || remark || pose;
        paint(value);
        if(!value?.ready||!anchor){hud.classList.remove('visible');position=null;return;}
        const font=statusFontSize(anchor.headPixels)*(value.phase==='comic'?1.15:1);hud.style.fontSize=`${font}px`;
        const half=hud.offsetWidth/2,height=hud.offsetHeight;
        const x=Math.max(half+4,Math.min(innerWidth-half-4,anchor.x));
        const y=Math.max(height+4,Math.min(innerHeight-4,anchor.y-font*.67));
        if(!position||Math.hypot(x-position.x,y-position.y)>100)position={x,y};
        else{const f=1-Math.exp(-dt*15);position.x+=(x-position.x)*f;position.y+=(y-position.y)*f;}
        hud.style.left=`${position.x}px`;hud.style.top=`${position.y}px`;hud.classList.add('visible');
    }
    return {set,message,showRemark,update,
        pose(text){pose=text?{phase:'summary',text,ready:true}:null;},notice:value=>{notification=value;},hover:value=>{hoverText=value;},activity:value=>{activity=value;}};
}
