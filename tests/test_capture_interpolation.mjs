import assert from 'node:assert/strict';
import {test} from 'node:test';
import {CaptureInterpolation} from '../renderer/capture_interpolation.js';

// Exercise the real Three.js math when installed; otherwise use small numeric
// doubles with the same transform interface (no WebGL or browser required).
const three = await import('three').catch(()=>null);
class Vec {
    constructor(x=0,y=0,z=0){this.set(x,y,z);}
    set(x,y,z){Object.assign(this,{x,y,z});return this;}
    clone(){return new Vec(this.x,this.y,this.z);}
    copy(v){return this.set(v.x,v.y,v.z);}
    lerp(v,t){return this.set(this.x+(v.x-this.x)*t,this.y+(v.y-this.y)*t,this.z+(v.z-this.z)*t);}
}
class Quat {
    constructor(x=0,y=0,z=0,w=1){this.fromArray([x,y,z,w]);}
    fromArray(q){[this.x,this.y,this.z,this.w]=q;return this;}
    toArray(){return [this.x,this.y,this.z,this.w];}
    clone(){return new Quat(...this.toArray());}
    copy(q){return this.fromArray(q.toArray());}
    normalize(){const q=this.toArray(),n=Math.hypot(...q);return this.fromArray(q.map(v=>v/n));}
    slerp(other,t){
        const a=this.toArray();let b=other.toArray();let d=a.reduce((s,v,i)=>s+v*b[i],0);
        if(d<0){b=b.map(v=>-v);d=-d;}
        d=Math.max(-1,Math.min(1,d));
        if(d>.9995)return this.fromArray(a.map((v,i)=>v+(b[i]-v)*t)).normalize();
        const theta=Math.acos(d),sin=Math.sin(theta);
        return this.fromArray(a.map((v,i)=>(v*Math.sin((1-t)*theta)+b[i]*Math.sin(t*theta))/sin));
    }
}
const V=three?.Vector3??Vec,Q=three?.Quaternion??Quat;
const radians=deg=>deg*Math.PI/180;
const yaw=deg=>[0,Math.sin(radians(deg)/2),0,Math.cos(radians(deg)/2)];
const angle=q=>2*Math.atan2(q.y,q.w)*180/Math.PI;
const near=(a,b,eps=1e-6)=>assert.ok(Math.abs(a-b)<eps,`${a} != ${b}`);
function setup(){
    const hips={position:new V(0,.95,0),quaternion:new Q()}, arm={position:new V(.3,0,0),quaternion:new Q()};
    const nodes={hips,arm}, humanoid={humanBones:nodes,getNormalizedPose:()=>nodes,getNormalizedBoneNode:n=>nodes[n]};
    const rest=hips.position.clone(),s=new CaptureInterpolation();
    const send=(deg,time,opts={},root=[0,.95,0])=>s.receive(humanoid,{hips:yaw(deg),arm:yaw(deg)},root,rest,time,opts);
    return {s,hips,arm,send,humanoid,rest};
}

test('12.5 Hz input: synchronized local rotations and hips at intermediate render frames',()=>{
    const {s,hips,arm,send}=setup();send(0,0,{frame:1});s.apply(0);
    send(80,80,{frame:2},[0,1.15,0]);s.apply(80);near(angle(hips.quaternion),0);
    s.apply(100);near(angle(hips.quaternion),20);near(angle(arm.quaternion),20);near(hips.position.y,1);near(arm.position.x,.3);
    s.apply(120);near(angle(hips.quaternion),40);near(hips.position.y,1.05);
    s.apply(160);near(angle(hips.quaternion),80);near(hips.position.y,1.15);assert.equal(s.active(160),false);
    s.apply(1000);near(angle(hips.quaternion),80);near(Math.hypot(...hips.quaternion.toArray()),1);
});

test('early next packet keeps pose continuous; interval adapts within bounds',()=>{
    const {s,hips,send}=setup();send(0,0);send(80,80);s.apply(100);const before=angle(hips.quaternion);
    send(120,100);s.apply(100);near(angle(hips.quaternion),before);assert.ok(s.duration>=30&&s.duration<=150);
    s.apply(100+s.duration);near(angle(hips.quaternion),120);
    for(let n=0;n<30;n++)send(120,200+n*2);assert.ok(s.duration>=30);
    for(let n=0;n<30;n++)send(120,500+n*250);assert.ok(s.duration<=150);
});

