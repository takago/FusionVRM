import assert from 'node:assert/strict';
import {capturePose, restorePose, blendPose, RETURN_SECONDS} from '../renderer/pose_transition.js';
// Minimal transform doubles: verify snapshot ownership and interpolation weights.
class Value {
    constructor(value){this.value=value;}
    clone(){return new Value(this.value);}
    copy(other){this.value=other.value;return this;}
    lerp(other,t){this.value+=(other.value-this.value)*t;return this;}
    slerp(other,t){return this.lerp(other,t);}
}
const head={position:new Value(4),quaternion:new Value(8)};
const hips={position:new Value(2),quaternion:new Value(6)};
const nodes={head,hips};
const humanoid={humanBones:nodes,getNormalizedPose:()=>({head:{}}),getNormalizedBoneNode:n=>nodes[n]};
const from=capturePose(humanoid);
assert.equal(from.length,2);
for(const n of Object.values(nodes)){n.position.value=0;n.quaternion.value=0;}
assert.equal(blendPose(from,0),false);assert.equal(head.position.value,4);assert.equal(hips.quaternion.value,6);
for(const n of Object.values(nodes)){n.position.value=0;n.quaternion.value=0;}
assert.equal(blendPose(from,.25),false);assert.equal(head.position.value,3.375);
for(const n of Object.values(nodes)){n.position.value=0;n.quaternion.value=0;}
assert.equal(blendPose(from,.5),false);assert.equal(head.position.value,2);assert.equal(hips.quaternion.value,3);
for(const n of Object.values(nodes)){n.position.value=0;n.quaternion.value=0;}
assert.equal(blendPose(from,1),true);assert.equal(head.position.value,0);assert.equal(hips.quaternion.value,0);
restorePose(from);assert.equal(head.position.value,4);assert.equal(hips.quaternion.value,6);
assert.equal(RETURN_SECONDS,.8);
console.log('pose transition tests passed');
