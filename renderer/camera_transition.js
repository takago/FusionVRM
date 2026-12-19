// Blend from the last displayed camera, not from the saved free-camera controls.
// Projection matrices share a perspective layout (including asymmetric offsets).
export class CameraTransition {
    constructor(seconds=.5){this.seconds=seconds;this.clear();}
    clear(){this.last=null;this.from=null;}
    remember(camera,first){
        if(!this.last)this.last={position:camera.position.clone(),quaternion:camera.quaternion.clone(),projection:camera.projectionMatrix.clone(),first};
        else {this.last.position.copy(camera.position);this.last.quaternion.copy(camera.quaternion);this.last.projection.copy(camera.projectionMatrix);this.last.first=first;}
    }
    start(time){
        if(this.last)this.from={position:this.last.position.clone(),quaternion:this.last.quaternion.clone(),projection:this.last.projection.clone(),first:this.last.first,time};
    }
    get active(){return this.from!==null;}
    apply(camera,time,pivot,first){
        const from=this.from;if(!from)return false;
        const t=Math.max(0,Math.min(1,(time-from.time)/this.seconds));
        if(t>=1){this.from=null;return false;}
        const w=t*t*(3-2*t),p=camera.position;
        // Outside the avatar, use an arc instead of crossing through its body.
        const a=from.position,b=p.clone(),ax=a.x-pivot.x,az=a.z-pivot.z,bx=b.x-pivot.x,bz=b.z-pivot.z;
        const ar=Math.hypot(ax,az),br=Math.hypot(bx,bz);
        if(!first&&!from.first&&ar>.05&&br>.05){
            const angle=Math.atan2(ax,az),end=Math.atan2(bx,bz),delta=Math.atan2(Math.sin(end-angle),Math.cos(end-angle));
            const r=ar+(br-ar)*w,yaw=angle+delta*w;
            p.set(pivot.x+r*Math.sin(yaw),a.y+(b.y-a.y)*w,pivot.z+r*Math.cos(yaw));
            // Interpolate orientation in the co-rotating frame, so a 180°
            // move never turns the opposite way from the orbital position.
            const up={x:0,y:1,z:0},rot=camera.quaternion.clone();
            const endLocal=camera.quaternion.premultiply(rot.setFromAxisAngle(up,-delta));
            endLocal.slerp(from.quaternion,1-w).premultiply(rot.setFromAxisAngle(up,delta*w));
        }else{
            p.lerp(a,1-w);
            camera.quaternion.slerp(from.quaternion,1-w);
        }
        const dst=camera.projectionMatrix.elements,src=from.projection.elements;
        for(let i=0;i<16;i++)dst[i]=src[i]+(dst[i]-src[i])*w;
        camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
        camera.updateMatrixWorld(true);
        return true;
    }
}
