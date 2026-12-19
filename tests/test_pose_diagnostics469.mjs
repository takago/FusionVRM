import test from 'node:test';
import assert from 'node:assert/strict';
import {PoseDiagnostics} from '../renderer/pose_diagnostics.js';

test('pose diagnostics distinguish simulation, draw and successful samples',()=>{
    const d=new PoseDiagnostics(0);
    for(let i=1;i<=60;i++){
        d.tick(i*1000/60);
        if(i%2===0)d.draw();
        if(i%3===0){d.attempt();if(i===6)d.error('sample',new TypeError('private'));else d.sample(i*1000/60);}
    }
    assert.equal(d.report(999,{}),null);
    const r=d.report(1000,{visibility:'visible',focused:false});
    assert.equal(r.tick_fps,60);assert.equal(r.draw_fps,30);assert.equal(r.sample_fps,19);
    assert.equal(r.sample_errors,1);assert.equal(r.last_error,'sample:TypeError');assert.equal(r.sample_gap_ms,100);
    d.tick(2100);const next=d.report(2100,{});assert.equal(next.tick_gap_ms,1100);assert.equal(next.sample_errors,0);
});

test('direct probe keeps cumulative counters across reporting periods and shows stale ages',()=>{
    const d=new PoseDiagnostics(0);
    d.tick(50);d.draw();d.attempt();d.sample(50);d.wire();
    d.report(1000,{});d.phase='idle';
    assert.deepEqual(d.probe(3000,{model:true}),{tick_count:1,draw_count:1,sample_count:1,wire_count:1,last_tick_age_ms:2950,last_sample_age_ms:2950,phase:'idle',model:true});
    d.tick(3050);d.draw();d.sample(3050);
    const p=d.probe(3100,{});assert.equal(p.tick_count,2);assert.equal(p.sample_count,2);assert.equal(p.wire_count,1);assert.equal(p.last_tick_age_ms,50);
});
