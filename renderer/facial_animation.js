// Facial animation belongs to a renderer instance, not an individual VRM model.
export class FacialAnimation {
    constructor(){
        this.blinkAt=3;this.blinkStart=-10;
        this.mouth=0;this.mouthTarget=0;this.lastAudio=0;
        this.resetExpressions();
    }
    resetExpressions(){this.expression={};this.emotional={};this.transition=null;}
    setExpression(name,value){this.expression[name]=value;}
    setMouth(value,time){this.mouthTarget=value;this.lastAudio=time;}
    changeEmotion(name,value,duration,fadeIn,fadeOut,time){
        this.transition={from:{...this.emotional},name,value,start:time,fadeIn,duration,fadeOut};
    }
    updateEmotion(time,animated,apply){
        if(!this.transition)return;
        const e=this.transition,t=time-e.start;
        const f=e.fadeIn?Math.min(1,t/e.fadeIn):1;
        const decay=t<=e.fadeIn+e.duration?1:Math.max(0,1-(t-e.fadeIn-e.duration)/Math.max(.001,e.fadeOut));
        const keys=new Set([...Object.keys(e.from),...Object.keys(this.emotional),e.name]);
        for(const n of keys){
            if(n==='neutral')continue;
            this.emotional[n]=((e.from[n]||0)*(1-f)+(n===e.name?e.value*f:0))*decay;
            if(!animated(n))apply(n,Math.max(this.expression[n]||0,this.emotional[n]));
        }
        if(decay===0){this.emotional={};this.transition=null;}
    }
    get active(){return !!this.transition||this.mouthTarget>.005||this.mouth>.005;}
    update(time,dt,auto,animated,apply){
        if(time>this.blinkAt){this.blinkStart=time;this.blinkAt=time+3+Math.random()*4;}
        for(const [n,v] of Object.entries(this.expression))if(!animated(n))apply(n,v);
        this.updateEmotion(time,animated,apply);
        if(auto)apply('blink',Math.max(this.expression.blink||0,Math.max(0,1-Math.abs((time-this.blinkStart)-.09)/.09)));
        if(time-this.lastAudio>.15)this.mouthTarget=0;
        this.mouth+=(this.mouthTarget-this.mouth)*Math.min(1,dt*18);
        apply('aa',Math.max(this.expression.aa||0,this.mouth));
    }
}
