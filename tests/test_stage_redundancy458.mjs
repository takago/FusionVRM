import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {compileTimeline,sceneTime,sampleTimeline} from '../renderer/director_timeline.js';
const source=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const part=(src,a,b)=>src.slice(src.indexOf(a),src.indexOf(b));
test('capture updates the stage once before both opaque and transparent passes',()=>{
    const events=[],scene={background:'original'},destination={visible:true};
    const c={vrm:{},scene,destination,horizontalAvatarPosition:()=>({}),camera:{},studioInput:{options:{effects_follow:true}},desktopStage:false,
        stage:{update(){events.push('update');scene.background='updated';},photoBackground(){return 'photo';},maskRender(fn){const old=scene.background;scene.background=null;try{return fn();}finally{scene.background=old;}}},
        renderAvatar(){events.push([scene.background,destination.visible]);},renderer:{domElement:{toDataURL:()=> 'image'}},bridge:{stageAction(op){assert.equal(op,'capture');}},framePacer:{invalidate(){}},console};
    runInNewContext(part(source,'function stageCapture(){','function stageAction(')+'\nstageCapture();',c);
    assert.deepEqual(events,['update',['updated',false],[null,false]]);assert.equal(scene.background,'updated');assert.equal(destination.visible,true);
});
test('timeline interpolation is shared only at identical scene time',()=>{
    const src=readFileSync(new URL('../renderer/director_layer.js',import.meta.url),'utf8');let samples=0;
    const sample=runInNewContext('('+part(src,'    sample(){','    batch(p){').trim().replace('sample(){','function(){')+')',{sceneTime,sampleTimeline:(...args)=>{samples++;return sampleTimeline(...args);}});
    const plan={duration:10,loop:false,base:{camera:{yaw:0}},timeline:[{at:10,set:{camera:{yaw:100}}}]};
    const d={plan,enabled:true,elapsed:2,keys:compileTimeline(plan),sampleTime:null};
    assert.equal(sample.call(d).camera.yaw,20);assert.equal(sample.call(d).camera.yaw,20);assert.equal(samples,1);
    d.elapsed=3;assert.equal(sample.call(d).camera.yaw,30);assert.equal(samples,2);
    d.enabled=false;assert.equal(sample.call(d),null);d.enabled=true;assert.equal(sample.call(d).camera.yaw,30);assert.equal(samples,2);
    d.sampleTime=null;assert.equal(sample.call(d).camera.yaw,30);assert.equal(samples,3);
});
