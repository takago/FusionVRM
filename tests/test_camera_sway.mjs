import assert from 'node:assert/strict';
import {swayTarget,advanceSway,SWAY_DEGREES} from '../renderer/camera_sway.js';
let min=0,max=0;
for(let t=0;t<140;t+=.01){const y=swayTarget(t,true);assert.ok(Math.abs(y)<=SWAY_DEGREES+1e-9);min=Math.min(min,y);max=Math.max(max,y);}
assert.ok(min<-4&&max>4);
let x=5;for(let i=0;i<120;i++){const next=advanceSway(x,i/60,1/60,false);assert.ok(next>=0&&next<=x);x=next;}assert.ok(x<.01);
assert.equal(advanceSway(3,10,0,true),3);
console.log('camera sway tests passed');
