import assert from 'node:assert/strict';
import {test} from 'node:test';
import {captureRootBasis,applyCaptureRoot,CaptureRootMotion} from '../renderer/capture_root_motion.js';
class Vec {
    constructor(x=0,y=0,z=0){this.set(x,y,z);}
    set(x,y,z){Object.assign(this,{x,y,z});return this;}
    clone(){return new Vec(this.x,this.y,this.z);}
    sub(v){return this.set(this.x-v.x,this.y-v.y,this.z-v.z);}
}
const three=await import('three').catch(()=>null);
const V=three?.Vector3??Vec;
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
test('fixed hips-parent basis maps displacement to world and retains existing position on stop/restart',()=>{
    let group,hip;
    if(three){
        group=new three.Group();group.position.set(2,.1,3);group.rotation.y=Math.PI/2;
        const parent=new three.Group();group.add(parent);hip=new three.Group();parent.add(hip);
    }else{
        group={position:new V(2,.1,3)};
        hip={parent:{localToWorld(v){return v.set(group.position.x+v.z,group.position.y+v.y,group.position.z-v.x);}}};
    }
    const basis=captureRootBasis(group,hip,V);
    applyCaptureRoot(group,basis,[.2,.3]);near(group.position.x,2.3);near(group.position.y,.1);near(group.position.z,2.8);
    // Same absolute sample never accumulates (not an incremental translation).
    applyCaptureRoot(group,basis,[.2,.3]);near(group.position.x,2.3);near(group.position.z,2.8);
    applyCaptureRoot(group,null,[0,0]);near(group.position.x,2.3);near(group.position.z,2.8);
    const next=captureRootBasis(group,hip,V);applyCaptureRoot(group,next,[0,0]);near(group.position.x,2.3);near(group.position.z,2.8);
    applyCaptureRoot(group,next,[0,.1]);near(group.position.x,2.4);near(group.position.z,2.8);
});
test('first valid root after invalid packets establishes anchor without moving',()=>{
    const m=new CaptureRootMotion();m.receive(null,.95,1,80,true);m.sample(1);
    m.receive([10,.95,20],.95,1,80);assert.deepEqual(m.sample(1),[0,0]);
    m.receive([10.1,.95,20],.95,1,80);near(m.sample(1)[0],.1);
});
