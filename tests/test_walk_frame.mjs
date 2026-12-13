import test from 'node:test';
import assert from 'node:assert/strict';
import {createWalkFrame} from '../renderer/walk-frame.js';
// Minimal planar doubles for the Vector3/Quaternion methods used by walk-frame.
// These exercise the mapping contract, not the real Three.js or IK engine.
class V {
    constructor(x=0,y=0,z=0){Object.assign(this,{x,y,z});}
    clone(){return new V(this.x,this.y,this.z);}
    add(v){this.x+=v.x;this.y+=v.y;this.z+=v.z;return this;}
    sub(v){this.x-=v.x;this.y-=v.y;this.z-=v.z;return this;}
    applyQuaternion(q){const x=this.x,z=this.z;this.x=x*Math.cos(q.yaw)+z*Math.sin(q.yaw);this.z=-x*Math.sin(q.yaw)+z*Math.cos(q.yaw);return this;}
}
class Q {
    constructor(yaw=0){this.yaw=yaw;}
    clone(){return new Q(this.yaw);}
    normalize(){return this;}
    invert(){this.yaw=-this.yaw;return this;}
    multiply(q){this.yaw+=q.yaw;return this;}
}
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-9,`${a} != ${b}`);
function same(a,b){for(const k of ['x','y','z'])close(a[k],b[k]);}
test('world target round trips with translated and rotated start',()=>{
    for(const angle of [0,Math.PI/2,Math.PI,-Math.PI/2,0.7]){
        const origin=new V(2,0,-3),frame=createWalkFrame(origin,new Q(angle));
        for(const target of [new V(0,0,0),new V(4,0,-5),new V(-3,0,2)])same(frame.toWorld(frame.toLocal(target)),target);
        same(frame.toWorld(new V()),origin);
    }
});
test('a target behind a turned avatar remains behind in its local frame',()=>{
    const frame=createWalkFrame(new V(1,0,2),new Q(Math.PI));
    same(frame.toLocal(new V(1,0,4)),new V(0,0,-2));
});
test('session frame does not drift when root transforms change',()=>{
    const p=new V(2,0,3),q=new Q(Math.PI/2),frame=createWalkFrame(p,q);
    p.x=10;q.yaw=0;
    same(frame.toWorld(new V()),new V(2,0,3));
    close(frame.toWorldRotation(new Q(Math.PI/2)).yaw,Math.PI);
});
test('world direction conversion ignores the walk origin',()=>{
    const frame=createWalkFrame(new V(9,0,-8),new Q(Math.PI/2));
    same(frame.toLocalDirection(new V(1,0,0)),new V(0,0,1));
});
