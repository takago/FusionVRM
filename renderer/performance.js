// Rendering frequency is independent of simulation and audio updates.
export class FramePacer {
    constructor(){this.next=0;this.rate=null;this.last=null;}
    invalidate(){this.rate=null;}
    due(now,fps){
        if(fps===0 || this.rate!==fps || now+1>=this.next){
            const period=fps?1000/fps:0;
            this.next=this.rate!==fps||now-this.next>period?now+period:this.next+period;
            this.rate=fps;
            this.delta=this.last===null?1/60:Math.min(.1,Math.max(0,(now-this.last)/1000));
            this.last=now;
            return true;
        }
        return false;
    }
}
export class FloorMaskCache {
    constructor(){this.key=null;this.rects=[];this.hit=false;}
    get(key,w,h,test){
        this.hit=this.key!==null&&key===this.key;
        if(!this.hit){
            this.rects=maskRuns(w,h,test,false);
            this.key=key;
        }
        return this.rects;
    }
    clear(){this.key=null;this.rects=[];}
}
// Same row-wise pixel coverage as the previous mask, coalesced vertically.
export function maskRuns(w,h,opaque,pad=false){
    const rects=[];
    let previous=new Map(),current=new Map();
    for(let y=0;y<h;y++){
        current.clear();
        let start=-1;
        for(let x=0;x<=w;x++){
            const on=x<w&&opaque(x,y);
            if(on&&start<0)start=x;
            if(!on&&start>=0){
                const a=Math.max(0,start-(pad?1:0)), b=Math.min(w,x+(pad?1:0));
                const key=a*(w+1)+b;
                let rect=previous.get(key);
                if(rect){rect[3]++;}
                else{rect=[a,y,b-a,1];rects.push(rect);}
                current.set(key,rect);start=-1;
            }
        }
        [previous,current]=[current,previous];
    }
    return rects;
}
export class Metrics {
    constructor(){this.enabled=false;this.reset(0);}
    reset(now){this.start=now;this.frames=0;this.ticks=0;this.render=0;this.masks=0;this.mask=0;this.floorHits=0;this.floorMisses=0;this.bytes=0;}
    configure(enabled,now){if(this.enabled!==enabled){this.enabled=enabled;this.reset(now);}}
    sample(now){
        const elapsed=(now-this.start)/1000;
        if(!this.enabled||elapsed<10)return null;
        const result={seconds:elapsed,fps:this.frames/elapsed,simulation_hz:this.ticks/elapsed,render_ms:this.render/Math.max(1,this.frames),mask_ms:this.mask/Math.max(1,this.masks),mask_hz:this.masks/elapsed,floor_hits:this.floorHits,floor_misses:this.floorMisses,mask_bytes_s:this.bytes/elapsed};
        this.reset(now);return result;
    }
}

// Convert pointer coordinates once, rather than once per input rectangle.
export function containsMaskPoint(mask,point,width,height){
    const px=point.x*mask.w/width,py=point.y*mask.h/height;
    return mask.rects.some(([x,y,w,h])=>px>=x&&px<x+w&&py>=y&&py<y+h);
}
