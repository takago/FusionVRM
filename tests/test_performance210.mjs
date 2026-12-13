import assert from 'node:assert/strict';
import {test} from 'node:test';
import {FramePacer,FloorMaskCache,maskRuns,Metrics} from '../renderer/performance.js';

function coverage(rects,w,h){
    return Array.from({length:w*h},(_,i)=>rects.some(([x,y,rw,rh])=>i%w>=x&&i%w<x+rw&&Math.floor(i/w)>=y&&Math.floor(i/w)<y+rh));
}
function oldMask(w,h,test,pad){
    const rects=[];
    for(let y=0;y<h;y++){
        let start=-1;
        for(let x=0;x<=w;x++){
            const on=x<w&&test(x,y);
            if(on&&start<0)start=x;
            if(!on&&start>=0){const a=Math.max(0,start-(pad?1:0)),b=Math.min(w,x+(pad?1:0));rects.push([a,y,b-a,1]);start=-1;}
        }
    }
    return rects;
}
test('coalesced body/floor masks preserve all pixels including one-pixel gaps and edges',()=>{
    let state=12345;
    for(let i=0;i<100;i++){
        const w=19,h=13,pixels=Array.from({length:w*h},()=>((state=(Math.imul(state,1664525)+1013904223)>>>0)&128)!==0);
        const hit=(x,y)=>pixels[y*w+x];
        for(const pad of [false,true])assert.deepEqual(coverage(maskRuns(w,h,hit,pad),w,h),coverage(oldMask(w,h,hit,pad),w,h));
    }
    assert.deepEqual(maskRuns(10,10,()=>true,true),[[0,0,10,10]]);
});
test('unchanged projection reuses floor mask without raycasts; any new key invalidates',()=>{
    const cache=new FloorMaskCache();let calls=0;
    const hit=(x,y)=>{calls++;return x+y<10;};
    const first=cache.get('camera1',16,16,hit);assert.equal(calls,256);assert.equal(cache.hit,false);
    assert.equal(cache.get('camera1',16,16,hit),first);assert.equal(calls,256);assert.equal(cache.hit,true);
    cache.get('camera2',16,16,hit);assert.equal(calls,512);assert.equal(cache.hit,false);
    cache.clear();cache.get('camera2',16,16,hit);assert.equal(calls,768);
});
test('idle and active pacing respects refresh cadence and switches immediately',()=>{
    for(const hz of [60,120,144]){
        const p=new FramePacer();let frames=0;
        for(let i=0;i<hz*10;i++)if(p.due(i*1000/hz,30))frames++;
        assert.ok(Math.abs(frames-300)<=1,`${hz}: ${frames}`);
        assert.equal(p.due(10000,60),true);
        assert.equal(p.due(10001,60),false);
        assert.equal(p.due(10002,0),true);
        assert.equal(p.due(10003,0),true);
        p.invalidate();assert.equal(p.due(10004,30),true);
    }
});
test('no render catch-up burst after a stall',()=>{
    const p=new FramePacer();p.due(0,30);assert.ok(p.due(9000,30));assert.equal(p.due(9001,30),false);assert.equal(p.delta,.1);
});
test('metrics are opt-in and aggregate without stale counters',()=>{
    const m=new Metrics();assert.equal(m.sample(15000),null);
    m.configure(true,1000);m.frames=300;m.ticks=600;m.render=600;m.masks=80;m.mask=400;m.bytes=10000;m.floorHits=79;m.floorMisses=1;
    const r=m.sample(11000);assert.equal(r.fps,30);assert.equal(r.simulation_hz,60);assert.equal(r.render_ms,2);assert.equal(r.mask_ms,5);assert.equal(r.floor_hits,79);assert.equal(r.mask_bytes_s,1000);
    assert.equal(m.sample(11001),null);assert.equal(m.frames,0);
});

test('mask hit coordinates respect scaling and half-open edges',async()=>{
    const {containsMaskPoint}=await import('../renderer/performance.js');
    const mask={w:10,h:10,rects:[[2,3,4,2]]};
    assert.equal(containsMaskPoint(mask,{x:20,y:60},100,200),true);
    assert.equal(containsMaskPoint(mask,{x:60,y:60},100,200),false);
    assert.equal(containsMaskPoint(mask,{x:20,y:100},100,200),false);
});
