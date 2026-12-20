import test from 'node:test';
import assert from 'node:assert/strict';
import {StudioInputPolicy} from '../renderer/studio_input_policy.js';
const sample={stick:{x:1},turn:1,forward:1,yaw:1,pitch:1,zoom:1,panX:1,panY:1,buttons:[true]};
test('independent permissions and unchanged desktop controls',()=>{
 const p=new StudioInputPolicy();p.configure({rotate:false,zoom:false,pan:true,move:false,touch:false});
 assert.deepEqual(p.filter(sample),{...sample,stick:null,turn:0,forward:0,yaw:0,pitch:0,zoom:0});
 assert.equal(p.allows('touch'),false);assert.equal(p.allows('touch',false),true);assert.equal(p.filter(sample,false),sample);
});
test('manual camera persists until new scene or explicit re-enable',()=>{
 const p=new StudioInputPolicy();assert.equal(p.directorCamera,true);p.manualCamera();assert.equal(p.directorCamera,false);
 p.configure({pan:false});assert.equal(p.directorCamera,false);p.newScene();assert.equal(p.directorCamera,true);
 p.manualCamera();p.configure({director_camera:false});p.newScene();assert.equal(p.directorCamera,false);
 p.configure({director_camera:true});assert.equal(p.directorCamera,true);
});

// Exercise actual renderer pointer handlers without requiring WebGL/Three.js.
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const source=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
function mouseHarness(policy){
 const events={},log=[];
 const c={studioInput:policy,walkMode:true,vrm:{},bridge:{},director:{first:false,dynamic:false},
   canvas:{addEventListener:(k,fn)=>events[k]=fn,focus(){},setPointerCapture(){},hasPointerCapture:()=>false},
   THREE:{MathUtils:{clamp:(x,a,b)=>Math.max(a,Math.min(b,x))}},
   maskRows:{},containsMaskPoint:(_r,p)=>p.x<100,innerWidth:800,innerHeight:600,
   interruptStroll(){},touchDwell:{update(){}},touchPhysics:{cancel(){}},performance,
   panStagePixels:()=>log.push('pan'),stageSettings:{follow:false},stageChange(){},
   stageYaw:0,stagePitch:0,stageZoom:1,stageView:'free',stageBar:{view(){}},
   setStageOrbitAngles:()=>log.push('rotate'),setStageZoom:()=>log.push('zoom'),fit(){},
   stageAction:k=>log.push(k),floorHit:()=>({}),startWalk:()=>log.push('walk'),
   stageRecenter:()=>log.push('reset'),cameraMove:null,lastMouseCamera:0};
 runInNewContext(source.slice(source.indexOf('let rightBody=false;'),source.indexOf('canvas.tabIndex'))+
   source.slice(source.indexOf("canvas.addEventListener('pointerdown'"),source.indexOf("window.addEventListener('blur',cancelDrag)"))+
   source.slice(source.indexOf("canvas.addEventListener('wheel'"),source.lastIndexOf('// Simulation is scheduled independently')),c);
 const send=(type,x,y,button=0,shiftKey=false)=>events[type]({type,button,buttons:button===1?4:button===2?2:1,shiftKey,pointerId:1,clientX:x,clientY:y,screenX:x,screenY:y,preventDefault(){}});
 return {log,send,wheel:()=>events.wheel({deltaY:-1,preventDefault(){}})};
}
test('mouse permissions suppress rotation, zoom, pan and movement',()=>{
 const p=new StudioInputPolicy();p.configure({rotate:false,zoom:false,pan:false,move:false});const h=mouseHarness(p);
 h.send('pointerdown',300,300,2);h.send('pointermove',320,300,2);h.send('pointerup',320,300,2);
 h.send('pointerdown',20,30);h.send('pointermove',35,45);h.send('pointerup',35,45);
 h.send('pointerdown',300,300);h.send('pointerup',300,300);h.wheel();
 assert.deepEqual(h.log,[]);assert.equal(p.directorCamera,true);
});
test('permitted mouse camera input overrides Director, floor click does not',()=>{
 const p=new StudioInputPolicy(),h=mouseHarness(p);
 h.send('pointerdown',300,300);h.send('pointerup',300,300);assert.equal(p.directorCamera,true);
 h.send('pointerdown',300,300,2);h.send('pointermove',320,300,2);h.send('pointerup',320,300,2);
 assert.equal(p.directorCamera,false);p.newScene();h.wheel();assert.equal(p.directorCamera,false);
 assert.deepEqual(h.log,['walk','rotate','zoom']);
});
