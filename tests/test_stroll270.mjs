import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {STROLL_DEFAULTS,strollOptions,chooseStrollTarget,strollRemark,StrollSchedule} from '../renderer/stroll.js';
const start={x:0,z:0},opts={...STROLL_DEFAULTS,stroll:true};
test('stroll defaults off and limits are normalized',()=>{
    assert.deepEqual(strollOptions(),STROLL_DEFAULTS);
    assert.deepEqual(strollOptions({stroll:true,strollSpeed:9,strollRadius:-2,strollRestMin:30,strollRestMax:2,strollLook:false,strollRemarks:false}),{stroll:true,strollSpeed:1.2,strollRadius:.5,strollRestMin:2,strollRestMax:30,strollLook:false,strollRemarks:false});
});
test('destination stays within the original circle, samples the path',()=>{
    const origin={x:2,z:-3};let seed=123;const rng=()=>((seed=(1664525*seed+1013904223)>>>0)/2**32);let current=origin;
    for(let i=0;i<200;i++){const dest=chooseStrollTarget(origin,current,3,()=>true,rng);assert.ok(dest);assert.ok(Math.hypot(dest.x-origin.x,dest.z-origin.z)<=3);current=dest;}
    assert.equal(chooseStrollTarget(start,start,3,p=>p.x<.1,()=>0),null);
    assert.equal(chooseStrollTarget(start,start,3,p=>p.x===0||p.x>.6,()=>0),null);
});
test('wait, walk, rest, interruption and reset',()=>{
    const schedule=new StrollSchedule(()=>0);
    assert.equal(schedule.next(0,start,opts,()=>true),null);assert.equal(schedule.due,3);
    assert.equal(schedule.next(2.9,start,opts,()=>true),null);
    assert.ok(schedule.next(3,start,opts,()=>true));assert.equal(schedule.walking,true);
    assert.equal(schedule.next(4,start,opts,()=>true),null);
    schedule.finish(5,opts);assert.equal(schedule.walking,false);assert.notEqual(schedule.look(6),0);
    schedule.defer(7,3);assert.equal(schedule.look(8),0);assert.equal(schedule.next(9,start,opts,()=>true),null);
    assert.ok(schedule.next(10,start,opts,()=>true));schedule.reset();assert.equal(schedule.origin,null);assert.equal(schedule.walking,false);
});
test('no suitable desktop path: waits instead of moving off screen',()=>{
    const s=new StrollSchedule(()=>0);s.next(0,start,opts,()=>false);
    assert.equal(s.next(3,start,opts,()=>false),null);assert.equal(s.walking,false);assert.equal(s.due,5);
});
const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const body=src.slice(src.indexOf('function updateStroll(){'),src.indexOf('function startWalk('));
for(const mode of [false,true])test(`actual stroll scheduler gives priority to conversation/manual walk (${mode?'stage':'desktop'})`,()=>{
    const calls=[],s=new StrollSchedule(()=>0);s.due=0;
    const c={modelLoading:false,loadingUserMotions:new Set(),captureToken:null,stageSettings:opts,vrm:{},desktopStage:true,document:{hidden:false},strollBlocked:false,action:null,poseTransition:null,cameraMove:null,frameTransition:null,dragPointer:null,touchPhysics:{active:false},msg:{textContent:''},strolling:false,strollSchedule:s,walkMode:mode,walker:null,heldPose:null,time:3,stageBar:{stroll(){}},horizontalAvatarPosition:()=>start,strollVisible:()=>true,strollDeadline:0,THREE:{Vector3:class{constructor(x,y,z){Object.assign(this,{x,y,z});}}},startWalk(p,auto){calls.push([p,auto]);c.strolling=true;return true;},interruptStroll(){c.strolling=false;s.finish(c.time,opts);s.defer(c.time);}};
    const run=()=>runInNewContext(body+'updateStroll()',c);
    run();assert.equal(calls.length,1);assert.equal(calls[0][1],true);
    c.strollBlocked=true;run();assert.equal(c.strolling,false);assert.equal(calls.length,1);
    c.strollBlocked=false;c.walker={};c.time=30;run();assert.equal(calls.length,1);
    c.walker=null;c.heldPose={};c.currentBodyPose=()=>({posture:{standing:false}});c.time=40;run();assert.equal(calls.length,1);
});

test('remarks skip half the time and exclude the previous line',()=>{
    assert.equal(strollRemark('',()=>.5),'');
    const first=strollRemark('',()=>0);
    assert.equal(first,'異常なし！');
    assert.equal(strollRemark(first,()=>0),'ちょっと休憩');
    assert.equal(strollOptions().strollRemarks,true);
});
