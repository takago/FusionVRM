// One-shot, renderer-local transition. Clock updates for the incoming scene
// are held until it is actually installed; the render/pose loop never stops.
export class DirectorFade {
    constructor({opacity,apply,clock,schedule=(fn,ms)=>setTimeout(fn,ms),cancel=id=>clearTimeout(id)}) {
        Object.assign(this,{opacity,apply,clock,schedule,cancel});
        this.phase='idle';this.timer=null;this.pending=null;this.latestClock=null;
    }
    setScene(scene,fade=false) {
        if(this.phase==='out') {this.pending=scene;this.latestClock=null;return;}
        if(!fade){this.apply(scene);return;}
        if(this.timer!==null)this.cancel(this.timer);
        this.pending=scene;this.latestClock=null;this.phase='out';this.opacity(1);
        this.timer=this.schedule(()=>{
            this.timer=null;this.phase='in';
            try{this.apply(this.pending);if(this.latestClock)this.clock(this.latestClock);}
            finally{
                this.pending=null;this.latestClock=null;this.opacity(0);
                this.timer=this.schedule(()=>{this.timer=null;this.phase='idle';},500);
            }
        },500);
    }
    setClock(value) {
        if(this.phase==='out')this.latestClock=value;
        else this.clock(value);
    }
    reset() {
        if(this.timer!==null)this.cancel(this.timer);
        try{
            if(this.phase==='out'){this.apply(this.pending);if(this.latestClock)this.clock(this.latestClock);}
        }finally{
            this.timer=null;this.phase='idle';this.pending=null;this.latestClock=null;this.opacity(0,true);
        }
    }
}
