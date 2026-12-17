import {test} from 'node:test';
import assert from 'node:assert/strict';
import {BODY22,samplePose} from '../renderer/pose_wire.js';
class V {constructor(x=0,y=0,z=0){this.v=[x,y,z];} multiplyScalar(n){this.v=this.v.map(x=>x*n);return this;} toArray(){return this.v;}}
test('named 22-joint pose, missing toes synthesized, horizontal offset excluded',()=>{
 const nodes=Object.fromEntries(BODY22.filter(b=>!b.endsWith('Toes')).map((b,i)=>[b,{getWorldPosition(v){v.v=[i,1,0];return v;},localToWorld(v){return v;}}]));
 const h={normalizedRestPose:{hips:{position:[0,1.8,0]}},getNormalizedPose:()=>({hips:{position:[1,-.4,2],rotation:[0,0,0,1]}}),getNormalizedBoneNode:b=>nodes[b]};
 const p=samplePose(h,V,1,1);assert.equal(Object.keys(p.rotations).length,22);assert.equal(Object.keys(p.positions).length,22);assert.deepEqual(p.hipsOffset,[0,-.2,0]);assert.deepEqual(p.rotations.leftToes,[0,0,0,1]);
});
