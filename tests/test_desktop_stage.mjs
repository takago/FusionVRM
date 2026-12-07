import assert from 'node:assert/strict';
import {stageProjection} from '../renderer/desktop_stage.js';
const p=stageProjection(1920,1080,300,900,680);
assert.equal(p.offsetX,660);assert.equal(p.offsetY,-360);
assert.ok(Math.abs(Math.tan(p.fov*Math.PI/360)/1080-Math.tan(Math.PI/12)/680)<1e-12);
assert.equal(stageProjection(800,680,400,340,680).offsetX,0);
console.log('desktop stage tests passed');
