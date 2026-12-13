import assert from 'node:assert/strict';
import {frameFor,frameAspect,interpolateFrame} from '../renderer/framing.js';
const [full,upper,bust]=['full','upper','bust'].map(m=>frameFor(m,0,1.7,.85,1.25));
assert.equal(full.height,1.7);assert.ok(full.height>upper.height&&upper.height>bust.height);
assert.ok(full.y<upper.y&&upper.y<bust.y);
assert.ok(frameAspect(full,1)<frameAspect(upper,1));
assert.ok(frameAspect(upper,1)<frameAspect(bust,1));
assert.deepEqual(interpolateFrame(full,bust,0),full);
assert.ok(Math.abs(interpolateFrame(full,bust,1).height-bust.height)<1e-12);
assert.ok(Math.abs(interpolateFrame(full,bust,.5).height-(full.height+bust.height)/2)<1e-12);
assert.ok(frameFor('bust',0,1.7).height>0);
console.log('framing tests passed');

const face=frameFor('face',0,1.7,.85,1.25,1.5);assert.ok(face.height<bust.height&&face.y>bust.y);
