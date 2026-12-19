import test from 'node:test';
import {StudioInputPolicy} from '../renderer/studio_input_policy.js';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {readStageInput, selectStagePad, padDiagnostic, createButtonEdges, createModeSwitchLatch, cycleChoice, CAMERA_VIEWS} from '../renderer/stage_input.js';
const source=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const section=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b));
const code=section('function viewAngles()', 'function stagePreset(')+section('function saveDesktopPadCamera(', '\nconst destination=');
for(const walkMode of [false,true])test(`actual shared pad handler: ${walkMode?'stage':'desktop'}`,()=>{
    let moves=[],pan=[],messages=[],saves=[],shots=0,mics=0,framings=0,presets=[],resets=0;
    const neutral=Array(16).fill(false),btn=(...idx)=>neutral.map((_,i)=>idx.includes(i));
    const c={studioInput:new StudioInputPolicy(),director:{first:false},switchCamera(){},interruptStroll(){},walkMode,vrm:{},desktopPadEnabled:true,desktopStage:true,desktopPadDirty:false,desktopPadLastSave:0,desktopPadLastMove:0,cameraYaw:0,walkYawBias:0,cameraSway:0,cameraPitch:0,cameraZoom:1,stageYaw:0,stagePitch:0,stageZoom:1,framing:'full',stageView:'free',cameraPresetIndex:'front',cameraMove:null,nativePadAt:500,nativePadStatus:'pad',nativePadPaused:false,nativePad:{axes:[0,0,0,0],buttons:neutral},manualError:'',stageSettings:{deadzone:.18,follow:true},stageKeys:new Set(),performance:{now:()=>500},document:{hidden:false,hasFocus:()=>false},navigator:{},stageBar:{pad(){},view(){}},manualDrive(...args){moves.push(args)},manualStop(){},fit(){},panView(...args){pan.push(args)},bridge:{toggleMic(){mics++},stageAction(op,value){saves.push([op,value])}},earButton:{disabled:false,getAttribute:()=>false},statusHUD:{message(t){messages.push(t)}},stageRecenter(){resets++},stageCapture(){shots++},stagePreset(v){presets.push(v)},cycleFraming(){framings++},stageChange(v){c.stageSettings=v},setStageZoom(z){c.stageZoom=z},setStageOrbitAngles(y,p){c.stageYaw=y;c.stagePitch=p},setOrbitAngles(y,p){c.cameraYaw=y;c.cameraPitch=p},THREE:{MathUtils:{clamp:(v,a,b)=>Math.max(a,Math.min(b,v))}},readStageInput,selectStagePad,padDiagnostic,buttonEdges:createButtonEdges(),modeSwitch:createModeSwitchLatch(),cycleChoice,CAMERA_VIEWS};
    const step=(buttons=neutral,axes=[0,0,0,0],triggers=[0,0])=>{c.nativePad={buttons,axes,triggers};runInNewContext('updateStageInput(.05)',c);};
    runInNewContext(code,c);step();step(btn(1,12,15),[.5,-.8,.7,-.5],[0,.75]);
    assert.equal(moves.at(-1)[0],0);assert.equal(moves.at(-1)[1],0);assert.equal(moves.at(-1)[2],true);assert.ok(moves.at(-1)[4].x>0&&moves.at(-1)[4].y>0);assert.deepEqual(pan.at(-1),[1,1,.05]);
    assert.ok((walkMode?c.stageZoom:c.cameraZoom)>1);assert.ok((walkMode?c.stageYaw:c.cameraYaw)<0);
    step(btn(0,3,5,10,11));step(btn(0,3,5,10,11));
    assert.equal(mics,1);assert.equal(shots,1);assert.equal(framings,1);assert.deepEqual(presets,['back']);assert.equal(c.stageSettings.follow,false);
    step();step(btn(2));assert.equal(resets,1);step();step(btn(9));assert.deepEqual(saves.at(-1),['mode',walkMode?'desktop':'stage']);
    // The renderer is unfocused (e.g. Chat is active), but all native inputs work.
    step();const before=[moves.length,pan.length,shots,mics,framings,presets.length];
    const switches=()=>saves.filter(([op])=>op==='mode').length;
    const n=switches();step(btn(0,3,5,10,12),[.5,-.8,.7,-.5],[0,.75]);
    assert.deepEqual([moves.length,pan.length,shots,mics,framings,presets.length],before.map(v=>v+1));
    step();step(btn(9));step(btn(9));assert.equal(switches(),n+1);
    // Modal/popup blocks every input, including START, until released.
    c.nativePadPaused=true;step();const blocked=[moves.length,pan.length,shots,mics,framings,presets.length];
    step(btn(0,3,5,9,10,12),[.5,-.8,.7,-.5],[0,.75]);assert.equal(switches(),n+1);
    assert.deepEqual([moves.length,pan.length,shots,mics,framings,presets.length],blocked);
    c.nativePadPaused=false;step(btn(9));assert.equal(switches(),n+1);step();step(btn(9));assert.equal(switches(),n+2);
    c.nativePadAt=-1000;step();step(btn(9));assert.equal(switches(),n+2);

});
