// Transparent, click-through HUD. Only the trailing three dots animate.
const labels={recognize:'音声認識中',think:'考え中',tool:'ツール処理中',board:'ボードの内容を作成中',board_read:'ボードの内容を確認中',motion:'モーションを生成中',answer:'回答を準備中',error:'応答エラー'};
const thoughts=['うーん','えーと','そうですねぇ','ちょっと考え中','どうかな'];
export function statusFontSize(headPixels){
    return Math.max(11,Math.min(28,18*Math.sqrt(Math.max(1,Number(headPixels)||60)/60)));
}
export function createRealtimeStatus(random=Math.random){
    const hud=document.createElement('div');hud.id='realtime-status';
    hud.setAttribute('aria-hidden','true');
    const line=document.createElement('div'), label=document.createElement('span');line.append(label);
    const dots=document.createElement('span');dots.className='status-dots';
    for(let i=0;i<3;i++){const dot=document.createElement('span');dot.textContent='.';dot.style.animationDelay=`${i*.2}s`;dots.append(dot);}
    line.append(dots);
    hud.append(line);document.body.append(hud);
    let phase='',start=0,position=null,lastThought=null;
    function chooseThought(){
        const candidates=thoughts.filter(t=>t!==lastThought);
        lastThought=candidates[Math.floor(random()*candidates.length)];
        return lastThought;
    }
    function set(value,seconds=0){
        const previous=phase;
        phase=Object.hasOwn(labels,value)?value:'';
        start=performance.now()-Math.max(0,Number(seconds)||0)*1000;
        // Keep the last complete label during fade-out; never show dots alone.
        if(!phase){hud.classList.remove('visible');position=null;return;}
        if(phase==='think'){
            if(previous!=='think')label.textContent=chooseThought();
        }else label.textContent=labels[phase];
        hud.dataset.phase=phase;
    }
    function update(anchor,dt){
        const seconds=Math.max(0,(performance.now()-start)/1000);
        const visible=!!phase&&!!anchor&&seconds>=(phase==='error'?0:1)&&(phase!=='error'||seconds<4);
        if(!visible){hud.classList.remove('visible');position=null;return;}
        const font=statusFontSize(anchor.headPixels);hud.style.fontSize=`${font}px`;
        const half=hud.offsetWidth/2, height=hud.offsetHeight;
        const x=Math.max(half+4,Math.min(innerWidth-half-4,anchor.x));
        const y=Math.max(height+4,Math.min(innerHeight-4,anchor.y-font*.67));
        if(!position||Math.hypot(x-position.x,y-position.y)>100)position={x,y};
        else{const f=1-Math.exp(-dt*15);position.x+=(x-position.x)*f;position.y+=(y-position.y)*f;}
        hud.style.left=`${position.x}px`;hud.style.top=`${position.y}px`;hud.classList.add('visible');
    }
    return {set,update};
}
