import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import * as THREE from 'three';
import {StudioInputPolicy} from '../renderer/studio_input_policy.js';
import {containsMaskPoint} from '../renderer/performance.js';

const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const handlers=src.slice(src.indexOf('function panStagePixels'),src.indexOf('canvas.tabIndex'))+
    src.slice(src.indexOf("canvas.addEventListener('pointerdown'"),src.indexOf("window.addEventListener('blur'",src.indexOf('function finishDrag')));
function setup(walkMode=true,follow=true,yaw=42,pitch=26,sway=5){
    const events={},log=[],camera=new THREE.PerspectiveCamera(19,1.6,.01,100);
    camera.setViewOffset(1600,1000,-120,60,1600,1000);
    const stageTarget=new THREE.Vector3(.3,1,.2),pivot=new THREE.Vector3(-.1,1.3,1);
    const radians=THREE.MathUtils.degToRad;
    function fit(){
        camera.rotation.set(-radians(pitch),radians(yaw+sway),0,'YXZ');
        camera.position.copy(stageTarget).sub(pivot).applyAxisAngle(new THREE.Vector3(0,1,0),radians(sway)).add(pivot)
            .add(new THREE.Vector3(0,0,6).applyQuaternion(camera.quaternion));
        camera.updateMatrixWorld();
    }
    fit();
    const c={studioInput:new StudioInputPolicy(),director:{first:false,dynamic:false},switchCamera(){},THREE,walkMode,stageSettings:{follow},camera,stageTarget,stageYaw:yaw,stagePitch:pitch,fit,radians,
        cameraMove:{},currentFrame:{},frameTarget:()=>pivot,avatarPivot:()=>pivot.clone(),innerWidth:1600,innerHeight:1000,
        canvas:{addEventListener:(k,v)=>events[k]=v,focus(){},setPointerCapture(){},hasPointerCapture:()=>false},
        vrm:{},bridge:{},stageAction:op=>log.push(op),stageBar:{view(){}},setStageOrbitAngles:()=>log.push('rotate'),interruptStroll(){},touchDwell:{update(){}},touchPhysics:{cancel(){}},performance,
        containsMaskPoint,maskRows:{w:160,h:100,rects:[[10,10,10,10]]},dragMessage:k=>log.push(k),
        floorHit:()=>({}),startWalk:()=>log.push('walk'),stageChange:s=>c.stageSettings=s};
    runInNewContext(handlers,c);
    const send=(type,x,y,button=0)=>events[type]({type,button,buttons:button===1?4:button===2?2:1,shiftKey:button===1,pointerId:1,
        clientX:x,clientY:y,screenX:x,screenY:y,preventDefault(){}});
    return {c,log,send,project:()=>pivot.clone().project(camera)};
}
for(const follow of [true,false])for(const angles of [[0,0,0],[42,26,5],[-160,89.9,0]]){
    test('stage body drag preserves follow '+follow+' at '+angles,()=>{
        const {send,c,project,log}=setup(true,follow,...angles),before=project();
        send('pointerdown',150,150);send('pointermove',300,240);send('pointermove',360,220);send('pointerup',360,220);
        const delta=project().sub(before);
        assert.ok(Math.abs(delta.x*800-210)<1e-7 && Math.abs(delta.y*(-500)-70)<1e-7);
        assert.equal(c.stageSettings.follow,follow);assert.equal(c.cameraMove,null);assert.deepEqual(log,[]);
    });
}
test('floor clicks walk, floor drags and cancelled clicks do not',()=>{
    const {send,c,log}=setup(),before=c.stageTarget.clone();
    send('pointerdown',300,300);send('pointermove',150,150);send('pointerup',150,150);
    send('pointerdown',300,300);send('pointercancel',300,300);
    send('pointerdown',300,300);send('pointerup',300,300);
    assert.deepEqual(log,['walk']);assert.ok(before.equals(c.stageTarget));
});
test('desktop drag stays native, Shift-middle stage drag still disables follow',()=>{
    const {send,log}=setup(false);
    send('pointerdown',150,150);send('pointermove',310,200);send('pointerup',310,200);
    assert.deepEqual(log,['start','move','end']);
    const stage=setup();stage.send('pointerdown',150,150,1);stage.send('pointermove',240,200,1);
    assert.equal(stage.c.stageSettings.follow,false);
});

test('stage right click opens settings only on the avatar and tolerates 5px jitter',()=>{
    const {send,log}=setup();
    send('pointerdown',150,150,2);send('pointermove',153,154,2);send('pointerup',153,154,2);
    send('pointerdown',350,350,2);send('pointerup',350,350,2);
    send('pointerdown',150,150,2);send('pointercancel',150,150,2);
    send('pointerdown',150,150,2);send('pointerup',156,150,2);
    assert.deepEqual(log,['settings']);
});
test('right drags rotate even if they return to the initial position',()=>{
    for(const x of [150,350]){
        const {send,log}=setup();
        send('pointerdown',x,150,2);send('pointermove',x+6,150,2);
        send('pointermove',x,150,2);send('pointerup',x,150,2);
        assert.deepEqual(log,['rotate','rotate']);
    }
});

test('mode switch cancels a captured stage drag before the next desktop drag',()=>{
    const {c,send,log}=setup();
    c.canvas.hasPointerCapture=()=>true;
    c.canvas.releasePointerCapture=id=>log.push(id);
    send('pointerdown',150,150,2);
    c.cancelDrag();
    c.walkMode=false;
    send('pointerup',150,150,2);
    send('pointerdown',150,150);send('pointermove',180,160);send('pointerup',180,160);
    assert.deepEqual(log,[1,'start','move','end',1]);
});
