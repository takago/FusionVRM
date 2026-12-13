import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {HorizontalCameraFollow,transferSwayOffset} from '../renderer/camera_follow.js';
import {orbitPoint,orbitOffset} from '../renderer/camera_orbit.js';
import {frameFor,interpolateFrame} from '../renderer/framing.js';
import {stageProjection} from '../renderer/desktop_stage.js';
import {perspectiveLens,subjectDepthOffset} from '../renderer/camera_lens.js';
const v=(x=0,y=0,z=0)=>({x,y,z});
const plus=(a,b)=>v(a.x+b.x,a.y+b.y,a.z+b.z);
const sub=(a,b)=>v(a.x-b.x,a.y-b.y,a.z-b.z);
const close=(a,b)=>{for(const k of ['x','y','z'])assert.ok(Math.abs(a[k]-b[k])<1e-8,`${k}: ${a[k]} != ${b[k]}`);};
test('normal mode follows thousands of small VRMA displacements without relative drift',()=>{
    const f=new HorizontalCameraFollow(),offset=v(.2,.3,-.5),original={...offset};
    for(let i=0;i<10000;i++){
        const position=v(i*.006,Math.sin(i),i*-.012);
        f.update(position,offset,true);
        close(sub(offset,v(position.x,0,position.z)),original);
        assert.equal(f.update(position,offset,true),false);
    }
});
test('VRMA hips commit does not double-count displacement; Y is ignored',()=>{
    const f=new HorizontalCameraFollow(),offset=v();
    let root=v(1,0,2),hip=v(.3,.8,-.4);
    f.update(plus(root,hip),offset,true);
    close(offset,v(1.3,0,1.6));
    root=plus(root,v(hip.x,0,hip.z));hip=v(0,1.1,0);
    assert.equal(f.update(plus(root,hip),offset,true),false);
    close(offset,v(1.3,0,1.6));
});
test('walking starts at the effective displayed position and camera is fixed; resume without a jump',()=>{
    const f=new HorizontalCameraFollow(),root=v(7,0,-4),hip=v(.2,0,-.6),offset=v(.1,.3,.2);
    const position=plus(root,hip);f.update(position,offset,true);
    const relative=sub(position,offset);
    f.rebase(root,position,offset);
    close(plus(root,hip),v());close(sub(plus(root,hip),offset),relative);
    const fixed={...offset};
    f.update(v(2,0,-3),offset,false);close(offset,fixed);
    assert.equal(f.update(v(2,0,-3),offset,true),false);
    f.update(v(2.4,0,-3.3),offset,true);close(offset,plus(fixed,v(.4,0,-.3)));
    f.reset();close(v(f.x,0,f.z),v());
});
test('sway folding and unfolding preserve the actual camera target and position',()=>{
    const target=v(.1,.85,.3),offset=v(2,.3,-1),pivot=v(1,.85,-2),angle=.09;
    const folded=transferSwayOffset(target,offset,pivot,angle);
    close(plus(target,folded),orbitPoint(plus(target,offset),pivot,angle));
    close(transferSwayOffset(target,folded,pivot,-angle),offset);
});
// Exercise the actual renderer functions with minimal vector/camera doubles.
const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const fn=(a,b)=>src.slice(src.indexOf(a),src.indexOf(b));
const code=fn('function setWalkMode(','let emotional=')+fn('function frameTarget(','function modelAspects()');
class V {
    constructor(x=0,y=0,z=0){this.set(x,y,z);}
    set(x,y,z){Object.assign(this,{x,y,z});return this;}
    clone(){return new V(this.x,this.y,this.z);}
    add(a){return this.set(this.x+a.x,this.y+a.y,this.z+a.z);}
    sub(a){return this.set(this.x-a.x,this.y-a.y,this.z-a.z);}
    copy(a){return this.set(a.x,a.y,a.z);}
    addScaledVector(a,k){return this.set(this.x+a.x*k,this.y+a.y*k,this.z+a.z*k);}
}
function context(framing='full',activeHip=false){
    const position=new V(2,0,-3),hip={position:new V(.25,.9,-.6),parent:null};
    const camera={position:new V(),look:null,setViewOffset(){},clearViewOffset(){},lookAt(x,y,z){this.look=v(x,y,z);},updateMatrixWorld(){},getWorldDirection(out){const d=sub(this.look,this.position),n=Math.hypot(d.x,d.y,d.z);return out.set(d.x/n,d.y/n,d.z/n);}};
    const c={strolling:false,interruptStroll(){},strollSchedule:{reset(){}},desktopPadDirty:false,desktopPadLastMove:0,performance:{now:()=>1},light:{position:new V(),target:{position:new V(),updateMatrixWorld(){}}},saveDesktopPadCamera(){},vrm:{humanoid:{getNormalizedBoneNode(){return hip;}}},avatarRoot:{position,localToWorld(p){return p.add(position);},updateMatrixWorld(){}},motionHipRest:activeHip?new V(0,.9,0):null,hip,camera,THREE:{Vector3:V,MathUtils:{degToRad:x=>x*Math.PI/180}},
        cameraFollow:new HorizontalCameraFollow(),cameraOrbitOffset:new V(.3,.1,-.4),hudReference:new V(),center:new V(.05,.85,.08),currentFrame:null,frameTransition:null,bounds:{min:{y:0},max:{y:1.7}},framingBottom:{hips:.85,chest:1.25},framing,frameHeight:1.7,scale:1,cameraZoom:1.3,cameraYaw:42,cameraPitch:-7,cameraSway:4,walkYawBias:0,walkMode:false,stageSettings:{follow:true},stageTarget:new V(),stageFollowPos:new V(),stageDesktopOffset:new V(),stageFrame:null,stageLayout:'initial',stageYaw:0,stagePitch:0,stageZoom:1,stageView:'free',stageViewport:null,stageKeys:new Set(),oldButtons:[],nativePad:null,stage:{configure(){},update(){}},stageBar:{show(on){c.stageShown=on;},view(){},position(){}},renderer:{domElement:{focus(){}}},stageShown:false,destination:{visible:false},touchPhysics:{cancel(){}},endWalk(){},idleReturnRevision:0,lastMask:0,innerWidth:3840,innerHeight:1080,desktopStage:true,anchorX:2900,anchorY:620,avatarHeight:680,projectionKey:'',time:0,frameFor,interpolateFrame,stageProjection,perspectiveLens,subjectDepthOffset,orbitPoint,orbitOffset,transferSwayOffset};
    runInNewContext(code+'\nfit();',c);return c;
}
for(const framing of ['full','upper','bust'])for(const activeHip of [false,true])test(`actual renderer: ${framing}, active VRMA=${activeHip}, no projection jump`,()=>{
    const c=context(framing,activeHip);
    // function declarations were already installed by the first evaluation;
    // invoke them without re-declaring the const radians binding.
    const call=s=>runInNewContext(s,c);
    const current=()=>call('horizontalAvatarPosition()');
    const relative=()=>[sub(c.camera.position,current()),sub(c.camera.look,current())];
    const before=relative();call('setWalkMode(true)');close(current(),v());
    relative().forEach((p,i)=>close(p,before[i]));assert.equal(c.cameraPitch,-7);assert.equal(c.cameraZoom,1.3);
    assert.equal(c.stageShown,true);assert.equal(c.cameraSway,0);assert.equal(c.walkYawBias,4);
    c.avatarRoot.position.x+=1.7;c.avatarRoot.position.z-=2;call('fit()');relative().forEach((p,i)=>close(p,before[i]));
    c.stageSettings.follow=false;const eye={...c.camera.position},look={...c.camera.look};
    c.avatarRoot.position.x+=.5;call('fit()');close(c.camera.position,eye);close(c.camera.look,look);
    // Change stage camera drastically: returning to desktop now preserves it.
    c.stageYaw=180;c.stagePitch=89.9;c.stageZoom=.6;call('fit()');
    const stageRelative=relative();call('setWalkMode(false)');relative().forEach((p,i)=>close(p,stageRelative[i]));assert.equal(c.stageShown,false);
    assert.equal(c.cameraPitch,89.9);assert.equal(c.cameraZoom,.6);
    c.stageSettings.follow=true; c.avatarRoot.position.x+=.1;c.avatarRoot.position.z+=.2;call('fit()');relative().forEach((p,i)=>close(p,stageRelative[i]));
    for(let i=0;i<20;i++){call('setWalkMode(true);setWalkMode(false)');relative().forEach((p,i)=>close(p,stageRelative[i]));}
});

