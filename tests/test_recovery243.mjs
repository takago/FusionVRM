import test from 'node:test';
import assert from 'node:assert/strict';
import {classifyStanding} from '../renderer/pose_constraints.js';
const pose=y=>({hipsOffset:[0,y,0]});
test('standing, crouching, lying and inverted torso',()=>{
 assert.equal(classifyStanding(pose(0),[0,.9,0],[0,1.5,0]).standing,true);
 assert.equal(classifyStanding(pose(-.3),[0,.6,0],[0,1.2,0]).standing,false);
 assert.equal(classifyStanding(pose(0),[0,.9,0],[.6,.9,0]).standing,false);
 assert.equal(classifyStanding(pose(0),[0,.9,0],[0,.3,0]).standing,false);
 assert.equal(classifyStanding(pose(0),[0,.9,0],undefined),null);
 assert.equal(classifyStanding(pose(0),[0,.9,0],[0,.9,0]),null);
});
test('thresholds and horizontal world displacement',()=>{
 const a=Math.PI/6;
 assert.equal(classifyStanding(pose(-.18),[5,1,4],[5+Math.sin(a),1+Math.cos(a),4]).standing,true);
 assert.equal(classifyStanding(pose(-.181),[5,1,4],[5,2,4]).standing,false);
});
