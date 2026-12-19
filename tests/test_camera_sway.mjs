import assert from 'node:assert/strict';
import {swayTarget,advanceSway,SWAY_DEGREES} from '../renderer/camera_sway.js';
let min=0,max=0;
for(let t=0;t<140;t+=.01){const y=swayTarget(t,true);assert.ok(Math.abs(y)<=SWAY_DEGREES+1e-9);min=Math.min(min,y);max=Math.max(max,y);}
assert.ok(min<-4&&max>4);
let x=5;for(let i=0;i<120;i++){const next=advanceSway(x,i/60,1/60,false);assert.ok(next>=0&&next<=x);x=next;}assert.ok(x<.01);
assert.equal(advanceSway(3,10,0,true),3);
console.log('camera sway tests passed');

import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {SWAY_DEFAULTS,swayAllowed} from '../renderer/camera_sway.js';

const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const decision=src.slice(src.indexOf('const busy=!!(walker'),src.indexOf('const nextSway='));
function allowed(overrides={}) {
    return runInNewContext(decision+'swayEnabled',{
        stageSettings:{follow:false,stroll:true},swayOptions:SWAY_DEFAULTS,swayAllowed,
        performance:{now:()=>5000},lastMouseCamera:0,desktopPadLastMove:0,dragPointer:null,
        walkMode:false,walker:null,action:null,poseTransition:null,frameTransition:null,cameraMove:null,cameraTransition:{active:false},...overrides
    });
}
test('idle sway is independent of follow and rests during a stroll',()=>{
    for(const follow of [true,false])for(const stroll of [true,false])
        assert.equal(allowed({stageSettings:{follow,stroll}}),true);
    for(const key of ['action','walker','poseTransition','frameTransition','cameraMove','dragPointer'])
        assert.equal(allowed({[key]:1}),false);
});
test('stage opt-in and global disable',()=>{
    assert.equal(allowed({walkMode:true}),false);
    assert.equal(allowed({walkMode:true,swayOptions:{enabled:true,stage:true}}),true);
    for(const walkMode of [false,true])assert.equal(allowed({walkMode,swayOptions:{enabled:false,stage:true}}),false);
});
test('resume two seconds after the last camera input',()=>{
    for(const key of ['lastMouseCamera','desktopPadLastMove']){
        assert.equal(allowed({[key]:3001}),false);
        assert.equal(allowed({[key]:3000}),true);
    }
});
test('angle and period scale the original waveform independently',()=>{
    for(let t=0;t<25;t+=.02)
        assert.ok(Math.abs(swayTarget(t*2,true,{degrees:3,period:20})-swayTarget(t,true)/2)<1e-8);
});
