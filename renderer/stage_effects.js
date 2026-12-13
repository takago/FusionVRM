// Bounded floor-space trail and per-foot landing detector. No extra timers.
export class MovementTrail {
    constructor(capacity=600,spacing=.06,maxJump=1.5){
        this.capacity=capacity;this.spacing=spacing;this.maxJump=maxJump;
        this.positions=new Float32Array(capacity*6);this.clear();
    }
    clear(){this.count=0;this.next=0;this.last=null;}
    break(){this.last=null;}
    sample(x,z){
        if(!Number.isFinite(x)||!Number.isFinite(z)){this.break();return false;}
        if(!this.last){this.last={x,z};return false;}
        const distance=Math.hypot(x-this.last.x,z-this.last.z);
        if(distance>this.maxJump){this.last={x,z};return false;}
        if(distance<this.spacing)return false;
        const i=this.next*6,p=this.positions;
        p[i]=this.last.x;p[i+1]=.012;p[i+2]=this.last.z;p[i+3]=x;p[i+4]=.012;p[i+5]=z;
        this.last.x=x;this.last.z=z;
        this.next=(this.next+1)%this.capacity;this.count=Math.min(this.capacity,this.count+1);return true;
    }
}

// Foot joint heights, not the mesh sole, are compared with a calibrated rest
// height. Hysteresis requires a real lift and descent before another landing.
export class FootContact {
    constructor(restHeight){this.floor=restHeight;this.previous=restHeight;this.lifted=false;this.cooldown=0;}
    sample(height,dt){
        if(!Number.isFinite(height)||!Number.isFinite(dt)||dt<0)return false;
        this.cooldown=Math.max(0,this.cooldown-dt);
        const descending=height<this.previous;this.previous=height;
        this.floor=Math.min(this.floor,height);
        const lift=height-this.floor;
        if(lift>=.032)this.lifted=true;
        if(this.lifted&&descending&&lift<=.018){
            this.lifted=false;if(this.cooldown===0){this.cooldown=.16;return true;}
        }
        return false;
    }
}
