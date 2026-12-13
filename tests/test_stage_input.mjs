import test from 'node:test';
import assert from 'node:assert/strict';
import {readStageInput,deadzone,walkingSpeed,CAMERA_VIEWS,FRAMINGS,cycleChoice,shortestAngle,presetAngles,createButtonEdges,createModeSwitchLatch} from '../renderer/stage_input.js';
const empty=()=>new Set();
test('keyboard driving and run without a controller',()=>{
    let i=readStageInput(new Set(['KeyW','KeyD','ShiftLeft']),null,.18);
    assert.equal(i.forward,1);assert.equal(i.turn,1);assert.equal(i.run,true);
    i=readStageInput(new Set(['KeyW','KeyS','KeyD','KeyA']),null,.18);assert.equal(i.forward,0);assert.equal(i.turn,0);
});
test('analog deadzone and proportional speed',()=>{
    assert.equal(deadzone(.1,.18),0);assert.equal(deadzone(-1,.18),-1);assert.equal(deadzone(1,.18),1);
    const i=readStageInput(empty(),{axes:[.59,-.59,-1,.1],buttons:[false,true,false,false,false,false,false,true]},.18);
    assert.equal(i.forward,0);assert.equal(i.turn,0);assert.ok(Math.abs(i.stick.x-Math.SQRT1_2)<1e-9);assert.ok(Math.abs(i.stick.y-Math.SQRT1_2)<1e-9);assert.equal(i.yaw,-1);assert.equal(i.pitch,0);assert.equal(i.run,true);assert.equal(i.zoom,1);
});
test('browser standard GamepadButton and Linux fallback have same control mapping',()=>{
    const buttons=Array.from({length:16},(_,i)=>[1,4,7,9,12].includes(i));const pad={axes:[1,0,0,0],buttons};
    assert.deepEqual(readStageInput(empty(),pad,.18),readStageInput(empty(),{...pad,buttons:buttons.map(pressed=>({pressed}))},.18));
    assert.equal(readStageInput(empty(),pad,.18).buttons[9],true);assert.equal(readStageInput(empty(),null,.18).buttons[9],false);
});

test('native pad works even if the transparent Qt window has no web focus',async()=>{
    const {selectStagePad}=await import('../renderer/stage_input.js');
    const native={axes:[0,-1,0,0],buttons:[]},browser={axes:[0,0,0,0]};
    assert.equal(selectStagePad(native,browser,false,100),native);
    assert.equal(selectStagePad(native,browser,true,100),native);
    assert.equal(selectStagePad(native,browser,true,800),browser);
    assert.equal(selectStagePad(native,browser,false,800),null);
    assert.equal(selectStagePad(native,browser,true,100,true),null);
    assert.equal(readStageInput(empty(),selectStagePad(native,browser,false,100),.18).stick.y,1);
});

test('active Web pad can replace neutral native pad; native wins if active',async()=>{
    const {selectStagePad,padDiagnostic}=await import('../renderer/stage_input.js');
    const neutral={axes:[0,0,0,0],buttons:[],events:12},active={axes:[0,-.8,0,0],buttons:[]};
    assert.equal(selectStagePad(neutral,active,true,100),active);
    assert.equal(selectStagePad(neutral,active,false,100),neutral);
    assert.equal(selectStagePad(active,active,true,100),active);
    assert.match(padDiagnostic(neutral),/イベント 12/);
});

test('lateral walking adds a small forward speed rather than a stationary spin',()=>{
    assert.equal(walkingSpeed(0,0,false),0);assert.equal(walkingSpeed(1,0,false),.7);assert.equal(walkingSpeed(-1,0,false),.7);
    assert.equal(walkingSpeed(1,1,false),1.4);assert.equal(walkingSpeed(0,-1,true),4);
    assert.equal(walkingSpeed(.5,0,false),.35);
});
test('shared mapping: analog triggers zoom, B runs and D-pad pans',()=>{
    const buttons=Array.from({length:16},(_,i)=>[1,12,15].includes(i));
    const i=readStageInput(empty(),{axes:[.5,-.8,.7,-.5],buttons,triggers:[.25,.75]});
    assert.equal(i.run,true);assert.ok(Math.abs(i.zoom-.5/.98)<1e-9);assert.equal(i.panX,1);assert.equal(i.panY,1);assert.ok(i.yaw>0&&i.pitch<0&&i.stick.y>0);
    const browser=buttons.map((pressed,i)=>({pressed,value:i===6?.25:i===7?.75:+pressed}));
    assert.deepEqual(i,readStageInput(empty(),{axes:[.5,-.8,.7,-.5],buttons:browser}));
    const shoulder=readStageInput(empty(),{buttons:[false,false,false,false,true,true]});assert.equal(shoulder.zoom,0);assert.equal(shoulder.run,false);
});
test('camera and framing cycle, shortest arc and underside',()=>{
    assert.equal(cycleChoice(CAMERA_VIEWS,'front',1),'back');assert.equal(cycleChoice(CAMERA_VIEWS,'back',-1),'front');
    assert.equal(cycleChoice(FRAMINGS,'bust'),'face');assert.equal(cycleChoice(FRAMINGS,'face'),'full');
    assert.equal(shortestAngle(350,10),20);assert.equal(shortestAngle(10,350),-20);assert.equal(presetAngles('bottom',30).pitch,-89.9);
});
test('button edges only once and require neutral sample after pause',()=>{
    const e=createButtonEdges(),off=Array(16).fill(false),on=off.map((_,i)=>i===0||i===11);
    assert.equal(e(on)(0),false);e(off);let edge=e(on);assert.equal(edge(0),true);assert.equal(edge(11),true);assert.equal(e(on)(0),false);e(null);assert.equal(e(on)(0),false);
});

test('START switches once per press across mode transitions and missing samples',()=>{
    const toggle=createModeSwitchLatch();
    const sample=(pressed,web=false)=>({buttons:Array.from({length:16},(_,i)=>web?{pressed:i===9&&pressed}:i===9&&pressed)});
    assert.equal(toggle(sample(false)),false);
    assert.equal(toggle(sample(true)),true);
    assert.equal(toggle(sample(true,true)),false);
    assert.equal(toggle(null),false);
    assert.equal(toggle(sample(true)),false);
    assert.equal(toggle(sample(false)),false);
    assert.equal(toggle(sample(true,true)),true);
});
test('START held during pause or startup cannot switch until released',()=>{
    const toggle=createModeSwitchLatch();
    const released={buttons:Array(16).fill(false)},held={buttons:released.buttons.map((_,i)=>i===9)};
    assert.equal(toggle(held),false);
    assert.equal(toggle(released),false);
    assert.equal(toggle(held,false),false);
    assert.equal(toggle(held),false);
    assert.equal(toggle(released),false);
    assert.equal(toggle(held),true);
});
