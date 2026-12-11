import test from 'node:test';import assert from 'node:assert/strict';
import {ContactPulse,physicsOptions,pulseWeight,END_SECONDS} from '../renderer/physics-pulse.js';
import {applyImpulse,fixedSteps} from '../renderer/physics-forces.js';
import {pickRegion} from '../renderer/touch.js';
const pt=(x,y=0)=>({x,y});
test('same region repeats on displacement, but not when stationary',()=>{
    const p=new ContactPulse();assert.equal(p.update('arm',0,true,pt(0)),true);
    assert.equal(p.update('arm',5000,true,pt(0)),false);
    assert.equal(p.update('arm',5100,true,pt(3)),true);
    assert.equal(p.update('arm',5200,true,pt(10)),false);
    assert.equal(p.update('arm',5250,true,pt(10)),true);
    assert.equal(p.update('arm',9000,true,pt(10)),false);
});
test('small movements accumulate and no velocity-based scaling is used',()=>{
    const p=new ContactPulse();p.update('head',0,true,pt(0));
    assert.equal(p.update('head',150,true,pt(1)),false);
    assert.equal(p.update('head',300,true,pt(2)),false);
    assert.equal(p.update('head',450,true,pt(3)),true);
    assert.equal(p.update('head',600,true,pt(80)),true);
});
test('stationary pointer does not rearm from region or silhouette movement',()=>{
    const p=new ContactPulse();p.update('arm',0,true,pt(0));
    assert.equal(p.update('head',1000,true,pt(0)),false);
    p.update(null,1100,true,pt(0));p.update(null,1400,true,pt(0));
    assert.equal(p.update('arm',1500,true,pt(0)),false);
    assert.equal(p.update('head',1700,true,pt(4)),true);
});
test('brief pointer leave does not rearm; sustained leave does',()=>{
    const p=new ContactPulse();p.update('arm',0,true,pt(0));
    p.update(null,1000,true);assert.equal(p.update('arm',1050,true,pt(0)),false);
    p.update(null,2000,true);assert.equal(p.update('arm',2300,true,pt(0)),true);
});
test('disable suppresses physics, defaults and bounds, fade ends',()=>{
    const p=new ContactPulse();assert.equal(p.update('arm',0,false,pt(0)),false);
    assert.equal(physicsOptions().enabled,false);assert.equal(physicsOptions().force,10);
    assert.equal(physicsOptions({force:25}).force,25);assert.equal(physicsOptions({force:999}).force,150);
    assert.equal(pulseWeight(END_SECONDS),0);assert.equal(pulseWeight(0),1);
});
test('constant force impulse uses lever arm; fixed timestep bounds work',()=>{const b={invM:1,invI:1,p:[0,0,0],v:[0,0,0],w:[0,0,0]};applyImpulse(b,[1,0,0],[0,0,1]);assert.deepEqual(b.v,[0,0,1]);assert.deepEqual(b.w,[0,-1,0]);assert.equal(fixedSteps(0,10).count,4);});
test('detailed picking preserves existing ten-region result',()=>{const s={region:'arm',a:{x:0,y:0,z:0},b:{x:10,y:0,z:0},radius:5,boneName:'leftUpperArm'};assert.equal(pickRegion(4,0,[s]),'arm');assert.equal(pickRegion(4,0,[s],true).boneName,'leftUpperArm');});
