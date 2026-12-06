import assert from 'node:assert/strict';
import {idlePose} from '../renderer/idle.js';
const flatten=p=>Object.values(p).flat();
assert(flatten(idlePose(15,0,1)).every(x=>x===0));
for(let t=0;t<100;t+=.1){
 const a=flatten(idlePose(t,1,2)),b=flatten(idlePose(t,.5,2));
 assert(a.every((x,i)=>Number.isFinite(x)&&Math.abs(x)<.1&&Math.abs(x*.5-b[i])<1e-10));
}
assert.notDeepEqual(idlePose(0,1,2),idlePose(4,1,2));
console.log('idle pose tests passed');
