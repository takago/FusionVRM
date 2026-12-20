import test from 'node:test';
import {StudioInputPolicy} from '../renderer/studio_input_policy.js';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {HorizontalCameraFollow,transferSwayOffset} from '../renderer/camera_follow.js';
import {orbitPoint,orbitOffset,zoomTarget} from '../renderer/camera_orbit.js';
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
const code=fn('function setWalkMode(','const facial=')+fn('function frameTarget(','function modelAspects()');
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
    const c={directorFade:{reset(){}},enginePose:false,strollVisible:()=>true,director:{mode:"free",first:false},cameraTransition:{clear(){},apply(){return false;},remember(){}},studioInput:new StudioInputPolicy(),clearCapturePose(){},strolling:false,cancelDrag(){},maskRows:null,interruptStroll(){},strollSchedule:{reset(){}},desktopPadDirty:false,desktopPadLastMove:0,performance:{now:()=>1},light:{position:new V(),target:{position:new V(),updateMatrixWorld(){}}},saveDesktopPadCamera(){},vrm:{humanoid:{getNormalizedBoneNode(){return hip;}}},avatarRoot:{position,localToWorld(p){return p.add(position);},updateMatrixWorld(){}},motionHipRest:activeHip?new V(0,.9,0):null,hip,camera,THREE:{Vector3:V,MathUtils:{degToRad:x=>x*Math.PI/180}},
        cameraFollow:new HorizontalCameraFollow(),cameraOrbitOffset:new V(.3,.1,-.4),hudReference:new V(),center:new V(.05,.85,.08),currentFrame:null,frameTransition:null,bounds:{min:{y:0},max:{y:1.7}},framingBottom:{hips:.85,chest:1.25},framing,frameHeight:1.7,scale:1,cameraZoom:1.3,cameraYaw:42,cameraPitch:-7,cameraSway:4,walkYawBias:0,walkMode:false,stageSettings:{follow:true},stageTarget:new V(),stageFollowPos:new V(),stageDesktopOffset:new V(),stageFrame:null,stageLayout:'initial',stageYaw:0,stagePitch:0,stageZoom:1,stageView:'free',stageViewport:null,stageKeys:new Set(),oldButtons:[],nativePad:null,stage:{configure(){},update(){}},stageBar:{show(on){c.stageShown=on;},view(){},position(){}},renderer:{domElement:{focus(){}}},stageShown:false,folderButton:{hidden:false},destination:{visible:false},touchPhysics:{cancel(){}},endWalk(){},idleReturnRevision:0,lastMask:0,innerWidth:3840,innerHeight:1080,desktopStage:true,anchorX:2900,anchorY:620,avatarHeight:680,projectionKey:'',time:0,frameFor,interpolateFrame,stageProjection,perspectiveLens,subjectDepthOffset,orbitPoint,orbitOffset,zoomTarget,transferSwayOffset};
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
    assert.equal(c.stageShown,true);assert.equal(c.folderButton.hidden,true);assert.equal(c.cameraSway,4);assert.equal(c.stageYaw,42);
    c.avatarRoot.position.x+=1.7;c.avatarRoot.position.z-=2;call('fit()');relative().forEach((p,i)=>close(p,before[i]));
    c.cameraSway=0;call('fit()');c.stageSettings.follow=false;const eye={...c.camera.position},look={...c.camera.look};
    c.avatarRoot.position.x+=.5;call('fit()');close(c.camera.position,eye);close(c.camera.look,look);
    // Change stage camera drastically: returning to desktop now preserves it.
    c.stageYaw=180;c.stagePitch=89.9;c.stageZoom=.6;call('fit()');
    const stageRelative=relative();call('setWalkMode(false)');relative().forEach((p,i)=>close(p,stageRelative[i]));assert.equal(c.stageShown,false);assert.equal(c.folderButton.hidden,false);
    assert.equal(c.cameraPitch,89.9);assert.equal(c.cameraZoom,.6);
    c.stageSettings.follow=true; c.avatarRoot.position.x+=.1;c.avatarRoot.position.z+=.2;call('fit()');relative().forEach((p,i)=>close(p,stageRelative[i]));
    for(let i=0;i<20;i++){call('setWalkMode(true);setWalkMode(false)');relative().forEach((p,i)=>close(p,stageRelative[i]));}
});

