// Constant-force pulses on entry and pointer displacement, never on pointer velocity.
export const PULSE_SECONDS=.15, END_SECONDS=1.8, FADE_SECONDS=.45;
export const REPEAT_MS=150, MOVE_PIXELS=3, LEAVE_MS=180;
export const DEFAULT_PHYSICS={enabled:false,force:10,softness:-2.7,damping:.04};
export function physicsOptions(c={}){
    const bound=(v,d,lo,hi)=>Number.isFinite(v)?Math.max(lo,Math.min(hi,v)):d;
    return {enabled:c.enabled===true,force:bound(c.force,DEFAULT_PHYSICS.force,5,150),softness:bound(c.softness,DEFAULT_PHYSICS.softness,-5,-1.5),damping:bound(c.damping,DEFAULT_PHYSICS.damping,.01,.15)};
}
export class ContactPulse {
    constructor(){this.reset();}
    reset(){this.region=null;this.point=null;this.absentSince=null;this.last=-Infinity;}
    update(region,now,eligible,point){
        if(!eligible){this.region=null;this.point=null;this.absentSince=null;return false;}
        const validPoint=Number.isFinite(point?.x)&&Number.isFinite(point?.y);
        if(!region||!validPoint){
            // A moving silhouette can lose the hit under a stationary pointer.
            // Do not interpret that as a new touch on the next frame.
            if(validPoint&&this.point&&Math.hypot(point.x-this.point.x,point.y-this.point.y)<MOVE_PIXELS){this.absentSince=null;return false;}
            if(this.absentSince===null)this.absentSince=now;
            if(now-this.absentSince>=LEAVE_MS){this.region=null;this.point=null;}
            return false;
        }
        // Handle leaving even if the next frame after the gap already hits a body.
        if(this.absentSince!==null&&now-this.absentSince>=LEAVE_MS){this.region=null;this.point=null;}
        this.absentSince=null;
        // Compare against the last accepted pointer position, not the moving mesh.
        // Small displacements accumulate; a stationary cursor cannot retrigger
        // merely because the avatar or camera moves beneath it.
        const moved=this.point&&Math.hypot(point.x-this.point.x,point.y-this.point.y)>=MOVE_PIXELS;
        if(this.region!==null&&!moved)return false;
        if(now-this.last<REPEAT_MS)return false;
        this.region=region;this.point={x:point.x,y:point.y};this.last=now;return true;
    }
}
export function pulseWeight(t){return Math.max(0,Math.min(1,(END_SECONDS-t)/FADE_SECONDS));}
