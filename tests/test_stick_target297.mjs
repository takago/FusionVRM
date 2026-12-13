import test from 'node:test';
import assert from 'node:assert/strict';
import {readLeftStick,padActive,walkingSpeed,readStageInput} from '../renderer/stage_input.js';
import {stickDirection,createStickTarget} from '../renderer/stick_target.js';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
const same=(d,x,z)=>{close(d.x,x);close(d.z,z);};
const stick=(x,y)=>readLeftStick([x,y]);
const front={x:0,z:1},pos={x:2,z:3};
test('character-relative directions for VRM forward conventions and rotated heading',()=>{
    same(stickDirection(front,0,stick(0,-1)),0,1);
    same(stickDirection(front,0,stick(1,0)),-1,0);
    same(stickDirection(front,0,stick(-1,0)),1,0);
    same(stickDirection(front,0,stick(0,1)),0,-1);
    same(stickDirection({x:0,z:-1},0,stick(1,0)),1,0);
    same(stickDirection(front,Math.PI/2,stick(0,-1)),1,0);
    same(stickDirection(front,Math.PI/2,stick(1,0)),0,1);
});
test('radial dead zone and diagonal normalization remain unchanged',()=>{
    assert.equal(stick(.1,.1),null);assert.equal(stick(0,0),null);
    assert.ok(stick(.15,.15).magnitude>0);assert.ok(padActive({axes:[.15,.15,0,0]}));
    close(stick(.59,0).magnitude,.5);close(stick(1,1).magnitude,1);
    close(Math.hypot(stick(1,1).x,stick(1,1).y),1);
});
test('held sideways command keeps its heading and only advances the destination after progress',()=>{
    const p=createStickTarget(front),s=stick(1,0),g=p.next(pos,0,s,false);
    assert.ok(g.x<pos.x);close(g.z,pos.z);
    assert.equal(p.next(pos,-Math.PI/2,s,false),null);
    const moved={x:pos.x-.5,z:pos.z};
    const g2=p.next(moved,-Math.PI/2,s,false);
    close(g2.x,g.x-.5);close(g2.z,g.z);
});
test('reverse does not flip again as the body turns, and does not chase a moving target while turning',()=>{
    const p=createStickTarget(front),s=stick(0,1),g=p.next(pos,0,s,false);
    assert.ok(g.z<pos.z);close(g.x,pos.x);
    for(const h of [.5,1,2,Math.PI])assert.equal(p.next({x:pos.x+.3,z:pos.z+.1},h,s,false),null);
    const g2=p.next({x:pos.x,z:pos.z-.6},Math.PI,s,false);
    close(g2.z,g.z-.6);
});
test('new direction or release uses current character heading, not original camera or session heading',()=>{
    const p=createStickTarget(front);
    p.next(pos,0,stick(1,0),false);
    const g=p.next(pos,-Math.PI/2,stick(0,-1),false);
    assert.ok(g.x<pos.x);close(g.z,pos.z);
    p.reset();const g2=p.next(pos,Math.PI,stick(0,-1),false);
    close(g2.x,pos.x);assert.ok(g2.z<pos.z);
});
test('small input shortens the destination, B extends it, and arrival can advance it',()=>{
    const p=createStickTarget(front),small=p.next(pos,0,stick(0,-.4),false);
    const full=p.next(pos,0,stick(0,-1),false);
    const run=p.next(pos,0,stick(0,-1),true);
    assert.ok(small.z<full.z&&full.z<run.z);
    const g=p.next({x:run.x,z:run.z},0,stick(0,-1),true,true);
    assert.ok(g.z>run.z);
});
test('small analog angular noise does not repeatedly reissue goals',()=>{
    const p=createStickTarget(front);p.next(pos,0,stick(0,-1),false);
    for(const x of [.01,-.03,.07,-.1])assert.equal(p.next(pos,.1,stick(x,-1),false),null);
});
test('keyboard input still independent from left stick',()=>{
    const i=readStageInput(new Set(['KeyW','KeyD']),{axes:[-1,0,0,0]});
    assert.equal(i.forward,1);assert.equal(i.turn,1);assert.equal(i.stick.x,-1);
});
test('walker shares moveTo with clicks, maintains goal during turning, cancels on release and switches to keyboard',()=>{
    const code=readFileSync(new URL('../renderer/locomotion.js',import.meta.url),'utf8').replace(/^import .*;\r?\n/gm,'').replace('export function createWalker','function createWalker');
    class V{constructor(x=0,y=0,z=0){Object.assign(this,{x,y,z});}clone(){return new V(this.x,this.y,this.z);}set(x,y,z){Object.assign(this,{x,y,z});return this;}}
    const calls=[];let arrive;
    const human={heading:0,on(_name,fn){arrive=fn;},moveTo(p,opts){calls.push({p,opts});}};
    const proxy={position:new V(2,0,3),updateMatrixWorld(){}};
    const ctx={walkingSpeed,createStickTarget,createWalkFrame:()=>({toLocal(p){return new V(p.x-9,0,p.z-8);}}),createVrmRig:()=>({proxy,pairs:[],mapping:{},forward:front}),createProceduralHuman:()=>human,scene:{add(){}},root:{},floor:{}};
    const w=runInNewContext(code+'\ncreateWalker({},root,scene,floor)',ctx);
    w.driveStick(stick(1,0),false);assert.equal(calls.length,1);assert.ok(calls[0].p.x<2);close(calls[0].p.z,3);assert.equal(calls[0].opts.avoid,false);
    human.heading=-Math.PI/2;w.driveStick(stick(1,0),false);assert.equal(calls.length,1);
    proxy.position.x-=.6;w.driveStick(stick(1,0),false);assert.equal(calls.length,2);
    assert.ok(calls[1].p.x<calls[0].p.x);w.driveStick(stick(1,0),true);assert.equal(calls.at(-1).opts.run,true);
    w.brake();close(human.targetSpeed,0);close(human.targetHeading,human.heading);
    w.driveStick(stick(0,-1),false);assert.ok(calls.at(-1).p.x<proxy.position.x);
    arrive();w.driveStick(stick(0,-1),false);assert.equal(calls.length,5);
    w.drive(1,1,false,.1);close(human.targetHeading,human.heading-.21);close(human.targetSpeed,1.4);
    w.moveTo(new V(10,0,12));same(calls.at(-1).p,1,4);assert.equal(calls.at(-1).opts.run,false);
});
