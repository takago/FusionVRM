// Screen-space bone capsules, gated by the rendered body silhouette.
export function pickRegion(x,y,segments,detail=false){
    let best=null,score=Infinity;
    for(const s of segments){
        const dx=s.b.x-s.a.x,dy=s.b.y-s.a.y;
        const t=Math.max(0,Math.min(1,((x-s.a.x)*dx+(y-s.a.y)*dy)/(dx*dx+dy*dy||1)));
        const d=Math.hypot(x-s.a.x-t*dx,y-s.a.y-t*dy)/s.radius;
        if(d>1)continue;
        const depth=s.a.z+(s.b.z-s.a.z)*t;
        const v=d+.15*depth+(s.bias||0);
        if(v<score){best=detail?s:s.region;score=v;}
    }
    return best;
}
export class TouchDwell {
    constructor(dwell=500,cooldown=3000){this.configure(dwell,cooldown);this.last=-Infinity;this.reset();}
    configure(dwell,cooldown){this.dwell=Number.isFinite(dwell)?Math.max(100,Math.min(2000,dwell)):500;this.cooldown=Number.isFinite(cooldown)?Math.max(0,Math.min(30000,cooldown)):3000;}
    reset(){this.region=null;this.since=null;this.fired=false;}
    update(region,now,available=true){
        if(!region){this.reset();return null;}
        if(region!==this.region){this.region=region;this.since=null;this.fired=false;}
        if(!available){this.since=null;return null;}
        if(this.since===null)this.since=now;
        if(!this.fired&&now-this.since>=this.dwell&&now-this.last>=this.cooldown){this.fired=true;this.last=now;return region;}
        return null;
    }
}
// Cursor affordance is independent of the audio cooldown or API connection.
export function contactCursor(body,dragging,floor){return dragging?'grabbing':body?'grab':floor?'crosshair':'default';}
