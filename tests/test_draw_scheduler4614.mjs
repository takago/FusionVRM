import test from 'node:test';
import assert from 'node:assert/strict';
import {DrawScheduler,drawMode} from '../renderer/draw_scheduler.js';
import {readFileSync} from 'node:fs';

for(const mode of ['timer','raf'])test(mode+' schedules only its own callback from startup',()=>{
    let t=0, draws=0;const timers=[],rafs=[];
    const s=new DrawScheduler(()=>{draws++;t+=3;},mode,{now:()=>t,raf:f=>rafs.push(f),timer:(f,dt)=>timers.push([f,dt])});
    s.start();s.start();
    for(let i=0;i<20;i++){
        assert.equal(timers.length,mode==='timer'?1:0);
        assert.equal(rafs.length,mode==='raf'?1:0);
        if(mode==='timer'){const [f,dt]=timers.shift();assert.ok(dt>=1&&dt<=1000/60);t+=dt;f();}
        else{t+=16.7;rafs.shift()();}
    }
    assert.equal(draws,20);
});
test('drawing error does not permanently stop the scheduler',()=>{
    const q=[];let n=0;
    const s=new DrawScheduler(()=>{if(++n===1)throw Error('draw error');},'timer',{now:()=>0,raf:()=>assert.fail('rAF'),timer:f=>q.push(f)});
    s.start();assert.throws(()=>q.shift()());assert.equal(q.length,1);q.shift()();assert.equal(n,2);
});
test('default uses rAF; avatar selects mode before starting the scheduler',()=>{
    assert.equal(drawMode(null),'raf');assert.equal(drawMode('other'),'raf');assert.equal(drawMode('timer'),'timer');
    const source=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
    assert.match(source,/drawMode\(new URLSearchParams\(location.search\).get\("draw_mode"\)\)/);
    assert.match(source,/new DrawScheduler\(drawTick,drawingMode\).start\(\)/);
    assert.doesNotMatch(source,/requestAnimationFrame\(/);
});

test('rAF does not measure drawing duration or schedule a timer',()=>{
 const q=[];let count=0;
 const s=new DrawScheduler(()=>{count++;},'raf',{now:()=>assert.fail('clock is unused in rAF mode'),raf:f=>q.push(f),timer:()=>assert.fail('timer')});
 s.start();q.shift()();q.shift()();assert.equal(count,2);assert.equal(q.length,1);
});
