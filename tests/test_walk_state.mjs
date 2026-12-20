import test from 'node:test';
import assert from 'node:assert/strict';
import {inFloor} from '../renderer/walk-state.js';
test('floor bounds accept arbitrary non-grid coordinates',()=>{
  assert.equal(inFloor(1.234,-2.456),true);
  assert.equal(inFloor(5.1,0),false);
  assert.equal(inFloor(NaN,0),false);
});

import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const funcs=src.slice(src.indexOf('function finishMotion('),src.indexOf('const facial='));
for(const mode of [false,true])test('motion completion never starts walking: '+mode,()=>{
 let reports=[]; const c={motionTerminals:[],motionBoundary:()=>({pose_seq:9,pose_time:1}),walkMode:mode,motionNotify:true,motionId:"test",sampledPose:null,report:v=>reports.push(v),startWalk(){throw Error('automatic walk')}};
 runInNewContext(funcs+'finishMotion()',c); assert.equal(reports.length,1);assert.equal(reports[0].event,'motion_done');
});
test('disabling grid stops current walk without starting another',()=>{
 let stopped=0, faded=0;const c={directorFade:{reset(){faded++;}},cameraTransition:{clear(){}},clearCapturePose(){},cancelDrag(){},maskRows:null,interruptStroll(){},strollSchedule:{reset(){}},vrm:null,saveDesktopPadCamera(){},stageYaw:0,stagePitch:0,stageZoom:1,desktopPadDirty:false,desktopPadLastMove:0,performance:{now:()=>0},cameraSway:0,walkYawBias:0,idleReturnRevision:0,walkMode:true,stageKeys:new Set(),oldButtons:[],nativePad:null,stageSettings:{},frameTransition:null,stage:{configure(s,on){c.grid=on;}},stageBar:{show(on){c.shown=on;}},grid:true,shown:true,folderButton:{hidden:true},destination:{visible:true},lastMask:0,endWalk(){stopped++},fit(){},startWalk(){throw Error('automatic walk')}};
 runInNewContext(funcs+'setWalkMode(false)',c);assert.equal(stopped,1);assert.equal(faded,1);assert.equal(c.idleReturnRevision,1);assert.equal(c.walkMode,false);assert.equal(c.grid,false);assert.equal(c.shown,false);assert.equal(c.folderButton.hidden,false);assert.equal(c.destination.visible,false);
});
test('motion completion reports its own ID exactly once',()=>{
 const reports=[];const c={motionTerminals:[],motionBoundary:()=>({pose_seq:9,pose_time:1}),motionNotify:true,motionId:'abc',sampledPose:{},report:v=>reports.push(v)};
 runInNewContext(funcs+"finishMotion('replaced');finishMotion();",c);
 assert.equal(reports.length,1);assert.equal(reports[0].motion_id,'abc');assert.equal(reports[0].reason,'replaced');assert.equal(c.motionId,null);
});