test('camera fitting does not update the stage; both render modes update it once',()=>{
    const c=context(),calls=[],configs=[];
    c.stageSettings.lightMode='camera';c.stageSettings.lightElevation=60;
    c.stage.update=(position,camera)=>calls.push({position,camera});
    c.stage.configure=(options,on)=>configs.push({mode:options.lightMode,elevation:options.lightElevation,on});
    c.stage.sampleTrail=()=>{};c.stage.showDirector={sample:()=>null};c.stage.themes={tick(){}};
    c.framePacer={delta:1/60};c.metrics={enabled:false};c.renderAvatar=()=>{};
    runInNewContext(fn('function renderStageFrame(){','function updateAvatarHUD(){'),c);
    runInNewContext('fit();fit();renderStageFrame();setWalkMode(true);fit();fit();renderStageFrame();setWalkMode(false);fit();renderStageFrame()',c);
    assert.equal(calls.length,3);assert.ok(calls.every(v=>v.camera===c.camera));
    assert.deepEqual(configs,[{mode:'camera',elevation:60,on:true},{mode:'camera',elevation:60,on:false}]);
    c.stageSettings.lightMode='fixed';
    runInNewContext('setWalkMode(true);setWalkMode(false)',c);
    assert.deepEqual(configs.slice(-2),[{mode:'fixed',elevation:60,on:true},{mode:'fixed',elevation:60,on:false}]);
    assert.equal(calls.length,3);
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

// A displaced character must stay at the same camera-space coordinates during
// a stage orbit, even with follow disabled or after camera pan. Check the eye
// as well as the look target (not just the angle variables).
function cameraCoordinates(point,origin,yaw,pitch){
    const a=yaw*Math.PI/180,b=pitch*Math.PI/180;
    const d=sub(point,origin),cy=Math.cos(a),sy=Math.sin(a),cp=Math.cos(b),sp=Math.sin(b);
    return v(d.x*cy-d.z*sy,-d.x*sy*sp+d.y*cp-d.z*cy*sp,d.x*sy*cp+d.y*sp+d.z*cy*cp);
}
for(const follow of [false,true])for(const activeHip of [false,true])test(`stage orbit: off-centre avatar, follow=${follow}, active VRMA=${activeHip}`,()=>{
    const c=context('full',activeHip),call=s=>runInNewContext(s,c);
    call('setWalkMode(true)');c.stageSettings.follow=follow;
    // Simulate a displaced avatar and independent camera pan.
    c.avatarRoot.position.x+=2;c.avatarRoot.position.z-=1.4;call('fit()');
    c.stageTarget.x-=.8;c.stageTarget.y+=.3;c.stageTarget.z+=.6;call('fit()');
    const pivot=()=>call('avatarPivot(frameTarget(currentFrame))');
    const coordinates=origin=>cameraCoordinates(pivot(),origin,c.stageYaw+c.cameraSway,c.stagePitch);
    const beforeEye=coordinates(c.camera.position),beforeLook=coordinates(c.camera.look);
    for(const [yaw,pitch] of [[90,0],[180,30],[270,-50],[360,89.9],[42,-7]]){
        call(`setStageOrbitAngles(${yaw},${pitch});fit()`);
        close(coordinates(c.camera.look),beforeLook);
        close(coordinates(c.camera.position),beforeEye);
    }
    const look={...c.camera.look};call('setStageOrbitAngles(stageYaw,stagePitch);fit()');close(c.camera.look,look);
});

test('stage orbit consumes pending follow movement exactly once',()=>{
    const a=context(),b=context();
    for(const c of [a,b]){runInNewContext('setWalkMode(true)',c);c.avatarRoot.position.x+=1.2;c.avatarRoot.position.z-=.6;}
    runInNewContext('fit();setStageOrbitAngles(123,25);fit()',a);
    runInNewContext('setStageOrbitAngles(123,25);fit()',b);
    close(a.camera.look,b.camera.look);close(a.camera.position,b.camera.position);
});

test('stage mouse and common view-angle paths both use avatar orbit',()=>{
    assert.match(src,/function setViewAngles\(yaw,pitch,zoom\)\{if\(walkMode\)\{setStageOrbitAngles\(yaw,pitch\)/);
    assert.match(src,/else if\(walkMode\)\{cameraMove=null;middleTravel\+=.*?setStageOrbitAngles\(stageYaw-/);
    const c=context();runInNewContext('setWalkMode(true)',c);
    runInNewContext(fn('function setViewAngles(','function stagePreset(')+'\nsetViewAngles(90,30,1.5);fit()',c);
    assert.equal(c.stageYaw,90);assert.equal(c.stagePitch,30);assert.equal(c.stageZoom,1.5);
});

// Project the actual framing pivot in the camera's image plane; the off-axis
// viewport adds a constant independent of the focal length.
function projectedPivot(c){
    const p=runInNewContext('avatarPivot(frameTarget(currentFrame))',c);
    const yaw=(c.stageYaw+c.cameraSway)*Math.PI/180,pitch=c.stagePitch*Math.PI/180;
    const d=sub(p,c.camera.position),cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
    const z=-(d.x*sy*cp+d.y*sp+d.z*cy*cp),f=1/Math.tan(c.camera.fov*Math.PI/360);
    return v(f*(d.x*cy-d.z*sy)/z,f*(-d.x*sy*sp+d.y*cp-d.z*cy*sp)/z,z);
}
for(const follow of [true,false])for(const activeHip of [false,true])test(`stage zoom anchors the avatar (follow=${follow}, VRMA=${activeHip})`,()=>{
    const c=context('upper',activeHip),call=s=>runInNewContext(s,c);
    call('setWalkMode(true)');c.stageSettings.follow=follow;
    c.avatarRoot.position.x+=1.2;c.avatarRoot.position.z-=.6;
    call('fit();setStageOrbitAngles(110,35);fit()');
    // Also exercise a panned view rather than only a centered subject.
    c.stageTarget.x+=.4;c.stageTarget.y-=.3;call('fit()');
    const before=projectedPivot(c),original={...c.stageTarget},oldFov=c.camera.fov,oldZoom=c.stageZoom;
    call('setStageZoom(2);fit()');close(projectedPivot(c),before);assert.ok(c.camera.fov<oldFov);
    call('setStageZoom(.5);fit()');close(projectedPivot(c),before);assert.ok(c.camera.fov>oldFov);
    c.oldZoom=oldZoom;call('setStageZoom(oldZoom);fit()');close(projectedPivot(c),before);close(c.stageTarget,original);
});

test('stage toggles never bake a visual yaw into the manual orbit',()=>{
    const c=context();
    for(let i=0;i<20;i++){
        c.cameraSway=5*Math.sin(i);
        runInNewContext('setWalkMode(true)',c);
        assert.equal(c.stageYaw,42);
        c.cameraSway=4*Math.cos(i);
        runInNewContext('setWalkMode(false)',c);
        assert.equal(c.cameraYaw,42);
    }
});

test('Director camera adjustment cannot duplicate stage updates',()=>{
    const c=context(),events=[];c.stage.sampleTrail=()=>events.push('trail');
    c.stage.showDirector={sample:()=>({camera:{enabled:true,yaw:30,pitch:12,zoom:1}})};
    c.stage.themes={tick(){assert.fail('built-in theme must not tick with Director active');}};
    c.stage.update=()=>events.push('stage');c.framePacer={delta:1/60};c.metrics={enabled:false};c.renderAvatar=()=>events.push('render');
    c.director={mode:'free'};c.studioInput.newScene();
    runInNewContext(fn('function renderStageFrame(){','function updateAvatarHUD(){'),c);
    runInNewContext('setWalkMode(true);fit();fit();renderStageFrame()',c);
    assert.deepEqual(events,['trail','stage','render']);
});


test('desktop Engine root travel is visible inside bounds and follows at the edge',()=>{
    const c=context();c.enginePose=true;c.strollVisible=()=>true;
    const original=c.cameraOrbitOffset.clone();c.avatarRoot.position.x+=.2;
    runInNewContext('syncCameraFollow()',c);close(c.cameraOrbitOffset,original);
    c.strollVisible=()=>false;c.avatarRoot.position.x+=.1;
    runInNewContext('syncCameraFollow()',c);close(c.cameraOrbitOffset,plus(original,v(.1,0,0)));
});
