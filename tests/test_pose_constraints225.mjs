import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {fromNormalizedPose,POSE_BONES,classifyStanding} from '../renderer/pose_constraints.js';
const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const fns=src.slice(src.indexOf('function canIdleReturn(){'),src.indexOf('async function motion('));
test('current pose uses canonical 20 channels, scales hip height, excludes horizontal travel',()=>{
  const h={getNormalizedPose:()=>({hips:{position:[.3,-.4,.2]},rightUpperArm:{rotation:[0,0,1,0]}}),normalizedRestPose:{hips:{position:[0,1.2,0]}},getNormalizedBoneNode:name=>({getWorldPosition:()=>({toArray:()=>name==='hips'?[0,.8,0]:[0,1.3,0]})})};
  const c={modelLoading:false,loadingUserMotions:new Set(),captureToken:null,vrm:{humanoid:h},fromNormalizedPose,classifyStanding,THREE:{Vector3:class {}},idleReturnRevision:7,walkMode:false,walker:null,action:null,poseTransition:null,dragPointer:null,touchPhysics:{active:false},msg:{textContent:''}};
  const r=runInNewContext(fns+'currentBodyPose()',c);
  assert.equal(r.pose.hipsOffset[0],0);assert.equal(r.pose.hipsOffset[2],0);assert.ok(Math.abs(r.pose.hipsOffset[1]+.3)<1e-10);
  assert.equal(Object.keys(r.pose.rotations).length,POSE_BONES.length);assert.deepEqual(r.pose.rotations.rightUpperArm,[0,0,1,0]);assert.equal(r.idleReturnRevision,7);assert.equal(r.eligible,true);
  c.walkMode=true;assert.equal(runInNewContext(fns+'currentBodyPose().eligible',c),true);
  c.walker={};assert.equal(runInNewContext(fns+'currentBodyPose().eligible',c),false);c.walker=null;
  c.walkMode=false;c.action={};assert.equal(runInNewContext(fns+'currentBodyPose().eligible',c),false);
});
test('idle revision is checked both before and after async VRMA load',()=>{
  const s=src.slice(src.indexOf('async function motion('),src.indexOf('// Determine the arm direction'));
  assert.equal((s.match(/returnRevision!==idleReturnRevision/g)||[]).length,2);
  assert.ok(s.indexOf('returnRevision!==idleReturnRevision')<s.indexOf('await l.loadAsync'));
  assert.ok(s.lastIndexOf('returnRevision!==idleReturnRevision')>s.indexOf('await l.loadAsync'));
});
