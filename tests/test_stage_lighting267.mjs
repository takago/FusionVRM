import test from 'node:test';
import assert from 'node:assert/strict';
import {lightDirection} from '../renderer/stage-lighting.js';
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-9, `${a} != ${b}`);
function vectorClose(a,b){for(const k of ['x','y','z'])close(a[k],b[k]);}
const view=(yaw,pitch)=>({x:-Math.cos(pitch)*Math.sin(yaw),y:-Math.sin(pitch),z:-Math.cos(pitch)*Math.cos(yaw)});
for(const yaw of [0,Math.PI/2,Math.PI,-Math.PI/2])test(`camera-follow azimuth ${yaw}, pitch independent`,()=>{
    const expected={x:.5*Math.sin(yaw),y:Math.sqrt(3)/2,z:.5*Math.cos(yaw)};
    for(const pitch of [-1.55,-.5,0,.5,1.55])vectorClose(lightDirection('camera',35,60,view(yaw,pitch)),expected);
    for(const pitch of [-Math.PI/2,Math.PI/2])vectorClose(lightDirection('camera',35,60,view(yaw,pitch),{x:Math.cos(yaw),z:-Math.sin(yaw)}),expected);
});
test('fixed lighting ignores camera pose; elevation remains adjustable',()=>{
    vectorClose(lightDirection('fixed',90,45,view(0,0)),{x:Math.SQRT1_2,y:Math.SQRT1_2,z:0});
    vectorClose(lightDirection('fixed',90,45,view(2,-1)),{x:Math.SQRT1_2,y:Math.SQRT1_2,z:0});
});
test('overhead lighting points straight down toward the subject',()=>{
    vectorClose(lightDirection('overhead',90,45,view(2,-1)),{x:0,y:1,z:0});
});
test('camera follow with missing view uses fixed azimuth safely',()=>{
    vectorClose(lightDirection('camera',90,60,null),{x:.5,y:Math.sqrt(3)/2,z:0});
});
