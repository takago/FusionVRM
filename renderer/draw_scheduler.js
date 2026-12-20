// Only one drawing scheduler is created per page. The experimental timer
// never calls requestAnimationFrame, including at startup. FramePacer still
// decides whether a scheduled callback actually renders a frame.
export function drawMode(value) {
    return value === 'timer' ? 'timer' : 'raf';
}

export class DrawScheduler {
    constructor(draw, mode, {now=()=>performance.now(), raf=fn=>requestAnimationFrame(fn),
                             timer=(fn,delay)=>setTimeout(fn,delay)}={}) {
        this.draw=draw;this.mode=drawMode(mode);this.now=now;
        this.raf=raf;this.timer=timer;this.started=false;
        this.callback=()=>{
            const start=this.mode==='timer'?this.now():0;
            try{this.draw();}
            finally{this.schedule(this.mode==='timer'?Math.max(1,1000/60-(this.now()-start)):undefined);}
        };
    }
    schedule(delay=1000/60) {
        if(this.mode==='timer')this.timer(this.callback,delay);
        else this.raf(this.callback);
    }
    start(){if(this.started)return;this.started=true;this.schedule();}
}
