import {test} from 'node:test';
import assert from 'node:assert/strict';
import {BODY22,samplePose} from '../renderer/pose_wire.js';
class V {constructor(x=0,y=0,z=0){this.v=[x,y,z];} multiplyScalar(n){this.v=this.v.map(x=>x*n);return this;} toArray(){return this.v;}}
test('named 22-joint pose, missing toes synthesized, horizontal offset excluded',()=>{
 const nodes=Object.fromEntries(BODY22.filter(b=>!b.endsWith('Toes')).map((b,i)=>[b,{getWorldPosition(v){v.v=[i,1,0];return v;},localToWorld(v){return v;}}]));
 const h={normalizedRestPose:{hips:{position:[0,1.8,0]}},getNormalizedPose:()=>({hips:{position:[1,-.4,2],rotation:[0,0,0,1]}}),getNormalizedBoneNode:b=>nodes[b]};
 const p=samplePose(h,V,1,1);assert.equal(Object.keys(p.rotations).length,22);assert.equal(Object.keys(p.positions).length,22);assert.deepEqual(p.hipsOffset,[0,-.2,0]);assert.deepEqual(p.rotations.leftToes,[0,0,0,1]);
});

test('pose sampling reads each bone once and reuses one temporary world vector',()=>{
 const optional=['leftEye','rightEye','jaw',...['left','right'].flatMap(side=>['Thumb','Index','Middle','Ring','Little'].flatMap(f=>(f==='Thumb'?['Metacarpal','Proximal','Distal']:['Proximal','Intermediate','Distal']).map(s=>side+f+s)))];
 const bones=[...BODY22,...optional];let allocations=0;const reads=new Map();
 class CountedV extends V {constructor(...args){super(...args);allocations++;} toArray(){return [...this.v];}}
 const nodes=Object.fromEntries(bones.map((b,i)=>[b,{getWorldPosition(v){v.v=[i,2,-i];return v;}}]));
 const h={normalizedRestPose:{hips:{position:[0,1.8,0]}},getNormalizedPose:()=>({hips:{position:[1,-.4,2]}}),getNormalizedBoneNode:b=>{reads.set(b,(reads.get(b)||0)+1);return nodes[b];}};
 const frame=samplePose(h,CountedV,3,2);
 assert.equal(allocations,1);assert.equal(reads.size,55);assert.ok([...reads.values()].every(n=>n===1));
 assert.equal(Object.keys(frame.positions).length,55);assert.equal(Object.keys(frame.rotations).length,55);
 assert.deepEqual(frame.positions.leftUpperLeg,[.5,1,-.5]);assert.deepEqual(frame.positions.jaw,[12,1,-12]);
 const before=structuredClone(frame);samplePose(h,CountedV,4,2.05);assert.deepEqual(frame,before);
});