test('quaternion signs and 180-degree boundary use the short arc',()=>{
    const {s,hips,send,humanoid,rest}=setup();send(170,0);send(-170,80);s.apply(120);near(Math.abs(angle(hips.quaternion)),180);
    s.reset();send(60,0);s.apply(0);
    s.receive(humanoid,{hips:yaw(60).map(v=>-v)},null,rest,80);s.apply(120);near(Math.abs(angle(hips.quaternion)),60);
});

test('duplicate/out of order packets never restart the interpolation',()=>{
    const {s,hips,send}=setup();send(0,0,{frame:1});send(80,80,{frame:2});
    assert.equal(send(100,100,{frame:2}),false);assert.equal(send(100,105,{frame:1}),false);
    s.apply(120);near(angle(hips.quaternion),40);assert.equal(s.start,80);
});

test('OFF, person switch and reset apply the new pose immediately',()=>{
    const {s,hips,send}=setup();send(0,0,{switches:0,frame:1});send(80,80,{enabled:false,switches:0,frame:2});s.apply(80);near(angle(hips.quaternion),80);
    send(10,160,{switches:1,frame:3});s.apply(160);near(angle(hips.quaternion),10);assert.equal(s.active(160),false);
    s.reset();assert.equal(s.apply(200),null);send(45,220,{frame:1});s.apply(220);near(angle(hips.quaternion),45);
});

test('missing bones retain target, malformed quaternion ignored, no overshoot after gap',()=>{
    const {s,hips,arm,send,humanoid,rest}=setup();send(0,0);send(80,80);s.apply(100);
    assert.equal(s.receive(humanoid,{hips:[NaN,0,0,1]},null,rest,100),false);
    assert.equal(s.receive(humanoid,{hips:[0,0,0,0]},null,rest,100),false);
    s.receive(humanoid,{hips:yaw(20)},null,rest,120);s.apply(200);near(angle(arm.quaternion),80);near(angle(hips.quaternion),20);
    s.apply(1000);near(angle(hips.quaternion),20);send(40,1000);assert.equal(s.duration,80);s.apply(1040);near(angle(hips.quaternion),30);
});

test('root motion off preserves horizontal hips and avatar offset, but vertical motion still works',()=>{
    const {s,hips,send}=setup();send(0,0,{},[3,.95,4]);send(40,80,{},[4,1.15,5]);s.apply(160);
    near(hips.position.x,0);near(hips.position.z,0);near(hips.position.y,1.15);assert.deepEqual(s.horizontal.output,[0,0]);
});
test('horizontal movement and pose share the interpolation clock, with a relative anchor and scale',()=>{
    const {s,hips,send}=setup(),opts={rootMotion:true,rootScale:2};
    send(0,0,opts,[2,.95,3]);s.apply(0);assert.deepEqual(s.horizontal.output,[0,0]);
    send(80,80,opts,[2.12,1.15,2.92]);s.apply(120);
    near(s.horizontal.output[0],.12);near(s.horizontal.output[1],-.08);near(angle(hips.quaternion),40);
    near(hips.position.x,0);near(hips.position.z,0);near(hips.position.y,1.05);
    s.apply(160);near(s.horizontal.output[0],.24);near(s.horizontal.output[1],-.16);
    s.apply(1000);near(s.horizontal.output[0],.24);
});
test('person switch, long receive gap and new session do not teleport',()=>{
    const {s,send}=setup(),opts={rootMotion:true, switches:0};
    send(0,0,opts,[0,.95,0]);send(0,80,opts,[.16,.95,0]);s.apply(120);
    send(40,120,{...opts,switches:1},[5,.95,2]);s.apply(120);near(s.horizontal.output[0],.08);near(s.horizontal.output[1],0);
    send(40,200,{...opts,switches:1},[5.12,.95,2]);s.apply(280);near(s.horizontal.output[0],.2);
    send(40,1000,{...opts,switches:1},[-10,.95,-6]);s.apply(1080);near(s.horizontal.output[0],.2);
    s.reset();send(0,1100,opts,[4,.95,4]);s.apply(1100);assert.deepEqual(s.horizontal.output,[0,0]);
});
test('deadband, speed limiting, bad data and interpolation disabled',()=>{
    const {s,send}=setup(),opts={rootMotion:true,enabled:false};
    send(0,0,opts,[0,.95,0]);send(0,80,opts,[.01,.95,.01]);assert.deepEqual(s.horizontal.output,[0,0]);
    send(0,160,opts,[10,.95,10]);near(Math.hypot(...s.horizontal.output),.24);
    const last=s.horizontal.output.slice();send(0,240,opts,[NaN,.95,0]);assert.deepEqual(s.horizontal.output,last);
    send(0,320,opts,[0,.95,0]);near(Math.hypot(...s.horizontal.output),0);
});
