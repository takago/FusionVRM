// Autonomous walking policy. Keep the scheduler independent of Three.js and
// of the input devices so that a manual/AI action always takes priority.
export const STROLL_DEFAULTS={stroll:false,strollSpeed:.5,strollRadius:3,strollRestMin:3,strollRestMax:15,strollLook:true,strollRemarks:true};
const distance=(a,b)=>Math.hypot(a.x-b.x,a.z-b.z);
export function strollOptions(input={}){
    const number=(k,min,max)=>{const v=Number(input[k]??STROLL_DEFAULTS[k]);return Number.isFinite(v)?Math.max(min,Math.min(max,v)):STROLL_DEFAULTS[k];};
    const min=number('strollRestMin',1,60),max=number('strollRestMax',1,60);
    return {stroll:input.stroll===true,strollSpeed:number('strollSpeed',.3,1.2),strollRadius:number('strollRadius',.5,8),strollRestMin:Math.min(min,max),strollRestMax:Math.max(min,max),strollLook:input.strollLook!==false,strollRemarks:input.strollRemarks!==false};
}
export function chooseStrollTarget(origin,current,radius,allowed=()=>true,random=Math.random){
    // Pick short legs in the circle, not a new circle around every endpoint.
    // Check the entire segment against the desktop screen/floor predicate.
    for(let i=0;i<36;i++){
        const angle=random()*Math.PI*2,step=Math.min(radius,2)*(.35+.65*random());
        const p={x:current.x+step*Math.cos(angle),z:current.z+step*Math.sin(angle)};
        if(distance(origin,p)>radius||distance(current,p)<.25)continue;
        if([0,.25,.5,.75,1].every(t=>allowed({x:current.x+(p.x-current.x)*t,z:current.z+(p.z-current.z)*t})))return p;
    }
    return null;
}
const remarks = ['異常なし！','ちょっと休憩','今日も平和だね','次はどこに行こうかな','よいしょっと','ここ，眺めがいいね','ひとやすみ，ひとやすみ','パトロール完了！'];
export function strollRemark(previous, random=Math.random) {
    if(random() >= .5)return '';
    const choices=remarks.filter(text=>text!==previous);
    return choices[Math.floor(random()*choices.length)];
}

export class StrollSchedule {
    constructor(random=Math.random){this.random=random;this.reset();}
    reset(){this.origin=null;this.due=null;this.walking=false;this.restStarted=null;}
    defer(now,seconds=2){this.due=Math.max(this.due??0,now+seconds);this.restStarted=null;}
    finish(now,opts){this.walking=false;this.restStarted=now;this.due=now+opts.strollRestMin+this.random()*(opts.strollRestMax-opts.strollRestMin);}
    next(now,position,opts,allowed){
        if(!opts.stroll||this.walking)return null;
        if(!this.origin){this.origin={x:position.x,z:position.z};}
        if(this.due===null){this.finish(now,opts);return null;}
        if(now<this.due)return null;
        const target=chooseStrollTarget(this.origin,position,opts.strollRadius,allowed,this.random);
        if(!target){this.defer(now,2);return null;}
        this.walking=true;this.restStarted=null;return target;
    }
    look(now){if(this.walking||this.restStarted===null)return 0;const t=now-this.restStarted;return t>=0&&t<3?Math.sin(t*Math.PI*2/3)*.18*Math.sin(t*Math.PI/3):0;}
}
