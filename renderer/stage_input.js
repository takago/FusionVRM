export function deadzone(value,zone=.18){const x=Math.max(-1,Math.min(1,Number(value)||0));return Math.abs(x)<=zone?0:Math.sign(x)*(Math.abs(x)-zone)/(1-zone);}
// Use a circular dead zone and cap diagonal speed to the cardinal maximum.
export function readLeftStick(axes,zone=.18){
    const clamp=v=>Math.max(-1,Math.min(1,Number(v)||0));
    const x=clamp(axes?.[0]),y=-clamp(axes?.[1]),length=Math.hypot(x,y);
    const dead=Math.max(0,Math.min(.99,Number(zone)||0));
    if(length<=dead)return null;
    return {x:x/length,y:y/length,magnitude:(Math.min(1,length)-dead)/(1-dead)};
}
export function readStageInput(keys,pad,zone=.18){
    const a=pad?.axes??[],b=pad?.buttons??[];const pressed=i=>typeof b[i]==='object'?!!b[i]?.pressed:!!b[i];
    const clamp=x=>Math.max(-1,Math.min(1,x));
    const trigger=i=>Math.max(0,Math.min(1,Number(pad?.triggers?.[i-6]??(typeof b[i]==='object'?b[i]?.value??+pressed(i):+pressed(i)))||0));
    return {stick:readLeftStick(a,zone),turn:clamp((keys.has('KeyD')?1:0)-(keys.has('KeyA')?1:0)),forward:clamp((keys.has('KeyW')?1:0)-(keys.has('KeyS')?1:0)),run:keys.has('ShiftLeft')||keys.has('ShiftRight')||pressed(1),yaw:deadzone(a[2],zone),pitch:deadzone(a[3],zone),zoom:deadzone(trigger(7),.02)-deadzone(trigger(6),.02),panX:+pressed(15)-+pressed(14),panY:+pressed(12)-+pressed(13),buttons:Array.from({length:16},(_,i)=>pressed(i))};
}

// Prefer live native input, but allow an active Web Gamepad to replace a neutral
// native device (some virtual or duplicate devices expose no useful events).
export function padActive(pad,zone=.18){
    return !!pad&&((!!readLeftStick(pad.axes,zone)||Array.from(pad.axes??[]).slice(2).some(v=>Math.abs(v)>zone))||Array.from(pad.buttons??[]).some(b=>typeof b==='object'?!!b?.pressed||b?.value>.02:!!b)||Array.from(pad.triggers??[]).some(v=>v>.02));
}
export function padDiagnostic(pad){
    if(!pad)return '';
    const axes=Array.from(pad.axes??[]).slice(0,4).map(v=>Number(v).toFixed(2)).join(', ');
    const buttons=Array.from(pad.buttons??[]).flatMap((b,i)=>(typeof b==='object'?b?.pressed:b)?[i]:[]).join(',');
    return ` | 軸 [${axes}] ボタン [${buttons}]${Number.isFinite(pad.events)?' イベント '+pad.events:''}`;
}
export function selectStagePad(native,browser,focused,age,paused=false){
    if(paused)return null;
    if(native&&age<750){
        if(focused&&padActive(browser)&&!padActive(native))return browser;
        return native;
    }
    return focused?browser:null;
}

// A lateral command should produce steps on a small arc, not a rigid spin.
export function walkingSpeed(turn,forward,run){
    const magnitude=Math.max(Math.abs(forward),.5*Math.abs(turn));
    return magnitude*(run?4:1.4);
}
export const CAMERA_VIEWS=['back','right','left','top','bottom','front'];
export const FRAMINGS=['full','upper','bust','face'];
export function cycleChoice(items,current,delta=1){const i=items.indexOf(current);return items[( (i<0?(delta>0?-1:0):i)+delta+items.length)%items.length];}
export function shortestAngle(from,to){return ((to-from+180)%360+360)%360-180;}
export function presetAngles(mode,front){return {yaw:front+({back:180,right:-90,left:90}[mode]??0),pitch:mode==='top'?89.9:mode==='bottom'?-89.9:mode==='high'?55:12};}
// Require a release before a discrete action, including after disconnect/pause.
export function createButtonEdges(){let previous=null;return (buttons)=>{if(!buttons){previous=null;return ()=>false;}const old=previous;previous=buttons.slice();return i=>!!old&&!old[i]&&!!buttons[i];};}
// One mode change per physical press, shared across desktop/stage transitions.
// Missing/paused samples must never be interpreted as a button release.
export function createModeSwitchLatch(){
    let armed=false;
    return (pad,enabled=true)=>{
        if(!pad||!enabled){armed=false;return false;}
        const b=pad.buttons?.[9];
        if(b===undefined){armed=false;return false;}
        const pressed=typeof b==='object'?!!b?.pressed:!!b;
        if(!pressed){armed=true;return false;}
        if(!armed)return false;
        armed=false;return true;
    };
}
