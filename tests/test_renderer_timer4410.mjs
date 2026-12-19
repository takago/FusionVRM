import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const source=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
test('renderer updates Timer exactly once per simulation tick, before reading delta',()=>{
    const init=source.slice(source.indexOf('const timer=new THREE.Timer()'),source.indexOf('let time=0;')+'let time=0;'.length);
    const prefix=source.slice(source.indexOf('function tick(now='),source.indexOf('updateStageInput(dt);'));
    const events=[], doc={};
    let delta=.016;
    class Timer {connect(d){assert.equal(d,doc);events.push('connect');} reset(){events.push('reset');} update(t){events.push(['update',t]);} getDelta(){events.push('delta');return delta;}}
    const context={THREE:{Timer},document:doc,metrics:{enabled:false},requestAnimationFrame(){events.push('raf');},performance};
    runInNewContext(init+'\n'+prefix+'return {dt,time};}\ntimer.reset();globalThis.step=tick;',context);
    assert.deepEqual(events,['connect','reset']);
    const first=context.step(100);
    assert.equal(first.dt,.016);assert.equal(first.time,.016);
    delta=2;
    const second=context.step(2100);
    assert.equal(second.dt,.05);assert.equal(second.time,.066);
    assert.deepEqual(events,['connect','reset','raf',['update',100],'delta','raf',['update',2100],'delta']);
});

test('renderer has no secondary pose simulation watchdog',()=>{
    assert.doesNotMatch(source,/fusionvrmPoseWatchdog|function poseWatchdog\(|function advanceTick\(/);
});
