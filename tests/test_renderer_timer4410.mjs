import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {SimulationClock} from '../renderer/simulation_clock.js';
const source=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');

test('simulation and drawing have independent schedulers',()=>{
    const sim=source.slice(source.indexOf('function simulationTick('),source.indexOf('function drawTick('));
    const draw=source.slice(source.indexOf('function drawTick('),source.indexOf('function updateAvatarSimulation('));
    assert.match(sim,/updateAvatarSimulation\(now,dt\)/);
    assert.doesNotMatch(sim,/requestAnimationFrame|renderStageFrame\(/);
    assert.doesNotMatch(draw,/requestAnimationFrame\(/);
    assert.match(source,/new DrawScheduler\(drawTick,drawingMode\).start\(\)/);
    assert.match(draw,/renderStageFrame\(/);
    assert.doesNotMatch(draw,/updateAvatarSimulation\(|simulationClock\.step/);
    assert.match(source,/setTimeout\(scheduleSimulation/);
    assert.match(source,/__fusionvrmSimulationPulse=\(\)=>simulationClock\.step/);
});

test('normal and assisted updates share one delta and cannot double-advance',()=>{
    const updates=[];
    const c=new SimulationClock((now,dt)=>{updates.push([now,dt]);assert.equal(c.step(now+30,true),false);},0);
    assert.equal(c.step(16),true);
    assert.equal(c.step(17,true),false);
    assert.equal(c.step(40,true),true);
    assert.equal(c.step(41),false);
    assert.equal(c.step(56),true);
    assert.deepEqual(updates,[[16,.016],[40,.024],[56,.016]]);
});

test('no catch-up burst after long hidden interval; monotonic clock resumes',()=>{
    let total=0, count=0;
    const c=new SimulationClock((now,dt)=>{total+=dt;count++;},0);
    for(let t=25;t<=1000;t+=25)assert.equal(c.step(t,true),true);
    assert.ok(Math.abs(total-1)<1e-9);
    assert.equal(c.step(71000,true),true);
    assert.equal(count,41);assert.ok(Math.abs(total-1.05)<1e-9);
    assert.equal(c.step(71016),true);
    assert.ok(Math.abs(total-1.066)<1e-9);
    assert.equal(c.step(70000),false);
});

test('a failing simulation step does not lock the clock',()=>{
    let calls=0;
    const c=new SimulationClock(()=>{if(++calls===1)throw Error('failure');},0);
    assert.throws(()=>c.step(16));
    assert.equal(c.step(32),true);
    assert.equal(c.running,false);
});
