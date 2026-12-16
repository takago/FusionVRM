import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const finish=src.slice(src.indexOf('function finishMotion('),src.indexOf('function setWalkMode('));
const body=finish+src.slice(src.indexOf('function resetWorldPosition(resetPose=false){'),src.indexOf('function commitMotionPosition(){'));
for(const state of ['idle','walk','motion','transition','unloaded','pose_reset'])test('world reset: '+state,()=>{
  let cleared=0,position=[2,0,3], orbitOffset=[1,2,3], fits=0, physicsResets=0, stopped=0, released=0, updated=0, reports=[], held=null, pose=42;
  const c={clearCapturePose(){},stage:{clearTrail(){cleared++}},interruptStroll(){},strollSchedule:{reset(){}},touchPhysics:{reset(){physicsResets++}},vrm:state==='unloaded'?null:{humanoid:{},update(){updated++}},motionGeneration:4,motionNotify:true,motionId:"test",sampledPose:null,action:state==='motion'?{}:null,poseTransition:state==='transition'?{notify:true}:null,walkingReturn:state==='return',endWalk(){stopped++;c.walkingReturn=false},releaseAction(a){if(a)released++},motionExpressions:new Set(['happy']),idleAction:{stop(){}},motionOrigin:{},motionHipRest:{},avatarRoot:{position:{set(...v){position=v}},quaternion:{unchanged:true},updateMatrixWorld(){}},destination:{visible:true},cameraOrbitOffset:{set(...v){orbitOffset=v}},cameraFollow:{reset(){}},fit(){fits++},commitMotionPosition(){},capturePose(){return pose},holdBodyPose(p=pose){held=p},resetBodyPose(){pose=0},gazeHeld:true,gaze:[1,2],gazeCurrent:[1,2],lastMask:0,report(v){reports.push(v)}};
  const result=runInNewContext(body+`\nresetWorldPosition(${state==='pose_reset'})`,c);
  if(state==='unloaded'){assert.equal(result,false);assert.deepEqual(position,[2,0,3]);assert.deepEqual(orbitOffset,[1,2,3]);assert.equal(fits,0);assert.equal(cleared,0);return;}
  assert.equal(result,true);assert.equal(cleared,Number(state!=='pose_reset'));assert.equal(physicsResets,1);assert.deepEqual(position,state==='pose_reset'?[2,0,3]:[0,0,0]);assert.deepEqual(orbitOffset,state==='pose_reset'?[1,2,3]:[0,0,0]);assert.equal(fits,Number(state!=='pose_reset'));assert.equal(held,state==='pose_reset'?0:42);if(state==='pose_reset')assert.equal(c.gazeHeld,false);assert.equal(stopped,1);assert.equal(updated,1);assert.equal(c.motionGeneration,5);assert.equal(c.action,null);assert.equal(c.poseTransition,null);assert.equal(c.motionHipRest,null);assert.equal(c.destination.visible,false);assert.equal(c.avatarRoot.quaternion.unchanged,true);assert.equal(released,Number(state==='motion'));assert.equal(reports.length,Number(['motion','transition'].includes(state)));
});
