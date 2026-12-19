import test from 'node:test';
import assert from 'node:assert/strict';
import {compileTimeline,sampleTimeline,sceneTime} from '../renderer/director_timeline.js';
test('interpolation, discrete changes and seek',()=>{
 const scene={duration:20,loop:true,base:{floor:{opacity:.2,color:'#000000',enabled:true},motion:{mode:'keep'},particles:[]},timeline:[{at:10,set:{floor:{opacity:.6,color:'#ffffff',enabled:false},motion:{mode:'off'}}}]};
 const k=compileTimeline(scene), s=sampleTimeline(k,5);
 assert.ok(Math.abs(s.floor.opacity-.4)<1e-9);assert.equal(s.floor.color,'#808080');assert.equal(s.floor.enabled,true);assert.equal(s.motion.mode,'keep');assert.equal(sampleTimeline(k,10).motion.mode,'off');assert.equal(sceneTime(scene,23),3);
});