test('both mode render paths use shared lighting update',()=>{
    const c=context(),calls=[],configs=[];
    c.stageSettings.lightMode='camera';c.stageSettings.lightElevation=60;
    c.stage.update=(position,camera)=>calls.push({position,camera});
    c.stage.configure=(options,on)=>configs.push({mode:options.lightMode,elevation:options.lightElevation,on});
    runInNewContext('fit();setWalkMode(true);fit();setWalkMode(false);fit()',c);
    assert.ok(calls.length>=4);assert.ok(calls.every(v=>v.camera===c.camera));
    assert.deepEqual(configs,[{mode:'camera',elevation:60,on:true},{mode:'camera',elevation:60,on:false}]);
    c.stageSettings.lightMode='fixed';
    runInNewContext('setWalkMode(true);setWalkMode(false)',c);
    assert.deepEqual(configs.slice(-2),[{mode:'fixed',elevation:60,on:true},{mode:'fixed',elevation:60,on:false}]);
});

test('actual renderer: framing and zoom preserve portrait orbit radius across modes',()=>{
    const c=context('full');c.cameraSway=0;c.cameraYaw=0;c.cameraPitch=0;
    const call=s=>runInNewContext(s,c);
    call('fit()');
    const distance=()=>{const d=sub(c.camera.position,c.camera.look);return Math.hypot(d.x,d.y,d.z);};
    const base=distance();assert.ok(base>5);
    for(const mode of ['full','upper','bust','face']){
        c.framing=mode;
        c.cameraZoom=.5;call('fit()');const wide=c.camera.fov;
        c.cameraZoom=2;call('fit()');assert.ok(c.camera.fov<wide);assert.ok(Math.abs(distance()-base)<1e-9);
        const fov=c.camera.fov;call('setWalkMode(true)');assert.ok(Math.abs(c.camera.fov-fov)<1e-9);assert.ok(Math.abs(distance()-base)<1e-9);
        call('setWalkMode(false)');assert.ok(Math.abs(c.camera.fov-fov)<1e-9);assert.ok(Math.abs(distance()-base)<1e-9);
    }
});
