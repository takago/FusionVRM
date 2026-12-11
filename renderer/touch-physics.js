import * as THREE from 'three';
import {PhysicsRig} from './touch-physics-rig.js';
import {applyImpulse,scale,fixedSteps} from './physics-forces.js';
import {ContactPulse,physicsOptions,PULSE_SECONDS,END_SECONDS,FADE_SECONDS,pulseWeight} from './physics-pulse.js';
import {bodyRegion} from './touch-bones.js';
const STEP=1/60, MAX_ANGLE=THREE.MathUtils.degToRad(15);
export class TouchPhysics {
    constructor(){this.options=physicsOptions();this.contact=new ContactPulse();this.rig=null;this.active=null;this.acc=0;this.failed=false;}
    configure(options){const next=physicsOptions(options);if(JSON.stringify(next)===JSON.stringify(this.options))return;this.options=next;this.cancel();this.contact.reset();this.failed=false;}
    cancel(){this.rig?.dispose();this.rig=null;this.active=null;this.acc=0;}
    reset(){this.cancel();this.contact.reset();this.failed=false;}
    // Called with the unmodified normalized pose, after animation/gaze evaluation.
    // Returns a restore callback; raw bones retain the physical pose for drawing.
    update(vrm,camera,hover,eligible,dt,now,width,height,overBody=true){
        if(!this.options.enabled||!eligible||!vrm||this.failed){this.cancel();this.contact.update(null,now,false);return null;}
        let baseline=null;
        try{
            if(!overBody&&!this.active){this.contact.update(null,now,true,hover);return null;}
            const hit=overBody&&hover?bodyRegion(vrm,camera,hover.x,hover.y,width,height,true):null;
            const region=hit?.boneName?hit.region:null;
            if(this.contact.update(region,now,true,hover)&&hit){
                vrm.scene.updateWorldMatrix(true,true);
                if(!this.rig)this.rig=new PhysicsRig(vrm,{compliance:10**this.options.softness,damping:this.options.damping,gravity:false,contacts:false,floorContact:false});
                if(!this.active){this.rig.reset();this.acc=0;}
                const entries=this.rig.byName;
                const name=hit.boneName;
                const e=entries.get(name)||entries.get(name.replace('Shoulder','UpperArm'))||(name==='chest'?entries.get('spine'):null);
                if(e?.parent){
                    // Intersect the cursor ray with a plane through the selected body.
                    const ray=new THREE.Raycaster();ray.setFromCamera(new THREE.Vector2(hover.x/width*2-1,1-hover.y/height*2),camera);
                    const center=new THREE.Vector3().fromArray(e.body.p),q=new THREE.Quaternion().fromArray(e.body.q);
                    const dir=ray.ray.direction.clone().normalize();
                    const point=ray.ray.intersectPlane(new THREE.Plane().setFromNormalAndCoplanarPoint(dir,center),new THREE.Vector3())||center.clone();
                    const local=point.sub(center).applyQuaternion(q.clone().invert());
                    local.clampLength(0,Math.max(e.radius,e.length*.6));
                    // Avoid a zero lever arm for clicks near the segment center.
                    if(local.length()<e.radius*.25){const axis=e.segmentLocal.clone();if(axis.lengthSq()<1e-8)axis.set(0,1,0);local.copy(axis.normalize().multiplyScalar(e.radius*.6));}
                    // Replace the force target, never stack impulses or reset a running rig.
                    // Preserve the current blend weight when restarting during recovery.
                    const gain=this.active?this.active.gain:1;
                    this.active={entry:e,local:local.toArray(),direction:dir.toArray(),elapsed:0,gain};
                }else if(!this.active)this.cancel();
            }
            if(!this.active)return null;
            const r=this.rig,a=this.active;
            baseline=r.entries.filter(e=>e.parent).map(e=>({node:e.node,q:e.node.quaternion.clone()}));
            const restore=()=>{for(const e of baseline)e.node.quaternion.copy(e.q);vrm.scene.updateWorldMatrix(true,true);};
            r.captureTargets();
            const steps=fixedSteps(this.acc,dt,STEP,4);this.acc=steps.remaining;
            for(let i=0;i<steps.count;i++){
                if(a.elapsed<PULSE_SECONDS){const b=a.entry.body;applyImpulse(b,b.worldPoint(a.local),scale(a.direction,this.options.force*STEP));}
                if(!r.step(STEP,null,0))throw Error('non-finite XPBD state');a.elapsed+=STEP;
            }
            r.apply();
            // Fade back in if a fresh pulse arrives during the recovery fade.
            a.gain=Math.min(pulseWeight(a.elapsed),a.gain+steps.count*STEP/FADE_SECONDS);
            const w=a.gain;
            for(const e of baseline){const angle=e.q.angleTo(e.node.quaternion);if(!Number.isFinite(angle))throw Error('non-finite rotation');e.node.quaternion.copy(e.q.clone().slerp(e.node.quaternion,Math.min(1,MAX_ANGLE/Math.max(angle,1e-9))*w));}
            vrm.scene.updateWorldMatrix(true,true);
            if(a.elapsed>=END_SECONDS)this.cancel();
            return restore;
        }catch(e){if(baseline)for(const item of baseline)item.node.quaternion.copy(item.q);vrm.scene.updateWorldMatrix(true,true);this.cancel();this.failed=true;throw e;}
    }
}
