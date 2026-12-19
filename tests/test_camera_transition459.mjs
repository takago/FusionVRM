import test from 'node:test';
import assert from 'node:assert/strict';
import {CameraTransition} from '../renderer/camera_transition.js';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
// Deterministic test doubles for position, yaw-only quaternion and projection.
class V {
    constructor(x=0,y=0,z=0){this.set(x,y,z);}
    set(x,y,z){Object.assign(this,{x,y,z});return this;}
    clone(){return new V(this.x,this.y,this.z);}
    copy(a){return this.set(a.x,a.y,a.z);}
    lerp(a,w){return this.set(this.x+(a.x-this.x)*w,this.y+(a.y-this.y)*w,this.z+(a.z-this.z)*w);}
}
class Q {
    constructor(yaw=0){this.yaw=yaw;}
    clone(){return new Q(this.yaw);}
    copy(q){this.yaw=q.yaw;return this;}
    setFromAxisAngle(axis,a){assert.equal(axis.y,1);this.yaw=a;return this;}
    premultiply(q){this.yaw+=q.yaw;return this;}
    slerp(q,t){const d=q.yaw-this.yaw;this.yaw+=Math.atan2(Math.sin(d),Math.cos(d))*t;return this;}
}
class M {
    constructor(x=1){this.elements=Array(16).fill(x);}
    clone(){return new M().copy(this);}
    copy(m){this.elements=m.elements.slice();return this;}
    invert(){this.inverted=true;return this;}
}
const camera=()=>({position:new V(0,1,3),quaternion:new Q(),projectionMatrix:new M(2),projectionMatrixInverse:new M(),updateMatrixWorld(){this.updated=true;}});
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
test('external camera moves on an arc with aligned rotation and exact end',()=>{
    const c=camera(),t=new CameraTransition();t.remember(c,false);t.start(1);
    c.position.set(0,1,-3);c.quaternion.yaw=Math.PI;c.projectionMatrix=new M(4);
    assert.equal(t.apply(c,1.25,new V(),false),true);
    near(c.position.x,3);near(c.position.z,0);near(c.quaternion.yaw,Math.PI/2);near(c.projectionMatrix.elements[0],3);
    assert.ok(c.projectionMatrixInverse.inverted&&c.updated);
    c.position.set(0,1,-3);c.quaternion.yaw=Math.PI;c.projectionMatrix=new M(4);
    assert.equal(t.apply(c,1.5,new V(),false),false);assert.equal(t.active,false);near(c.position.z,-3);
});
test('first-person interpolation and interrupted switch use the visible frame',()=>{
    const c=camera(),t=new CameraTransition();t.remember(c,false);t.start(0);
    c.position.set(0,2,0);c.quaternion.yaw=1;c.projectionMatrix=new M(6);
    t.apply(c,.25,new V(),true);near(c.position.z,1.5);near(c.position.y,1.5);
    t.remember(c,true);t.start(.25);
    c.position.set(4,1,3);c.quaternion.yaw=0;c.projectionMatrix=new M(2);
    t.apply(c,.25,new V(),false);near(c.position.x,0);near(c.position.z,1.5);near(c.projectionMatrix.elements[0],4);
    t.clear();assert.equal(t.active,false);
});
test('standing recovery is scoped to Engine pose and does not cancel user loading',()=>{
    const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
    const body=src.slice(src.indexOf("case 'director_stand':"),src.indexOf("case 'capture_pose':"));
    const calls=[];
    const c={vrm:{humanoid:{}},enginePose:true,walker:null,captureToken:null,dragPointer:null,loadingUserMotions:new Set([1]),motionGeneration:1,idleReturnRevision:2,touchPhysics:{cancel(){}},commitMotionPosition(){calls.push('commit')},capturePose:()=>['from'],releaseAction(){calls.push('release')},action:{},motionExpressions:new Set(),idleAction:null,finishMotion(){calls.push('done')},gazeHeld:true,gaze:[],gazeCurrent:[],resetBodyPose(){calls.push('reset')},holdBodyPose(){},idleMode:'natural',heldPose:{},restorePose(){calls.push('restore')},beginPoseTransition(pose,duration){assert.equal(duration,1.2);calls.push('blend')},framePacer:{invalidate(){}}};
    const invoke=()=>runInNewContext(`(function(){switch('director_stand'){${body}}})()`,c);
    assert.equal(invoke(),false);assert.equal(calls.length,0);c.loadingUserMotions.clear();c.enginePose=false;assert.equal(invoke(),false);
    c.enginePose=true;assert.equal(invoke(),true);assert.deepEqual(calls,['commit','release','done','reset','restore','blend']);assert.equal(c.heldPose,null);
});
