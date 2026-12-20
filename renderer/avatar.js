import {DrawScheduler,drawMode} from './draw_scheduler.js';
import {SimulationClock} from './simulation_clock.js';
import {DirectorFade} from './director_fade.js';
import {FacialAnimation} from './facial_animation.js';
import {StudioInputPolicy} from './studio_input_policy.js';
import {samplePose} from './pose_wire.js';
import {PoseDiagnostics} from './pose_diagnostics.js';
import {FootPrompt} from './foot_prompt.js';
import {CameraDirector,automaticMode} from './camera_modes.js';
import {CameraTransition} from './camera_transition.js';
import {FrontFollow,chestHeading} from './front_follow.js';
import {snapshotPose} from './pose_snapshot.js';
import {MotionBuffer} from './motion_stream.js';
import {createStage,createStageBar,stageOptions} from './stage.js';
import {StrollSchedule,strollRemark} from './stroll.js';
import {readStageInput,selectStagePad,padDiagnostic,CAMERA_VIEWS,FRAMINGS,cycleChoice,shortestAngle,presetAngles,createButtonEdges,createModeSwitchLatch} from './stage_input.js';
import {FramePacer,FloorMaskCache,maskRuns,Metrics,containsMaskPoint} from './performance.js';
import {InputMaskRender} from './input_mask_render.js';
import {TouchPhysics} from './touch-physics.js';
import {TouchDwell,contactCursor} from './touch.js';
import {bodyRegion} from './touch-bones.js';
import {createWalker} from './locomotion.js';
import {GRID_SIZE,inFloor} from './walk-state.js';
import {buttonMaskRect,controlStates} from './receive_controls.js';
import {createRealtimeStatus} from './realtime_status.js';
import {frameFor,frameAspect,interpolateFrame} from './framing.js';
import {stageProjection} from './desktop_stage.js';
import {perspectiveLens,framingDistance,subjectDepthOffset} from './camera_lens.js';
import {advanceSway,swayAllowed,SWAY_DEFAULTS} from './camera_sway.js';
import {orbitPoint,orbitOffset,zoomTarget} from './camera_orbit.js';
import {HorizontalCameraFollow} from './camera_follow.js';
import {idlePose} from './idle.js';
import {capturePose,restorePose,blendPose} from './pose_transition.js';
import {CaptureInterpolation} from './capture_interpolation.js';
import {captureRootBasis,applyCaptureRoot} from './capture_root_motion.js';
import {fromNormalizedPose,classifyStanding} from './pose_constraints.js';
const drawingMode=drawMode(new URLSearchParams(location.search).get("draw_mode"));
let idleReturnRevision=0, controlRevision=null;
let modelLoading=false;
let lastMotionStart=null;
const motionTerminals=[];
const motionLoads=new Map();
const motionBoundary=()=>({pose_seq:poseWireSeq,pose_time:performance.now()/1000});
let poseWireFPS=0,poseWireAt=-Infinity,poseWireSeq=0,poseDiag=null;
import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {VRMLoaderPlugin,VRMUtils} from '@pixiv/three-vrm';
import {VRMAnimationLoaderPlugin,createVRMAnimationClip,VRMLookAtQuaternionProxy} from '@pixiv/three-vrm-animation';
const scene=new THREE.Scene(), camera=new THREE.PerspectiveCamera(20,1,.01,100), renderer=new THREE.WebGLRenderer({alpha:true,antialias:true});
const basePixelRatio=Math.min(devicePixelRatio,2);let renderScale=1;
renderer.setPixelRatio(basePixelRatio);renderer.setClearColor(0,0);document.body.appendChild(renderer.domElement);
const avatarRoot=new THREE.Group();scene.add(avatarRoot);
const ambientLight=new THREE.HemisphereLight(0xffffff,0x777788,2);scene.add(ambientLight);const light=new THREE.DirectionalLight(0xffffff,2);light.position.set(2,4,3);scene.add(light);
let streamBuffer=null;
const loadingUserMotions=new Set();
let vrm,mixer,action,bridge,modelGeneration=0,motionGeneration=0,scale=1,frameHeight=1.7,center=new THREE.Vector3(0,.85,0),gaze=[0,0],auto=true;
let captureRest=null,captureToken=null,captureBasis=null;
const captureInterpolation=new CaptureInterpolation();
function clearCapturePose(){captureRest=null;captureToken=null;captureBasis=null;captureInterpolation.reset();}
function applyLiveCapture(now){
    const pose=captureInterpolation.apply(now);
    if(pose)applyCaptureRoot(avatarRoot,captureBasis,captureInterpolation.horizontal.output);
    return pose;
}
const studioInput=new StudioInputPolicy();
let lastMotionDone=null;
let walkMode=false, walker=null, motionHipRest=null, motionNotify=true, heldPose=null, motionId=null, sampledPose=null;
const floor=new THREE.Mesh(new THREE.PlaneGeometry(1000,1000),new THREE.MeshBasicMaterial({visible:false,side:THREE.DoubleSide}));
floor.rotation.x=-Math.PI/2;scene.add(floor);floor.updateMatrixWorld(true);
const stage=createStage(scene,renderer,light,ambientLight);
let stageSettings=stageOptions(),stageYaw=0,stagePitch=12,stageZoom=1,stageViewport=null,stageView='free',stageLayout='initial',stageFrame=null;
const fadeOverlay=document.createElement('div');
Object.assign(fadeOverlay.style,{position:'absolute',zIndex:'9',pointerEvents:'none',background:'#000',opacity:'0',transition:'opacity .5s ease-in-out'});
fadeOverlay.setAttribute('aria-hidden','true');document.body.appendChild(fadeOverlay);
function layoutDirectorFade(){
    const v=stageViewport??{x:0,y:0,width:innerWidth,height:innerHeight};
    Object.assign(fadeOverlay.style,{left:v.x+'px',top:v.y+'px',width:v.width+'px',height:v.height+'px'});
}
function applyDirectorScene(scene){studioInput.newScene();stage.showDirector.configure(scene||null);stage.showDirector.setEnabled(walkMode);stage.configure(stageSettings,walkMode,vrm);if(scene?.base?.camera?.enabled&&studioInput.directorCamera)switchCamera('free');lastMask=-100;framePacer.invalidate();}
const directorFade=new DirectorFade({opacity:(value,instant=false)=>{
    layoutDirectorFade();
    if(instant){fadeOverlay.style.transition='none';fadeOverlay.style.opacity=String(value);void fadeOverlay.offsetWidth;fadeOverlay.style.transition='opacity .5s ease-in-out';}
    else fadeOverlay.style.opacity=String(value);
},apply:applyDirectorScene,clock:c=>stage.showDirector.clock(c.seconds,c.rms,c.spectrum)});

const stageTarget=new THREE.Vector3(),stageFollowPos=new THREE.Vector3(),stageDesktopOffset=new THREE.Vector3();let nativePad=null,nativePadAt=0,nativePadStatus='',nativePadPaused=false,manualWalking=false,lastManualNotice=0,manualError='',manualErrorAt=0;
let desktopPadEnabled=true,desktopPadDirty=false,desktopPadLastSave=0,desktopPadLastMove=-Infinity;
const modeSwitch=createModeSwitchLatch(),buttonEdges=createButtonEdges();
let cameraPresetIndex='front',cameraMove=null;
const strollSchedule=new StrollSchedule();let lastRemark='';let strolling=false,strollBlocked=true,strollDeadline=0;
const director = new CameraDirector();
const cameraTransition = new CameraTransition();
function switchCamera(mode, notify=false) {
    if (mode === 'fps' && !walkMode) mode = 'free';
    if (director.mode === mode) return;
    if(vrm)cameraTransition.start(time);
    cameraMove = null;
    projectionKey = null;
    frontFollow.reset();
    try {
        director.select(mode,camera);
    } catch (err) {
        console.warn('first person camera:',err);
        director.select('free',camera);
        mode = 'free'; notify = true;
        statusHUD.message('一人称カメラを使用できません',3,'error');
    }
    stageView = mode;
    stageBar.view(mode);
    if (notify) bridge?.stageAction('camera_mode',mode);
    lastMask = -100;
    if (vrm) fit();
    framePacer.invalidate();
}
const stageKeys=new Set();const stageBar=createStageBar(stageAction);stageBar.sync(stageSettings);
function stageRecenter(user=false){if(!vrm)return;if(user&&walkMode){if(!studioInput.allows('pan')||!studioInput.allows('rotate'))return;studioInput.manualCamera();}bridge?.stageAction('reset_projection','');interruptStroll();strollSchedule.origin=null;cameraMove=null;const pos=horizontalAvatarPosition();stageFollowPos.copy(pos);cameraFollow.reset(pos);const frame=desiredFrame();if(walkMode){stageLayout='centered';stageFrame=frame;currentFrame=frame;stageTarget.set(pos.x+center.x,frame.y,pos.z+center.z);}else{cameraOrbitOffset.set(pos.x,0,pos.z);}fit();}
function viewAngles(){return walkMode?{yaw:stageYaw,pitch:stagePitch,zoom:stageZoom}:{yaw:cameraYaw,pitch:cameraPitch,zoom:cameraZoom};}
function setViewAngles(yaw,pitch,zoom){if(walkMode){setStageOrbitAngles(yaw,pitch);setStageZoom(zoom);desktopPadDirty=true;desktopPadLastMove=performance.now();}else{setOrbitAngles(yaw,pitch);cameraZoom=zoom;desktopPadDirty=true;desktopPadLastMove=performance.now();}}
function stagePreset(mode){
    if(walkMode&&!studioInput.allows('rotate'))return;
    if(walkMode)studioInput.manualCamera();
    if (automaticMode(mode)) { switchCamera(mode,true); return; }
    switchCamera('free',true);
    if(!vrm)return;interruptStroll();stageView=mode;stageBar.view(mode);
    if(mode==='free'){cameraMove=null;return;}
    cameraPresetIndex=mode;
    const forward=new THREE.Vector3(0,0,1).applyQuaternion(avatarRoot.quaternion);
    const front=THREE.MathUtils.radToDeg(Math.atan2(forward.x,forward.z));
    const from=viewAngles(),goal=presetAngles(mode,front);
    cameraMove={from,to:{yaw:from.yaw+shortestAngle(from.yaw,goal.yaw),pitch:goal.pitch,zoom:from.zoom},start:time};
    statusHUD.message(({front:'正面',back:'背面',right:'右側面',left:'左側面',top:'真上',bottom:'真下',high:'斜め上'})[mode]??mode,1.5,'normal');
}
function updateCameraMove(){if(!cameraMove)return;const m=cameraMove,t=Math.min(1,(time-m.start)/.5),v=t*t*(3-2*t);setViewAngles(m.from.yaw+(m.to.yaw-m.from.yaw)*v,m.from.pitch+(m.to.pitch-m.from.pitch)*v,m.from.zoom);if(t>=1)cameraMove=null;fit();framePacer.invalidate();}
function cycleFraming(){if(walkMode&&!studioInput.allows('zoom'))return;if(walkMode)studioInput.manualCamera();interruptStroll();const next=cycleChoice(FRAMINGS,framing);if(currentFrame)frameTransition={from:{...currentFrame},start:time};framing=next;stageFrame=null;desktopPadDirty=true;desktopPadLastMove=performance.now();statusHUD.message(({full:'全身',upper:'上半身',bust:'胸上',face:'顔アップ'})[next],1.5,'normal');saveDesktopPadCamera(true);}
function panView(x,y,dt){const d=framingDistance((currentFrame??desiredFrame()).height,scale,viewAngles().zoom);const speed=Math.max(.02,d*.45)*dt;const right=new THREE.Vector3(1,0,0).applyQuaternion(camera.quaternion),up=new THREE.Vector3(0,1,0).applyQuaternion(camera.quaternion);const target=walkMode?stageTarget:cameraOrbitOffset;target.addScaledVector(right,x*speed).addScaledVector(up,y*speed);desktopPadLastMove=performance.now();}
function stageChange(input,save=false){
    const previous=stageSettings;stageSettings=stageOptions(input);
    if(previous.stroll!==stageSettings.stroll||previous.strollSpeed!==stageSettings.strollSpeed||previous.strollRadius!==stageSettings.strollRadius){interruptStroll();strollSchedule.reset();}stage.configure(stageSettings,walkMode,vrm);stageBar.sync(stageSettings);
    if(stageSettings.follow!==previous.follow){const pos=horizontalAvatarPosition();stageFollowPos.copy(pos);cameraFollow.reset(pos);}
    if(save)bridge?.stageAction('options',JSON.stringify(stageSettings));lastMask=-100;framePacer.invalidate();
}
function stageCapture(){
    if(!vrm)return;
    let bg=scene.background;const marker=destination.visible;
    const capture=(opaque=false)=>{renderAvatar();const source=renderer.domElement;const v=desktopStage?stageViewport:null;if(!v)return source.toDataURL('image/png');const rx=source.width/innerWidth,ry=source.height/innerHeight;const out=document.createElement('canvas');out.width=Math.max(1,Math.round(v.width*rx));out.height=Math.max(1,Math.round(v.height*ry));const ctx=out.getContext('2d');ctx.drawImage(source,Math.round(v.x*rx),Math.round(v.y*ry),out.width,out.height,0,0,out.width,out.height);if(opaque){ctx.globalCompositeOperation='destination-over';ctx.fillStyle=stageSettings.backgroundColor;ctx.fillRect(0,0,out.width,out.height);}return out.toDataURL('image/png');};
    try{
        // Refresh once before either capture; never update inside maskRender.
        stage.update(horizontalAvatarPosition(),camera,studioInput.options.effects_follow);bg=scene.background;
        destination.visible=false;scene.background=bg??stage.photoBackground();const background=capture(true);const transparent=stage.maskRender(()=>capture(false));bridge?.stageAction('capture',JSON.stringify({background,transparent}));}catch(e){statusHUD.message('撮影エラー',3,'error');console.warn(e);}finally{scene.background=bg;destination.visible=marker;framePacer.invalidate();}
}
function stageAction(op,value){
    switch(op){case 'mask':lastMask=-100;break;case 'options':stageChange(value,true);break;
    case 'clear_trail':stage.clearTrail();framePacer.invalidate();break;
    case 'home':stageRecenter(true);break;case 'camera':stagePreset(value);break;case 'capture':interruptStroll();stageCapture();break;
    case 'studio_owner':bridge?.stageAction(op,value);break;case 'studio_motion':case 'studio_stop':case 'board':case 'chat':interruptStroll();bridge?.stageAction(op,'');break;
    case 'exit':stageKeys.clear();bridge?.stageAction('exit','');break;case 'settings':case 'image':interruptStroll();bridge?.stageAction(op,'');break;}
}
function manualStop(immediate=true){if(manualWalking){if(immediate)endWalk();else walker?.brake();}}
function reportManualError(error){
    manualError=String(error?.message??error);manualErrorAt=performance.now();console.warn('stage locomotion:',error);statusHUD.message('歩行エラー: '+manualError,3,'normal');
}
function manualDrive(turn,forward,run,dt,stick=null){
    if(!vrm||performance.now()-manualErrorAt<1000&&manualError)return;
    interruptStroll();strollSchedule.origin=null;
    if(!manualWalking){clearCapturePose();++idleReturnRevision;++motionGeneration;touchPhysics.cancel();
        if(action||poseTransition){commitMotionPosition();const from=capturePose(vrm.humanoid);releaseAction(action);action=null;poseTransition=null;motionExpressions.clear();holdBodyPose(from);finishMotion('manual');}
        endWalk();const before=capturePose(vrm.humanoid);idleAction?.stop();try{resetBodyPose();walker=createWalker(vrm,avatarRoot,scene,floor);heldPose=null;manualWalking=true;destination.visible=false;}catch(e){holdBodyPose(before);reportManualError(e);return;}
    }
    if(performance.now()-lastManualNotice>700){lastManualNotice=performance.now();bridge?.stageAction('manual','');}
    try{if(stick)walker.driveStick(stick,run);else walker.drive(turn,forward,run,dt);manualError='';}catch(e){reportManualError(e);endWalk();}
}
function saveDesktopPadCamera(force=false){
    const now=performance.now();if(!desktopPadDirty||!bridge||(!force&&now-desktopPadLastSave<250))return;
    bridge.stageAction('desktop_camera',JSON.stringify({...viewAngles(),framing}));
    desktopPadDirty=false;desktopPadLastSave=now;
}
function updateStageInput(dt){
    if(document.hidden||(!walkMode&&!desktopPadEnabled)){saveDesktopPadCamera(true);manualStop();buttonEdges(null);modeSwitch(null);return;}
    const focused=document.hasFocus(),age=performance.now()-nativePadAt,paused=age<750&&nativePadPaused;
    let browser=null;try{browser=Array.from(navigator.getGamepads?.()??[]).find(p=>p?.connected&&p.mapping==='standard');}catch(e){}
    const pad=selectStagePad(nativePad,browser,focused,age,paused);
    if(modeSwitch(pad,!!vrm&&!!bridge&&desktopStage&&!paused)){
        saveDesktopPadCamera(true);manualStop();stageKeys.clear();buttonEdges(readStageInput(new Set(),pad,stageSettings.deadzone).buttons);
        bridge.stageAction('mode',walkMode?'desktop':'stage');return;
    }
    stageBar.pad((paused?'ジョイパッド一時停止':pad?(pad===nativePad?nativePadStatus:'Web Gamepad: '+browser.id):(age<750&&nativePadStatus?nativePadStatus:'ジョイパッド未接続'))+padDiagnostic(pad??nativePad)+(manualError?' | 歩行エラー: '+manualError:''));
    if(!vrm||paused||(!pad&&(!walkMode||!focused))){manualStop();buttonEdges(null);saveDesktopPadCamera(true);return;}
    const input=studioInput.filter(readStageInput(walkMode&&focused?stageKeys:new Set(),pad,stageSettings.deadzone),walkMode),edge=buttonEdges(pad?input.buttons:null);
    if(input.stick||input.turn||input.forward||input.yaw||input.pitch||input.zoom||input.panX||input.panY||input.buttons.some(Boolean))interruptStroll();
    // The walker selects a character-relative virtual destination.
    if(input.stick)manualDrive(0,0,input.run,dt,input.stick);
    else if(input.turn||input.forward)manualDrive(input.turn,input.forward,input.run,dt);else manualStop(false);
    if(walkMode&&(input.yaw||input.pitch||input.zoom||input.panX||input.panY))studioInput.manualCamera();
    if(director.first) director.look(-input.yaw*100*dt,-input.pitch*80*dt,input.zoom*35*dt);
    else if(input.yaw||input.pitch||input.zoom){if(input.yaw||input.pitch)switchCamera('free',true);cameraMove=null;const v=viewAngles();setViewAngles(v.yaw-input.yaw*105*dt,THREE.MathUtils.clamp(v.pitch-input.pitch*85*dt,-89.9,89.9),THREE.MathUtils.clamp(v.zoom*Math.exp(input.zoom*dt),.5,2));stageView=director.mode??'free';stageBar.view(stageView);fit();}
    if(!director.first && (input.panX||input.panY)){panView(input.panX,input.panY,dt);fit();}
    if(edge(0)&&!earButton.disabled){const wasOn=earButton.getAttribute('aria-pressed')==='true';bridge?.toggleMic();statusHUD.message(wasOn?'マイク OFF':'マイク ON／接続中',1.5,'normal');}
    if(edge(2)&&studioInput.allows('rotate',walkMode)&&studioInput.allows('zoom',walkMode)&&studioInput.allows('pan',walkMode)){if(walkMode)studioInput.manualCamera();switchCamera('free',true);cameraMove=null;setViewAngles(0,0,1);stageRecenter();cameraPresetIndex='front';}
    if(edge(3))stageCapture();
    if(edge(4))stagePreset(cycleChoice(CAMERA_VIEWS,cameraPresetIndex,-1));
    if(edge(5))stagePreset(cycleChoice(CAMERA_VIEWS,cameraPresetIndex,1));
    if(edge(10))cycleFraming();
    if(edge(11)){stageChange({...stageSettings,follow:!stageSettings.follow},true);statusHUD.message('追従 '+(stageSettings.follow?'ON':'OFF'),1.5,'normal');}
    saveDesktopPadCamera();
}

const destination=new THREE.Mesh(new THREE.RingGeometry(.12,.17,40),new THREE.MeshBasicMaterial({color:0x66e4a2,side:THREE.DoubleSide,transparent:true,opacity:.9,depthWrite:false}));destination.rotation.x=-Math.PI/2;destination.position.y=.009;destination.visible=false;scene.add(destination);
const floorRay=new THREE.Raycaster(),floorNdc=new THREE.Vector2(),floorPlane=new THREE.Plane(new THREE.Vector3(0,1,0),0),floorPoint=new THREE.Vector3();
function floorHit(x,y){floorNdc.set(x/innerWidth*2-1,1-y/innerHeight*2);floorRay.setFromCamera(floorNdc,camera);const p=floorRay.ray.intersectPlane(floorPlane,floorPoint);return p&&(walkMode?inFloor(p.x,p.z,1000)&&camera.position.distanceTo(p)<camera.far:inFloor(p.x,p.z))?p:null;}
function endWalk(arrived=false){manualWalking=false;if(!walker)return;const wasStrolling=strolling,finalPose=capturePose(vrm.humanoid);walker.dispose();walker=null;holdBodyPose(finalPose);destination.visible=false;
    if(wasStrolling){strolling=false;cameraFollow.reset(horizontalAvatarPosition());strollSchedule.finish(time,stageSettings);fit();
        if(arrived && stageSettings.strollRemarks && !strollBlocked){
            const text=strollRemark(lastRemark);
            if(text && statusHUD.showRemark(text))lastRemark=text;
        }
    }
}
function interruptStroll(){if(strolling)endWalk();strollSchedule.defer(time,3);}
// In desktop mode do not let the automatic walk drag the camera with it.
// Test several points in the candidate framing volume against the active
// monitor, including intermediate points along the proposed walk.
function strollVisible(point){
    if(walkMode)return inFloor(point.x,point.z,980);
    const v=stageViewport??{x:0,y:0,width:innerWidth,height:innerHeight};
    const frame=currentFrame??desiredFrame(),padding=18;
    const halfWidth=Math.max((bounds.max.x-bounds.min.x)/2,frameHeight*.22),halfDepth=Math.max((bounds.max.z-bounds.min.z)/2,frameHeight*.16);
    for(const x of [-halfWidth,halfWidth])for(const z of [-halfDepth,halfDepth])for(const y of [frame.y-frame.height/2,frame.y+frame.height/2]){
        const p=new THREE.Vector3(point.x+center.x+x,y,point.z+center.z+z).project(camera);
        const sx=(p.x+1)*innerWidth/2,sy=(1-p.y)*innerHeight/2;
        if(!Number.isFinite(sx+sy+p.z)||p.z< -1||p.z>1||sx<v.x+padding||sx>v.x+v.width-padding||sy<v.y+padding||sy>v.y+v.height-padding)return false;
    }return true;
}
function updateStroll(){
    if(!stageSettings.stroll||!vrm||!desktopStage||document.hidden||strollBlocked||action||poseTransition||cameraMove||frameTransition||dragPointer!==null||touchPhysics.active||modelLoading||loadingUserMotions.size||captureToken!==null){interruptStroll();stageBar.stroll(stageSettings.stroll?'一時停止中':'OFF');return;}
    if(strolling){const pos=horizontalAvatarPosition(),origin=strollSchedule.origin;if(time>strollDeadline||!strollVisible(pos)||(origin&&Math.hypot(pos.x-origin.x,pos.z-origin.z)>stageSettings.strollRadius+.25))interruptStroll();stageBar.stroll(strolling?'散歩中':'休憩中');return;}
    if(walker){strollSchedule.defer(time,3);stageBar.stroll('他の移動を優先');return;}
    // Never replace a fallen/sitting pose with walking; pose recovery wins.
    if(heldPose&&time>=(strollSchedule.due??0)){try{if(!currentBodyPose(true).posture?.standing){strollSchedule.defer(time,2);return;}}catch(e){strollSchedule.defer(time,2);return;}}
    const pos=horizontalAvatarPosition(),target=strollSchedule.next(time,pos,stageSettings,strollVisible);
    stageBar.stroll(target?'散歩中':'休憩中／移動範囲を確認中');
    if(!target)return;
    if(startWalk(new THREE.Vector3(target.x,0,target.z),true)){
        strollDeadline=time+Math.hypot(target.x-pos.x,target.z-pos.z)/stageSettings.strollSpeed*3+8;
    }else strollSchedule.finish(time,stageSettings);
}

function startWalk(point,autostroll=false){
    if(!autostroll){interruptStroll();strollSchedule.origin=null;}
    ++idleReturnRevision;
    if(!vrm)return false;
    if(walkMode&&!autostroll){clearCapturePose();manualStop();++motionGeneration;bridge?.stageAction('manual','');if(action||poseTransition){commitMotionPosition();const from=capturePose(vrm.humanoid);releaseAction(action);action=null;poseTransition=null;motionExpressions.clear();holdBodyPose(from);finishMotion('manual');}}
    else if(action||poseTransition)return false;
    touchPhysics.cancel();
    if(Math.hypot(point.x-avatarRoot.position.x,point.z-avatarRoot.position.z)<0.025){endWalk();return false;}
    try{
        if(!walker){const before=capturePose(vrm.humanoid);idleAction?.stop();try{resetBodyPose();walker=createWalker(vrm,avatarRoot,scene,floor,autostroll?{walkSpeed:stageSettings.strollSpeed}:{});heldPose=null;}catch(e){holdBodyPose(before);throw e;}}
        walker.moveTo(point.clone());strolling=autostroll;destination.position.set(point.x,.009,point.z);destination.visible=walkMode&&!autostroll;return true;
    }catch(e){endWalk();console.warn('locomotion:',e);statusHUD.message('歩行処理エラー',3,'normal');return false;}
}
// Manual reset: cancel locomotion and VRMA so neither can overwrite the reset.
// Keep the current root orientation and desktop anchor unchanged.
function resetWorldPosition(resetPose=false){
    if(!vrm)return false;
    enginePose=false;
    clearCapturePose();
    interruptStroll();strollSchedule.reset();
    touchPhysics.reset();
    ++motionGeneration;
    const notify=motionNotify&&(!!action||!!poseTransition?.notify);
    commitMotionPosition();
    const finalPose=capturePose(vrm.humanoid);
    endWalk();
    releaseAction(action);action=null;poseTransition=null;motionExpressions.clear();
    idleAction?.stop();motionHipRest=null;
    if(!resetPose){stage.clearTrail();avatarRoot.position.set(0,0,0);cameraOrbitOffset.set(0,0,0);cameraFollow.reset();fit();}destination.visible=false;
    if(resetPose){gazeHeld=false;gaze=[0,0];gazeCurrent=[0,0];resetBodyPose();holdBodyPose();}else holdBodyPose(finalPose);vrm.update(0);avatarRoot.updateMatrixWorld(true);lastMask=-100;
    if(notify)finishMotion('reset');
    sampledPose=null;
    return true;
}
function commitMotionPosition(){
    const hip=vrm?.humanoid.getNormalizedBoneNode('hips');
    if(!hip||!motionHipRest)return;
    // Transfer the horizontal normalized hips translation to the scene root,
    // so resetting the skeleton no longer teleports the character.
    const delta=hip.position.clone().sub(motionHipRest);delta.y=0;
    if(hip.parent){hip.parent.updateWorldMatrix(true,false);const a=new THREE.Vector3().applyMatrix4(hip.parent.matrixWorld);delta.applyMatrix4(hip.parent.matrixWorld).sub(a);delta.y=0;}
    avatarRoot.position.add(delta);hip.position.x=motionHipRest.x;hip.position.z=motionHipRest.z;motionHipRest=null;
}
function finishMotion(reason='finished'){
    streamBuffer=null;
    if(motionNotify&&motionId){lastMotionDone={motion_id:motionId,reason,...motionBoundary()};motionTerminals.push(lastMotionDone);if(motionTerminals.length>16)motionTerminals.shift();report({event:'motion_done',...lastMotionDone});}
    motionNotify=false;motionId=null;sampledPose=null;
}
function setWalkMode(on){
    if(walkMode===on)return;
    cameraTransition.clear();
    clearCapturePose();
    cancelDrag();
    maskRows=null;
    interruptStroll();strollSchedule.reset();saveDesktopPadCamera(true);
    ++idleReturnRevision;endWalk();destination.visible=false;
    if(on){
        if(vrm){
            const position=horizontalAvatarPosition();cameraFollow.update(position,cameraOrbitOffset,stageSettings.follow);
            touchPhysics.cancel();cameraFollow.rebase(avatarRoot.position,position,cameraOrbitOffset);avatarRoot.updateMatrixWorld(true);
            stageDesktopOffset.copy(cameraOrbitOffset);
            const frame=currentFrame??desiredFrame(),target=frameTarget(frame),offset=cameraOrbitOffset;
            stageTarget.set(target.x+offset.x,target.y+offset.y,target.z+offset.z);
            stageFollowPos.copy(horizontalAvatarPosition());stageFrame={...frame};
        }else{stageDesktopOffset.copy(cameraOrbitOffset);stageFrame=null;}
        // Preserve the current on-screen framing until a camera preset or F is used.
        stageLayout='initial';stageYaw=cameraYaw;stagePitch=cameraPitch;stageZoom=cameraZoom;stageView='free';stageBar.view('free');
    }else{
        if(vrm){const pos=horizontalAvatarPosition();cameraOrbitOffset.copy(stageTarget).sub(frameTarget(currentFrame??desiredFrame()));cameraFollow.reset(pos);}
        cameraYaw=stageYaw;cameraPitch=stagePitch;cameraZoom=stageZoom;desktopPadDirty=true;desktopPadLastMove=performance.now();
    }
    walkMode=on;if(!on)directorFade.reset();folderButton.hidden=on;stageKeys.clear();stageBar.show(on);stage.configure(stageSettings,on,vrm);lastMask=-100;
    if(on)renderer.domElement.focus();fit();if(!on)saveDesktopPadCamera(true);
}
const facial=new FacialAnimation();
let gazeHeld=false, gazeCurrent=[0,0];
let motionExpressions=new Set(), poseTransition=null, enginePose=false;
// Release generated clips after playback/fade; the mixer otherwise retains each unique clip.
function releaseAction(a){if(a){a.stop();mixer.uncacheAction(a.getClip());mixer.uncacheClip(a.getClip());}}
function beginPoseTransition(pose,duration,notify=false){
    poseTransition=duration>0?{pose,start:time,duration,notify}:null;
    if(!poseTransition&&notify)finishMotion();
}
function resetBodyPose(){enginePose=false;vrm.humanoid.resetNormalizedPose();bone('leftUpperArm',0,0,armRestZ('left'));bone('rightUpperArm',0,0,armRestZ('right'));}
function holdBodyPose(pose=capturePose(vrm.humanoid)){heldPose=pose;restorePose(heldPose);idleBlend=0;}
function animatedExpression(n){return Boolean(action?.isRunning()&&motionExpressions.has(n));}
let framing="full", cameraZoom=1, cameraYaw=0, cameraPitch=0, maskEnabled=true, idleMode="natural", idleStrength=1, idleBlend=0, idlePhase=Math.random()*6.28, idleURL=null, idleAction=null, idleGeneration=0, bounds=null, framingBottom={}, lastMask=0;
const frontFollow = new FrontFollow();
let frontEnabled = false, autoOrbit = false;
function followFront(dt, quietMs) {
    if (!frontEnabled || director.mode !== 'track') return false;
    const view = viewAngles();
    if (dragPointer !== null || cameraMove || frameTransition || quietMs < 3000 ||
        Math.abs(view.pitch) > 75 || document.hidden) {
        frontFollow.reset();
        return false;
    }
    const delta = frontFollow.step(view.yaw, chestHeading(vrm.humanoid), dt);
    if (!delta) return false;
    const yaw = ((view.yaw + delta) % 360 + 360) % 360;
    if (walkMode) setStageOrbitAngles(yaw, view.pitch);
    else setOrbitAngles(yaw, view.pitch);
    autoOrbit = true;
    return true;
}

let swayOptions=SWAY_DEFAULTS, lastMouseCamera=-Infinity;
let cameraSway=0, desktopStage=false, anchorX=0, anchorY=0, avatarHeight=680;
const footPrompt=new FootPrompt();
const statusHUD=createRealtimeStatus();const receiveHUD=document.createElement("div");receiveHUD.id="receive-progress";const receiveText=document.createElement('span');receiveText.id='receive-text';
const cancelButton=document.createElement('button');cancelButton.id='cancel-response';cancelButton.type='button';cancelButton.title='応答生成を中断';cancelButton.setAttribute('aria-label','応答生成を中断');cancelButton.disabled=true;cancelButton.dataset.state="off";cancelButton.innerHTML='<svg viewBox="0 0 24 24" fill="currentColor"><rect x="5" y="5" width="14" height="14" rx="1.5"/></svg>';
cancelButton.addEventListener('click',e=>{e.stopPropagation();if(!cancelButton.disabled)bridge?.cancelResponse();});
const earButton=document.createElement('button'),cameraButton=document.createElement('button'),boardButton=document.createElement('button');
const boardPath='<rect x="3" y="4" width="18" height="14" rx="1"/><path d="M12 18v3M8 21h8"/>'; 
const earPath='<path d="M6 9a6 6 0 1 1 12 0c0 4-5 5-5 9a3 3 0 0 1-6 0M9 9a3 3 0 0 1 6 0c0 2-3 3-3 5"/>';
const cameraPath='<path d="M3 7h4l2-3h6l2 3h4v13H3z"/><circle cx="12" cy="13" r="4"/>';
const iconKeys=new WeakMap();
function setIcon(button,state,path){const key=JSON.stringify(state);if(iconKeys.get(button)===key)return;iconKeys.set(button,key);button.dataset.state=state.pending?'starting':state.on?'ready':'off';button.disabled=state.disabled;button.title=state.title;button.setAttribute('aria-label',state.title);button.setAttribute('aria-pressed',String(state.on));button.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${path}${!state.on&&!state.pending?'<path d="M3 3l18 18"/>':''}</svg>`;}
for(const b of [earButton,cameraButton,boardButton]){b.type='button';b.className='avatar-control';}
function updateControls(c){stageBar.panelVisibility(c.board,c.chat);const states=controlStates(c.ear,c.camera,c.can_cancel);setIcon(earButton,states.ear,earPath);setIcon(cameraButton,states.camera,cameraPath);setIcon(boardButton,{on:!!c.board,disabled:false,title:'ボード表示（1〜5）'},boardPath);boardButton.removeAttribute('aria-pressed');boardButton.setAttribute('aria-haspopup','menu');cancelButton.disabled=states.stop.disabled;cancelButton.dataset.state=states.stop.on?'stop':'off';cancelButton.title=states.stop.title;cancelButton.setAttribute('aria-label',states.stop.title);}
updateControls({});
earButton.addEventListener('click',e=>{e.stopPropagation();if(!earButton.disabled)bridge?.toggleMic();});cameraButton.addEventListener('click',e=>{e.stopPropagation();bridge?.toggleCamera();});
boardButton.addEventListener('click',e=>{e.stopPropagation();bridge?.openBoardMenu();});
let hoverPoint=null,bodyHover=false,maskRows=null,controlsUntil=0;
let touchEnabled=false,touchAvailable=false,lastTouchCheck=0;const touchDwell=new TouchDwell();const touchPhysics=new TouchPhysics();
function shortcutButton(id,title,path,activate){
    const button=document.createElement('button');button.type='button';button.id=id;button.title=title;button.setAttribute('aria-label',title);
    button.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${path}</svg>`;
    button.addEventListener('click',e=>{e.stopPropagation();activate();});return button;
}
const chatButton=shortcutButton('text-chat','テキストチャット','<path d="M4 4h16v12H9l-5 4z"/><path d="M8 8h8M8 12h5"/>',()=>walkMode?stageAction('chat'):bridge?.openTextInput());
const folderButton=shortcutButton('generated-folder','生成物フォルダを開く','<path d="M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z"/>',()=>{if(!walkMode)bridge?.openGeneratedFolder();});
const taskButton=document.createElement('button');taskButton.type='button';taskButton.id='media-tasks';taskButton.hidden=true;taskButton.title='作業・生成物を確認';taskButton.addEventListener('click',e=>{e.stopPropagation();bridge?.openMediaTasks();});
function updateTasks(n){n=Number.isInteger(n)&&n>0?n:0;if(taskButton.hidden!==!n)taskButton.hidden=!n;const text=n?`作業中：${n}件`:'';if(taskButton.textContent!==text)taskButton.textContent=text;}
receiveHUD.append(earButton,chatButton,cameraButton,boardButton,cancelButton,folderButton,taskButton);document.body.append(receiveHUD);let headTopOffset=.15;const headPoint=new THREE.Vector3(), headBase=new THREE.Vector3();
const msg=document.getElementById('msg');let time=0;
const framePacer=new FramePacer(),floorMasks=new FloorMaskCache(),metrics=new Metrics();
let idleFPS=30,activeFPS=60,projectionKey='';
function configurePerformance(p={}){
    idleFPS=p.idle_fps??30;activeFPS=p.active_fps??60;
    const next=p.render_scale??1;
    if(next!==renderScale){renderScale=next;renderer.setPixelRatio(basePixelRatio*renderScale);}
    metrics.configure(!!p.log,performance.now());framePacer.invalidate();
}
function resize(){cameraTransition.clear();const w=Math.max(1,innerWidth),h=Math.max(1,innerHeight);renderer.setSize(w,h);fit();framePacer.invalidate();lastMask=-100;}
let frameTransition=null, currentFrame=null;
const hudReference=new THREE.Vector3(),cameraOrbitOffset=new THREE.Vector3();
const cameraFollow=new HorizontalCameraFollow();
function frameTarget(frame){const target=center.clone();target.y=frame.y;return target;}
function horizontalAvatarPosition(){
    const position=avatarRoot.position.clone();
    // Include the current VRMA hips translation before commitMotionPosition()
    // transfers it to avatarRoot. This keeps the follow position continuous
    // at the end of a motion and during crossfades. Do not track vertical bob.
    const hip=motionHipRest&&vrm?.humanoid.getNormalizedBoneNode('hips');
    if(hip){
        const delta=hip.position.clone().sub(motionHipRest);delta.y=0;
        if(hip.parent){const origin=hip.parent.localToWorld(new THREE.Vector3());delta.copy(hip.parent.localToWorld(delta)).sub(origin);}
        position.x+=delta.x;position.z+=delta.z;
    }
    return position;
}
function syncCameraFollow(){
    const position=horizontalAvatarPosition();
    // Engine root motion is visible on the desktop, rather than cancelled
    // visually by centering the camera on every step. At a monitor edge the
    // camera follows only the new delta, leaving the body pose untouched.
    const engineTravel=!walkMode&&desktopStage&&enginePose&&!strolling;
    const following=engineTravel?!strollVisible(position):!walkMode&&stageSettings.follow&&!strolling;
    return cameraFollow.update(position,cameraOrbitOffset,following);
}
function avatarPivot(target){
    const pivot=avatarRoot.localToWorld(target.clone()),position=horizontalAvatarPosition();
    pivot.x+=position.x-avatarRoot.position.x;pivot.z+=position.z-avatarRoot.position.z;
    return pivot;
}
const radians=THREE.MathUtils.degToRad;
// Switching modes must not change the viewing angle or magnification.
function effectivePitch(pitch){return pitch;}
// The look target can differ from the avatar after walking or camera pan.
// Rotate the complete camera frame around the current avatar framing pivot,
// retaining its screen displacement instead of orbiting the old look target.
function syncStageCameraFollow(pos){
    if(stageSettings.follow){stageTarget.x+=pos.x-stageFollowPos.x;stageTarget.z+=pos.z-stageFollowPos.z;}
    stageFollowPos.copy(pos);
}
function setStageOrbitAngles(yaw,pitch){
    if(vrm&&(yaw!==stageYaw||pitch!==stagePitch)){
        syncStageCameraFollow(horizontalAvatarPosition());
        const target=frameTarget(currentFrame??desiredFrame());
        const offset=stageTarget.clone().sub(target);
        const next=orbitOffset(target,offset,avatarPivot(target),radians(stageYaw),radians(stagePitch),radians(yaw),radians(pitch));
        stageTarget.set(target.x+next.x,target.y+next.y,target.z+next.z);
    }
    stageYaw=yaw;stagePitch=pitch;
}
// Optical zoom around the current avatar, not the fixed projection center.
function setStageZoom(zoom){
    if(zoom===stageZoom)return;
    if(vrm){
        syncStageCameraFollow(horizontalAvatarPosition());
        const pivot=avatarPivot(frameTarget(currentFrame??desiredFrame()));
        const next=zoomTarget(stageTarget,pivot,radians(stageYaw),radians(stagePitch),stageZoom,zoom);
        stageTarget.set(next.x,next.y,next.z);
    }
    stageZoom=zoom;
}
function setOrbitAngles(yaw,pitch){
    if(currentFrame&&vrm){
        syncCameraFollow();
        const target=frameTarget(currentFrame);
        const next=orbitOffset(target,cameraOrbitOffset,avatarPivot(target),radians(cameraYaw),radians(effectivePitch(cameraPitch)),radians(yaw),radians(effectivePitch(pitch)));
        cameraOrbitOffset.set(next.x,next.y,next.z);
    }
    cameraYaw=yaw;cameraPitch=pitch;
}
function desiredFrame(){return bounds?frameFor(framing,bounds.min.y,bounds.max.y,framingBottom.hips,framingBottom.chest,framingBottom.head):{y:center.y,height:frameHeight};}
// Update the lens and the off-axis projection together. The old layout FOV
// is a pixel-size reference, not the actual photographic lens angle.
function applyCameraProjection(w,h,p,fov){
    const key=`${w}:${h}:${p?`${p.offsetX}:${p.offsetY}`:'compact'}:${fov}`;
    if(key===projectionKey)return;
    projectionKey=key;camera.fov=fov;
    if(p)camera.setViewOffset(w,h,p.offsetX,p.offsetY,w,h);
    else{camera.aspect=w/h;camera.clearViewOffset();}
}
function lensFor(target,yaw,pitch,zoom,layoutFov){
    const depthOffset=vrm&&stageSettings.follow&&!(!walkMode&&strolling)?subjectDepthOffset(target,avatarPivot(center),yaw,pitch):0;
    return perspectiveLens({fullHeight:frameHeight,height:currentFrame.height,scale,zoom,layoutFov,depthOffset});
}
function fit(){
    if(vrm)syncCameraFollow();
    if(walkMode){
        const w=Math.max(1,innerWidth),h=Math.max(1,innerHeight),v=stageViewport??{x:0,y:0,width:w,height:h};
        const x=v.x+v.width/2,y=v.y+v.height/2;
        const p=stageLayout==='initial'?stageProjection(w,h,anchorX,anchorY,avatarHeight):stageProjection(w,h,x,y,Math.min(v.height*.78,avatarHeight));
        const pos=horizontalAvatarPosition();syncStageCameraFollow(pos);
        const goal=desiredFrame();const oldFrame=currentFrame??goal;
        if(frameTransition){const t=(time-frameTransition.start)/.45;currentFrame=interpolateFrame(frameTransition.from,goal,t);if(t>=1)frameTransition=null;}else currentFrame=goal;
        stageTarget.y+=currentFrame.y-oldFrame.y;stageFrame=currentFrame;
        const target=stageTarget,yaw=radians(stageYaw),pitch=radians(stagePitch);
        const lens=lensFor(target,yaw,pitch,stageZoom,p.fov),d=lens.distance;
        applyCameraProjection(w,h,p,lens.fov);
        camera.position.set(target.x+d*Math.cos(pitch)*Math.sin(yaw),target.y+d*Math.sin(pitch),target.z+d*Math.cos(pitch)*Math.cos(yaw));applySway(target,frameTarget(currentFrame));
        stageBar.position(x,v.y+8,v.width);return;
    }
    const w=Math.max(1,innerWidth),h=Math.max(1,innerHeight);
    const p=desktopStage?stageProjection(w,h,anchorX,anchorY,avatarHeight):null;
    const goal=desiredFrame();
    if(frameTransition){const t=(time-frameTransition.start)/.45;currentFrame=interpolateFrame(frameTransition.from,goal,t);if(t>=1)frameTransition=null;}
    else currentFrame=goal;
    const frameCenter=frameTarget(currentFrame),target=frameCenter.clone().add(cameraOrbitOffset);
    const yaw=radians(cameraYaw),pitch=radians(effectivePitch(cameraPitch));
    const lens=lensFor(target,yaw,pitch,cameraZoom,p?.fov??30),d=lens.distance;
    applyCameraProjection(w,h,p,lens.fov);
    camera.position.set(target.x+d*Math.cos(pitch)*Math.sin(yaw),target.y+d*Math.sin(pitch),target.z+d*Math.cos(pitch)*Math.cos(yaw));
    applySway(target,frameCenter);
}
function applySway(target,frameCenter){
    const pivot=avatarPivot(frameCenter);
    const sway=radians(cameraSway);
    const eye=orbitPoint(camera.position,pivot,sway),look=orbitPoint(target,pivot,sway);
    // Derive the HUD reference from the displayed camera target, including any
    // frozen sway. It must translate with the camera during a coordinate rebase.
    hudReference.set(look.x-frameCenter.x,look.y-frameCenter.y,look.z-frameCenter.z);
    camera.position.set(eye.x,eye.y,eye.z);camera.lookAt(look.x,look.y,look.z);camera.updateMatrixWorld(true);
}
function modelAspects(){
    // Estimate full lateral reach from the rest-pose arm-chain lengths.
    const pos=name=>vrm.humanoid.getNormalizedBoneNode(name)?.getWorldPosition(new THREE.Vector3());
    let reach=Math.max((bounds.max.x-bounds.min.x)/2,(bounds.max.z-bounds.min.z)/2,frameHeight*.52);
    for(const side of ['left','right']){
        const a=pos(side+'UpperArm'),b=pos(side+'LowerArm'),c=pos(side+'Hand');
        if(a&&b&&c)reach=Math.max(reach,Math.hypot(a.x-center.x,a.z-center.z)+a.distanceTo(b)+b.distanceTo(c)+frameHeight*.08);
    }
    reach*=1.2;
    return Object.fromEntries(FRAMINGS.map(mode=>[mode,frameAspect(frameFor(mode,bounds.min.y,bounds.max.y,framingBottom.hips,framingBottom.chest,framingBottom.head),reach)]));
}
resize();addEventListener('resize',resize);
function report(data){bridge?.report(JSON.stringify(data));}
function expr(name,v){const e=vrm?.expressionManager;if(e?.getExpression(name))e.setValue(name,v);}
async function loadModel(url){cameraTransition.clear();interruptStroll();strollSchedule.reset();cameraMove=null;const gen=++modelGeneration;++motionGeneration;msg.textContent='読み込み中…';const loader=new GLTFLoader();loader.register(p=>new VRMLoaderPlugin(p));const gltf=await loader.loadAsync(url);const next=gltf.userData.vrm;if(!next)throw Error('VRMモデルではありません');if(gen!==modelGeneration){VRMUtils.deepDispose(next.scene);return false;}++motionGeneration;if(vrm){touchPhysics.reset();endWalk();mixer?.stopAllAction();avatarRoot.remove(vrm.scene);VRMUtils.deepDispose(vrm.scene);}finishMotion('model_changed');cameraTransition.clear();vrm=next;lastMotionDone=null;lastMotionStart=null;motionTerminals.length=0;vrm.scene.traverse(node=>{if(node.isSkinnedMesh)node.frustumCulled=false;});frontFollow.reset();stage.clearTrail();VRMUtils.rotateVRM0(vrm);cameraOrbitOffset.set(0,0,0);cameraFollow.reset();cameraSway=0;avatarRoot.position.set(0,0,0);avatarRoot.quaternion.identity();motionHipRest=null;avatarRoot.add(vrm.scene);stage.applyModel(vrm);if(walkMode)stageTarget.set(0,0,0);if(vrm.lookAt){const proxy=new VRMLookAtQuaternionProxy(vrm.lookAt);proxy.name='VRMLookAtQuaternionProxy';vrm.scene.add(proxy);}mixer=new THREE.AnimationMixer(vrm.scene);action=null;poseTransition=null;heldPose=null;motionExpressions.clear();idleAction=null;++idleGeneration;facial.resetExpressions();resetBodyPose();vrm.update(0);vrm.scene.updateMatrixWorld(true);const box=new THREE.Box3().setFromObject(vrm.scene,true);bounds=box.clone();box.getCenter(center);frameHeight=Math.max(.5,box.max.y-box.min.y);
director.bind(vrm,frameHeight);
camera.layers.set(0);
if(director.first){director.mode='free';switchCamera('fps');}
const head=vrm.humanoid.getRawBoneNode('head');headTopOffset=head?Math.max(.04,box.max.y-head.getWorldPosition(headPoint).y):frameHeight*.1;framingBottom={};for(const name of ["hips","chest","head"]){const n=vrm.humanoid.getNormalizedBoneNode(name);if(n)framingBottom[name]=n.getWorldPosition(new THREE.Vector3()).y;}frameTransition=null;if(walkMode){stageDesktopOffset.set(0,0,0);stageRecenter();}else fit();msg.textContent='';prepareIdle();report({event:'loaded',expressions:Object.keys(vrm.expressionManager?.expressionMap||{}),frame_aspects:modelAspects()});return true;}
let loadRequests=0;
async function load(url){
    ++loadRequests;modelLoading=true;
    try{return await loadModel(url);}
    finally{if(--loadRequests===0){modelLoading=false;msg.textContent='';}}
}
function canIdleReturn(){return !!vrm&&!modelLoading&&!walker&&!action&&!poseTransition&&dragPointer===null&&!touchPhysics.active&&captureToken===null&&!loadingUserMotions.size;}
function currentBodyPose(includeLegacyPosture=false){
    if(!vrm)throw Error('モデル未ロード');
    const h=vrm.humanoid;
    const pose=fromNormalizedPose(h.getNormalizedPose(),h.normalizedRestPose.hips.position[1]);
    // Horizontal displacement is committed to avatarRoot on replacement. Do not replay it twice.
    pose.hipsOffset[0]=0;pose.hipsOffset[2]=0;
    if(includeLegacyPosture){const world=name=>h.getNormalizedBoneNode(name)?.getWorldPosition(new THREE.Vector3()).toArray();return {pose,posture:classifyStanding(pose,world('hips'),world('neck')??world('head'))};}
    return {pose,idleReturnRevision,eligible:canIdleReturn()};
}
async function motion(url,loop,fade,speed=1,id,autonomous=false,returnRevision=null,stream=null){
    if(!vrm)throw Error('モデル未ロード');
    if(strolling)interruptStroll();
    strollSchedule.defer(time,3);strollSchedule.origin=null;
    if(returnRevision!==null&&(returnRevision!==idleReturnRevision||!canIdleReturn()))return false;
    if(manualWalking||(autonomous&&(action||walker||poseTransition)))return false;
    const gen=++motionGeneration,model=vrm;
    motionLoads.set(id,gen);
    let a;
    if(stream) {
        a=stream.queue.shift();
    } else {
        const l=new GLTFLoader();l.register(p=>new VRMAnimationLoaderPlugin(p));
        const g=await l.loadAsync(url);
        a=g.userData.vrmAnimations?.[0];
    }
    if(gen!==motionGeneration||model!==vrm)return false;
    if(strolling)interruptStroll();
    if(returnRevision!==null&&(returnRevision!==idleReturnRevision||!canIdleReturn()))return false;
    if(manualWalking||(autonomous&&(action||walker||poseTransition)))return false;
    if(!a)throw Error('VRMA animation not found');
    // Build the replacement before touching the current animation.
    const clip=createVRMAnimationClip(a,vrm);
    endWalk();if(action)commitMotionPosition();const from=capturePose(vrm.humanoid);
    if(returnRevision!==null){gazeHeld=false;gaze=[0,0];gazeCurrent=[0,0];}
    idleAction?.stop();releaseAction(action);action=null;finishMotion('replaced');heldPose=null;
    resetBodyPose();enginePose=returnRevision!==null;motionNotify=true;motionId=id;streamBuffer=stream;
    motionHipRest=vrm.humanoid.getNormalizedBoneNode('hips')?.position.clone()??null;
    const next=mixer.clipAction(clip);
    motionExpressions=new Set([...(a.expressionTracks?.preset?.keys()||[]),...(a.expressionTracks?.custom?.keys()||[])]);
    next.reset().setLoop(loop?THREE.LoopRepeat:THREE.LoopOnce,loop?Infinity:1);
    next.setEffectiveTimeScale(speed);next.clampWhenFinished=true;next.setEffectiveWeight(1).play();action=next;
    mixer.update(0);sampledPose=capturePose(vrm.humanoid);restorePose(from);
    beginPoseTransition(from,fade??.6);
    lastMotionStart={motion_id:id,...motionBoundary()};report({event:'motion_started',...lastMotionStart});return {motion_boundary:{pose_seq:lastMotionStart.pose_seq,pose_time:lastMotionStart.pose_time}};
}
// Determine the arm direction from the normalized skeleton instead of assuming
// a fixed left/right X-axis convention. Evaluate against the normalized rest pose.
function armRestZ(side){
    const upper=vrm?.humanoid?.getNormalizedBoneNode(side+'UpperArm');
    const lower=vrm?.humanoid?.getNormalizedBoneNode(side+'LowerArm');
    if(!upper||!lower)return 0;
    const direction=lower.position;
    // Rotate the actual rest direction towards down (about 24 degrees outward).
    // atan2 handles both +X and -X rest directions, including A-poses.
    const sign=Math.sign(direction.x);
    if(!sign)return 0;
    const target=Math.atan2(-Math.cos(.42),sign*Math.sin(.42));
    const rest=Math.atan2(direction.y,direction.x);
    return Math.atan2(Math.sin(target-rest),Math.cos(target-rest));
}
function bone(name,x,y,z){const b=vrm?.humanoid?.getNormalizedBoneNode(name);if(b)b.rotation.set(x,y,z);}
function applyReceiveProgress(c){
    strollBlocked=c.stroll_blocked!==false;if(strollBlocked)interruptStroll();touchPhysics.configure(c.touch_physics);touchEnabled=!!c.touch_enabled;touchAvailable=!!c.touch_available;touchDwell.configure(c.touch_dwell,c.touch_cooldown);if(!touchEnabled)touchDwell.reset();if(receiveText.textContent!==(c.text||''))receiveText.textContent=c.text||'';updateControls(c);updateTasks(c.task_count);statusHUD.notice(c.notice||'');statusHUD.activity(c.activity||'');
}
function applyViewCommand(c){
    // Do not overwrite a live camera angle with the last saved mouse angle
    // when a routine resize, zoom or options update sends the full view.
    if (typeof c.front_follow === 'boolean' && frontEnabled !== c.front_follow) {
        frontEnabled = !!c.front_follow;
        frontFollow.reset();
        if (!frontEnabled && autoOrbit) {
            const v = viewAngles();
            c.yaw = v.yaw;
            bridge?.orbit(v.yaw, v.pitch);
            autoOrbit = false;
        }
    }
    if(c.camera_sway)swayOptions=c.camera_sway;desktopPadEnabled=c.desktop_gamepad!==false;configurePerformance(c.performance);lastMask=-100;if(walkMode===(!!c.walk_mode&&!!c.stage)&&!desktopPadDirty&&performance.now()-desktopPadLastMove>350){if(framing!==c.framing&&currentFrame)frameTransition={from:{...currentFrame},start:time};framing=c.framing;if(!walkMode){cameraZoom=c.zoom;setOrbitAngles(autoOrbit ? cameraYaw : (c.yaw??0),c.pitch??0);}}maskEnabled=c.mask;desktopStage=!!c.stage;stageViewport=c.stage_viewport??null;layoutDirectorFade();if(c.studio_input){const old=studioInput.options;studioInput.configure(c.studio_input);if(walkMode){if(old.move&&!studioInput.options.move){manualStop();if(walker&&destination.visible&&!strolling)endWalk();}if(old.touch&&!studioInput.options.touch){touchPhysics.cancel();touchDwell.reset();}if(old.rotate&&!studioInput.options.rotate||old.pan&&!studioInput.options.pan||old.zoom&&!studioInput.options.zoom){cameraMove=null;cancelDrag();}}}if(c.stage_options)stageChange(c.stage_options);setWalkMode(!!c.walk_mode&&desktopStage);anchorX=c.anchor_x??innerWidth/2;anchorY=c.anchor_y??innerHeight/2;avatarHeight=c.avatar_height??innerHeight;
    if (c.camera_mode && !(walkMode&&studioInput.directorCamera&&stage.showDirector.sample()?.camera.enabled)) {
        switchCamera(c.camera_mode);
        if (walkMode && director.mode !== 'free') stageBar.view(director.mode);
    }
    // Apply both changes in this view update, including when the anchor was already centered.
    if(c.recenter && vrm)stageRecenter();
    else fit();
}
async function command(c){switch(c.op){case 'receive_progress':applyReceiveProgress(c);break;case 'realtime_status':statusHUD.set(c.phase,c.elapsed);break;case 'foot_prompt':footPrompt.set(c.motion_id,c.text);break;case 'show_message':statusHUD.message(c.text,c.duration,c.style);break;case 'load':clearCapturePose();return await load(c.url);case 'get_body_pose':return currentBodyPose();case 'pose_wire_config':poseWireFPS=Math.max(0,Math.min(60,Number(c.fps)||0));poseDiag=c.diagnostics?new PoseDiagnostics(performance.now()):null;if(poseDiag)window.__fusionvrmPoseProbe=()=>poseDiag.probe(performance.now(),{configured_fps:poseWireFPS,model:!!vrm,bridge:!!bridge,draw_mode:drawingMode});else delete window.__fusionvrmPoseProbe;break;
case 'get_current_pose':return snapshotPose(vrm?.humanoid);
case 'director_resume_camera':studioInput.newScene();framePacer.invalidate();break;
case 'director_manual_camera':studioInput.manualCamera();break;
case 'director_scene':directorFade.setScene(c.scene||null,!!c.fade&&walkMode);break;
case 'director_clock':directorFade.setClock(c);break;
case 'studio_control':stageBar.studio(!!c.user,!!c.busy,c.status);if(!c.user||!c.busy)clearCapturePose();lastMask=-100;break;
case 'director_stand':{
    // A late Director stop must not cancel a user motion or live capture.
    if(!vrm||!enginePose||walker||captureToken!==null||dragPointer!==null||loadingUserMotions.size)return false;
    ++motionGeneration;++idleReturnRevision;touchPhysics.cancel();commitMotionPosition();
    const from=capturePose(vrm.humanoid);releaseAction(action);action=null;motionExpressions.clear();
    idleAction?.stop();finishMotion('stopped');gazeHeld=false;gaze=[0,0];gazeCurrent=[0,0];
    resetBodyPose();holdBodyPose();if(idleMode==='natural')heldPose=null;
    restorePose(from);beginPoseTransition(from,1.2);framePacer.invalidate();return true;
}
case 'capture_pose':{
    if(!vrm||!walkMode||!c.rotations||typeof c.rotations!=='object')return false;
    enginePose=false;
    if(captureToken!==c.direct_motion_token){
        await command({op:'stop'});captureToken=c.direct_motion_token;gazeHeld=false;gaze=[0,0];gazeCurrent=[0,0];
        idleAction?.stop();heldPose=capturePose(vrm.humanoid);const hip=vrm.humanoid.getNormalizedBoneNode('hips');captureRest=hip?.position.clone();if(captureRest)captureRest.fromArray(vrm.humanoid.normalizedRestPose.hips.position);
        captureBasis=c.root_motion===true&&hip?captureRootBasis(avatarRoot,hip,THREE.Vector3):null;
    }
    if(walker||action)return false;
    const now=performance.now();
    if(captureInterpolation.receive(vrm.humanoid,c.rotations,c.root,captureRest,now,{
        enabled:c.interpolate!==false,blendFirst:true,frame:c.frame,switches:c.person_switches,
        rootMotion:!!captureBasis,rootScale:c.root_scale,
    })){
        heldPose=applyLiveCapture(now);idleBlend=0;framePacer.invalidate();
    }
    return true;
}
case 'cancel_motion_load':if(motionLoads.get(c.motion_id)===motionGeneration)++motionGeneration;break;
case 'invalidate_idle_return':if(controlRevision===null||c.control_revision>=controlRevision){++idleReturnRevision;controlRevision=c.control_revision??null;}break;case 'motion':{
    if(c.return_revision!=null&&(c.return_revision!==idleReturnRevision||!canIdleReturn()))return false;
    clearCapturePose();
    const stream=c.piece?new MotionBuffer(c.stream_id):null;
    stream?.append(c.piece);
    const loading={};if(c.return_revision==null)loadingUserMotions.add(loading);
    try{return await motion(c.url,c.loop,c.fade,c.speed,c.id,!!c.autonomous,c.return_revision??null,stream);}
    finally{loadingUserMotions.delete(loading);motionLoads.delete(c.id);}
}
case 'stream_append':
case 'stream_end':
case 'stream_abort':
    if(!streamBuffer||streamBuffer.id!==c.stream_id)return false;
    if(c.op==='stream_abort')return command({op:'stop'});
    if(c.op==='stream_end')streamBuffer.ended=true;
    else streamBuffer.append(c.piece);
    return true;
case 'speed':action?.setEffectiveTimeScale(c.value);break;case 'stop':enginePose=false;clearCapturePose();interruptStroll();touchPhysics.cancel();if(c.user_motion_token!==undefined){gazeHeld=false;gaze=[0,0];gazeCurrent=[0,0];}++motionGeneration;endWalk();if(vrm&&(action||poseTransition)){commitMotionPosition();const from=capturePose(vrm.humanoid);releaseAction(action);action=null;motionExpressions.clear();poseTransition=null;holdBodyPose(from);finishMotion('stopped');}break;case 'reset_world_position':{const ok=resetWorldPosition();if(ok&&walkMode)stageRecenter();return ok;}case 'reset_body_pose':return resetWorldPosition(true);case 'walk_home':if(action||poseTransition||!vrm)return false;if(avatarRoot.position.length()>0.025)return startWalk(new THREE.Vector3());break;case 'expression':facial.setExpression(c.name,c.value);break;case 'emotion':facial.changeEmotion(c.name,c.value,c.duration,c.fade_in,c.fade_out,time);break;case 'emotion_clear':facial.changeEmotion('neutral',0,0,.25,0,time);break;case 'reset_expression':facial.resetExpressions();for(const n of Object.keys(vrm?.expressionManager?.expressionMap||{}))expr(n,0);break;case 'gaze':gaze=[c.yaw,c.pitch];gazeHeld=c.hold!==false;break;case 'scale':scale=c.value;fit();break;case 'stage_options':stageChange(c.options);break;case 'stage_pad':nativePad=c.pad;nativePadAt=performance.now();nativePadStatus=c.status||'';nativePadPaused=!!c.paused;break;case 'view':applyViewCommand(c);
    break;
case 'idle':idleMode=c.mode;idleURL=c.url;idleStrength=c.strength??1;prepareIdle();break;case 'idle_strength':idleStrength=c.value;break;case 'auto':auto=c.value;if(!auto)expr('blink',facial.expression.blink||0);break;case 'mouth':facial.setMouth(c.value,time);break;default:throw Error('unknown command');}return true;}
function renderAvatar(){
    // Framing is a camera operation in both modes. Do not crop at the old
    // desktop avatar window boundary: a pan, zoom, or mode switch can move
    // visible body parts (and the shadow) beyond that boundary.
    renderer.setScissorTest(false);
    renderer.render(scene,camera);
}
function notifyFootstep(){bridge?.stageAction('footstep',String(stageSettings.footstepVolume));}
function simulationTick(now,dt){if(poseDiag){poseDiag.tick(now);poseDiag.phase="stage_input";}if(metrics.enabled)metrics.ticks++;time+=dt;updateStageInput(dt);updateCameraMove();updateStroll();
if(poseDiag){poseDiag.phase="diagnostic_report";const sample=poseDiag.report(now,{visibility:document.visibilityState,focused:document.hasFocus(),model:!!vrm,configured_fps:poseWireFPS,draw_mode:drawingMode});if(sample)try{report({event:'pose_diagnostics',...sample});}catch(e){poseDiag.error('report',e);}}
if(poseDiag)poseDiag.phase="simulation";
updateAvatarSimulation(now,dt);
if(poseDiag)poseDiag.phase="idle";
}

function drawTick(){
const now=performance.now();
if(poseDiag)poseDiag.phase="frame_pacing";
// Only rendering is paced here; the simulation clock is independent.
const active=!!(cameraTransition.active||cameraMove||(walkMode&&stage.showDirector.plan)||captureInterpolation.active(now)||director.dynamic||walker||action||poseTransition||frameTransition||dragPointer!==null||hoverPoint||touchPhysics.active||facial.active||idleAction?.isRunning());
if(!framePacer.due(now,active?activeFPS:idleFPS)){if(poseDiag)poseDiag.phase="idle";return;}
if(poseDiag)poseDiag.phase="draw";
renderStageFrame();
poseDiag?.draw();
if(poseDiag)poseDiag.phase="hud_mask";
updateAvatarHUD();
const maskStart=metrics.enabled?performance.now():0;
if(updateMask()&&metrics.enabled){metrics.masks++;metrics.mask+=performance.now()-maskStart;}
const sample=metrics.sample(now);if(sample)report({event:'performance',...sample});
if(poseDiag)poseDiag.phase="idle";
}

function updateAvatarSimulation(now,dt){
if(vrm){if(idleAction){if(!action&&!walker&&!heldPose&&idleMode==="custom"&&auto){if(!idleAction.isRunning())idleAction.reset().play();}else if(idleAction.isRunning())idleAction.stop();}if(!walker&&!action&&heldPose){if(captureToken!==null&&captureInterpolation.target)heldPose=applyLiveCapture(now);else restorePose(heldPose);}else if(!walker&&!action&&!idleAction?.isRunning()){vrm.humanoid.resetNormalizedPose();const leftRest=armRestZ('left'),rightRest=armRestZ('right');bone('leftUpperArm',0,0,leftRest);bone('rightUpperArm',0,0,rightRest);const idleTarget=auto&&idleMode==='natural'?1:0;
idleBlend+=(idleTarget-idleBlend)*Math.min(1,dt*3);
const p=idlePose(time,idleStrength*idleBlend,idlePhase);

    bone('spine',...p.spine);bone('chest',...p.chest);
    bone('leftShoulder',...p.leftShoulder);bone('rightShoulder',...p.rightShoulder);
    bone('leftUpperArm',0,0,leftRest+p.leftArm);bone('rightUpperArm',0,0,rightRest+p.rightArm);
    bone('leftLowerArm',-p.leftElbow,0,0);bone('rightLowerArm',-p.rightElbow,0,0);
bone('head',gaze[1]*Math.PI/180+p.head[0],gaze[0]*Math.PI/180+p.head[1],p.head[2]);}else if(!walker&&action){idleBlend=0;if(sampledPose)restorePose(sampledPose);}if(!walker)mixer.update(dt);
if(action&&!walker)sampledPose=capturePose(vrm.humanoid);
// Blend against the freshly evaluated target pose each frame (no accumulated drift).
if(poseTransition){const tr=poseTransition;if(blendPose(tr.pose,(time-tr.start)/tr.duration)){poseTransition=null;if(tr.notify)finishMotion();}}
// LoopOnce is clamped so the final sampled pose is available before uncache.
// A clamped action holds the last pose during underrun. Do not commit root
// translation, reset the skeleton, or dispatch motion_done between chunks.
if(action&&!action.isRunning()&&!walker&&streamBuffer?.queue.length){
    const clip=createVRMAnimationClip(streamBuffer.queue.shift(),vrm);
    const speed=action.timeScale;
    releaseAction(action);
    action=mixer.clipAction(clip);
    action.clampWhenFinished=true;
    action.setLoop(THREE.LoopOnce,1).setEffectiveTimeScale(speed).play();
    mixer.update(0);
    sampledPose=capturePose(vrm.humanoid);
}
if(action&&!action.isRunning()&&!poseTransition&&(!streamBuffer||streamBuffer.drained)){
    commitMotionPosition();const finalPose=capturePose(vrm.humanoid);
    releaseAction(action);action=null;motionExpressions.clear();restorePose(finalPose);
    poseTransition=null;holdBodyPose(finalPose);finishMotion();
}
if(walker){try{if(walker.update(dt,walkMode&&stageSettings.footsteps&&stageSettings.footstepVolume>0?notifyFootstep:null)){endWalk(true);}}catch(e){if(manualWalking)reportManualError(e);else console.warn('walk update:',e);endWalk();}}
// Apply explicit head direction after animations, so VRMA/idle cannot reset it.
// Keep other bones, blink, facial expressions and lip sync independent.
if(captureToken===null&&stageSettings.stroll&&stageSettings.strollLook&&!strollBlocked&&!walker&&!action&&!poseTransition&&!gazeHeld&&dragPointer===null&&!idleAction?.isRunning()){const head=vrm.humanoid.getNormalizedBoneNode('head');if(head)head.rotateY(strollSchedule.look(time));}
if(captureToken===null&&gazeHeld&&!walker){const head=vrm.humanoid.getNormalizedBoneNode('head');if(head){const f=1-Math.exp(-dt*12);for(let i=0;i<2;i++)gazeCurrent[i]+=(gaze[i]-gazeCurrent[i])*f;head.rotation.set(THREE.MathUtils.degToRad(gazeCurrent[1]),THREE.MathUtils.degToRad(gazeCurrent[0]),0,'YXZ');}}facial.update(time,dt,auto,animatedExpression,expr);let restorePhysics=null;try{restorePhysics=touchPhysics.update(vrm,camera,hoverPoint,studioInput.allows('touch',walkMode)&&captureToken===null&&!walker&&!action&&!poseTransition&&dragPointer===null&&!msg.textContent,dt,performance.now(),innerWidth,innerHeight,bodyHover);}catch(e){console.warn('touch physics:',e);statusHUD.message('マウス接触反応（揺れ）エラー（設定を切り替えて再試行）',3,'normal');}try{vrm.update(dt);}finally{restorePhysics?.();}
if(poseWireFPS&&bridge&&now-poseWireAt>=1000/poseWireFPS){poseWireAt=now;let phase='sample';poseDiag?.attempt();try{const eligible=canIdleReturn(),frame=samplePose(vrm.humanoid,THREE.Vector3,++poseWireSeq,now/1000);poseDiag?.sample(now);phase='report';if(poseDiag)poseDiag.phase="pose_report";report({event:"pose_wire",eligible,engine_owned:enginePose,revision:idleReturnRevision,control_revision:controlRevision,motion_id:motionId,last_motion_start:lastMotionStart,last_motion_done:lastMotionDone,motion_terminals:motionTerminals,frame});poseDiag?.wire();}catch(e){poseDiag?.error(phase,e);}}
updateSimulationCamera(dt);
}
}

function updateSimulationCamera(dt){
const busy=!!(walker||action||poseTransition||frameTransition||cameraMove||cameraTransition.active||dragPointer!==null);
const quietMs=performance.now()-Math.max(desktopPadLastMove,lastMouseCamera);
const swayEnabled=swayAllowed(swayOptions,walkMode,busy,quietMs);
const nextSway=advanceSway(cameraSway,time,dt,swayEnabled,swayOptions);
const orbitChanged=followFront(dt,quietMs);
const settled=!swayEnabled&&Math.abs(nextSway)<.001?0:nextSway;const followed=syncCameraFollow();if(cameraTransition.active||director.dynamic||orbitChanged||walkMode||followed||walker||frameTransition||settled!==cameraSway||settled!==0){cameraSway=settled;fit();}
if(director.first){
    director.firstPerson(camera,dt,Math.max(1,innerWidth),Math.max(1,innerHeight),stageViewport);
    projectionKey=null;
}else if(director.dynamic){
    director.external(camera,dt,avatarPivot(frameTarget(currentFrame)),viewAngles().yaw+cameraSway);
}
}

function renderStageFrame(){
const plan=walkMode?stage.showDirector.sample():null;
if(walkMode){
    if(plan?.camera.enabled&&vrm&&studioInput.directorCamera){if(director.mode!=='free')switchCamera('free');setStageOrbitAngles(plan.camera.yaw,plan.camera.pitch);setStageZoom(plan.camera.zoom);fit();}
}
if(vrm&&cameraTransition.active&&cameraTransition.apply(camera,time,avatarPivot(frameTarget(currentFrame??desiredFrame())),director.first))projectionKey=null;
if(vrm)cameraTransition.remember(camera,director.first);
const position=horizontalAvatarPosition();
if(vrm)stage.sampleTrail(position);
// Update visuals only after the final camera is known, once per render.
stage.update(position,camera,studioInput.options.effects_follow);
// stage.update restores built-in theme visibility when a Director scene ends.
if(walkMode&&!plan)stage.themes.tick(camera,framePacer.delta);
const renderStart=metrics.enabled?performance.now():0;
renderAvatar();
if(metrics.enabled){metrics.frames++;metrics.render+=performance.now()-renderStart;}
}

function updateAvatarHUD(){
let statusAnchor=null;
const head=vrm?.humanoid.getRawBoneNode('head');
if(head&&!director.first&&!msg.textContent){
    head.getWorldPosition(headPoint);headBase.copy(headPoint).project(camera);headPoint.y+=headTopOffset;
    headPoint.project(camera);
    if(headPoint.z>=-1&&headPoint.z<=1)statusAnchor={x:(headPoint.x+1)*innerWidth/2,y:(1-headPoint.y)*innerHeight/2,headPixels:Math.abs(headBase.y-headPoint.y)*innerHeight/2};
}
bodyHover=!!(hoverPoint&&maskRows&&containsMaskPoint(maskRows,hoverPoint,innerWidth,innerHeight));
const touchNow=performance.now();
const cursor=contactCursor(bodyHover,dragPointer!==null&&dragButton===0&&!floorClick,!!(walkMode&&hoverPoint&&!bodyHover&&floorHit(hoverPoint.x,hoverPoint.y)));
if(canvas.style.cursor!==cursor)canvas.style.cursor=cursor;
if(!studioInput.allows('touch',walkMode)||!touchEnabled||!bodyHover||!vrm||msg.textContent){touchDwell.reset();}
else if(touchNow-lastTouchCheck>=100){lastTouchCheck=touchNow;
    // Do not change the latched body part while animated/dragging.
    const eligible=touchAvailable&&!walker&&!action&&!poseTransition&&dragPointer===null;
    const region=(walker||action||poseTransition||dragPointer!==null)?touchDwell.region:bodyRegion(vrm,camera,hoverPoint.x,hoverPoint.y,innerWidth,innerHeight);
    const fired=touchDwell.update(region,touchNow,eligible);if(fired)bridge?.bodyTouch(fired);
}
statusHUD.hover(bodyHover?receiveText.textContent:'');statusHUD.update(statusAnchor,framePacer.delta,stageSettings.strollRemarks && strollSchedule.restStarted!==null && !walker);
if(bodyHover||[earButton,chatButton,cameraButton,boardButton,cancelButton,folderButton].some(b=>b.matches(':hover')))controlsUntil=performance.now()+1000;
const controlsVisible=!!statusAnchor&&performance.now()<controlsUntil;
receiveHUD.classList.toggle('controls-visible',controlsVisible);
receiveHUD.classList.toggle('visible',!!statusAnchor&&(controlsVisible||!taskButton.hidden));
if(receiveHUD.classList.contains('visible')){
const rootScreen=horizontalAvatarPosition().project(camera);
const rootZero=hudReference.clone().project(camera);
const hudDx=(rootScreen.x-rootZero.x)*innerWidth/2,hudDy=(rootZero.y-rootScreen.y)*innerHeight/2;
const receiveHalf=Math.min(innerWidth/2,receiveHUD.offsetWidth/2+4);
receiveHUD.style.left=`${Math.max(receiveHalf,Math.min(innerWidth-receiveHalf,walkMode&&statusAnchor?statusAnchor.x:desktopStage?anchorX+hudDx:innerWidth/2))}px`;
receiveHUD.style.top=`${Math.max(20,Math.min(innerHeight-6,walkMode&&statusAnchor?statusAnchor.y+avatarHeight*.8:desktopStage?anchorY+avatarHeight/2-8+hudDy:innerHeight-8))}px`;
}
footPrompt.update(vrm, camera, motionId, director.first || !!msg.textContent,
    walkMode ? stageViewport : null, framePacer.delta, receiveHUD);
}
const maskCanvas=document.createElement('canvas');
const maskContext=maskCanvas.getContext('2d',{willReadFrequently:true});
const inputMaskRender=new InputMaskRender(renderer,scene,camera,stage,destination,THREE.WebGLRenderTarget);
function controlMasks(w,h){
    const rects=walkMode?[buttonMaskRect(stageBar.bar.getBoundingClientRect(),innerWidth,innerHeight,w,h)].filter(Boolean):[];
    if(!receiveHUD.classList.contains('visible'))return rects;
    return rects.concat([earButton,chatButton,cameraButton,boardButton,cancelButton,folderButton,taskButton].filter(b=>!b.hidden&&(b===taskButton||receiveHUD.classList.contains('controls-visible'))).map(b=>buttonMaskRect(b.getBoundingClientRect(),innerWidth,innerHeight,w,h)).filter(Boolean));
}
function sendMask(payload){
    if(!maskEnabled)return;
    const raw=JSON.stringify({...payload,walk_mode:walkMode});if(metrics.enabled)metrics.bytes+=raw.length;
    bridge.mask(raw);
}
function updateMask(){
    if(!bridge||time-lastMask<.12||dragPointer!==null)return false;
    lastMask=time;
    if(!vrm||msg.textContent){maskRows=null;sendMask(desktopStage?{width:256,height:256,rects:controlMasks(256,256),body_rects:[]}:{full:true});return true;}
    const w=Math.min(desktopStage?256:112,Math.max(1,Math.round(innerWidth/6))),h=Math.min(desktopStage?256:160,Math.max(1,Math.round(innerHeight/6)));
    if(maskCanvas.width!==w||maskCanvas.height!==h){maskCanvas.width=w;maskCanvas.height=h;}
    try{
        let pixels;
        if(desktopStage)pixels=inputMaskRender.read(w,h);
        else{maskContext.clearRect(0,0,w,h);maskContext.drawImage(renderer.domElement,0,0,w,h);pixels=maskContext.getImageData(0,0,w,h).data;}
        const body=maskRuns(w,h,(x,y)=>pixels[((desktopStage?h-1-y:y)*w+x)*4+3]>20,true);
        maskRows={w,h,rects:body};
        const rects=body.slice();
        if(walkMode && director.first && stageViewport){
            // Accept look gestures over transparent sky, only on the stage monitor.
            const v=stageViewport,sx=w/innerWidth,sy=h/innerHeight;
            const x=Math.floor(v.x*sx),y=Math.floor(v.y*sy);
            rects.push([x,y,Math.ceil((v.x+v.width)*sx)-x,Math.ceil((v.y+v.height)*sy)-y]);
        }else if(walkMode&&(director.first||(stage.showDirector.sample()?.background.mode??stageSettings.background)!=='desktop')){rects.push([0,0,w,h]);}
        else if(walkMode){
            const key=[w,h,innerWidth,innerHeight,...camera.matrixWorld.elements,...camera.projectionMatrix.elements].join(',');
            rects.push(...floorMasks.get(key,w,h,(x,y)=>floorHit((x+.5)*innerWidth/w,(y+.5)*innerHeight/h)));
            if(metrics.enabled){if(floorMasks.hit)metrics.floorHits++;else metrics.floorMisses++;}
        }
        rects.push(...controlMasks(w,h));
        sendMask((rects.length||desktopStage)?{width:w,height:h,rects,body_rects:body}:{full:true});
    }catch(e){maskRows=null;sendMask(desktopStage?{width:w,height:h,rects:controlMasks(w,h)}:{full:true});}
    return true;
}
async function prepareIdle(){
    const gen=++idleGeneration,model=vrm;releaseAction(idleAction);idleAction=null;
    if(!vrm||idleMode!=="custom"||!idleURL)return;
    try{
        const loader=new GLTFLoader();loader.register(p=>new VRMAnimationLoaderPlugin(p));
        const g=await loader.loadAsync(idleURL);if(gen!==idleGeneration||model!==vrm)return;
        const a=g.userData.vrmAnimations?.[0];if(!a)throw Error('VRMA animation not found');
        idleAction=mixer.clipAction(createVRMAnimationClip(a,vrm));idleAction.setLoop(THREE.LoopRepeat,Infinity);
    }catch(e){if(gen!==idleGeneration||model!==vrm)return;console.warn('idle VRMA:',e);idleMode='natural';report({event:'idle_error',error:String(e)});}
}
const channelScript=document.createElement('script');channelScript.src='qrc:///qtwebchannel/qwebchannel.js';channelScript.onerror=()=>{msg.textContent='QWebChannel load failed';};channelScript.onload=()=>new QWebChannel(qt.webChannelTransport,ch=>{bridge=ch.objects.bridge;bridge.command.connect(async raw=>{const c=JSON.parse(raw);try{const ok=await command(c);if(c.id)report({event:'result',id:c.id,ok:ok!==false,...(ok&&typeof ok==='object'?ok:{})});}catch(e){if(c.op==='load')msg.textContent=String(e);report({event:'result',id:c.id,ok:false,error:String(e)});}});bridge.ready();});

document.head.appendChild(channelScript);

// Drag via QWebChannel instead of a native application-wide Qt event filter.
const canvas=renderer.domElement;
canvas.style.touchAction='none';
// stageTarget is stored before visual yaw sway. Use the unswayed camera
// basis, but measure depth in the rendered view for a pixel-aligned drag.
function panStagePixels(dx,dy,onBody){
    cameraMove=null;
    const depth=onBody
        ? -camera.worldToLocal(avatarPivot(frameTarget(currentFrame??desiredFrame()))).z
        : camera.position.distanceTo(stageTarget);
    if(!(depth>0))return;
    const units=2*depth*Math.tan(radians(camera.fov/2))/Math.max(1,innerHeight);
    const delta=new THREE.Vector3(-dx*units,dy*units,0);
    delta.applyEuler(new THREE.Euler(-radians(stagePitch),radians(stageYaw),0,'YXZ'));
    stageTarget.add(delta);
    fit();
}
let rightBody=false;
let floorClick=false;let dragPointer=null,dragButton=null,lastX=0,lastY=0,lastMiddleClick=0,middleTravel=0,leftTravel=0,leftBody=false;
canvas.tabIndex=0;
const editable=e=>e.target?.matches?.('input,textarea,select,[contenteditable=true]');
window.addEventListener('keydown',e=>{if(!walkMode)return;if(e.code==='Escape'){e.preventDefault();stageAction('exit');return;}if(editable(e))return;
    if(['KeyW','KeyA','KeyS','KeyD','ShiftLeft','ShiftRight'].includes(e.code)){stageKeys.add(e.code);e.preventDefault();}
    if(!e.repeat){if(e.code==='Digit5')stagePreset('fps');else if(e.code==='KeyF')stageRecenter(true);else if(['Digit1','Digit2','Digit3','Digit4'].includes(e.code))stagePreset(({Digit1:'front',Digit2:'back',Digit3:'top',Digit4:'free'})[e.code]);}
});
stageBar.bar.addEventListener('focusin',()=>{stageKeys.clear();manualStop();});
window.addEventListener('keyup',e=>stageKeys.delete(e.code));window.addEventListener('blur',()=>{stageKeys.clear();manualStop();});document.addEventListener('visibilitychange',()=>{if(document.hidden){stageKeys.clear();manualStop();}});
canvas.addEventListener('contextmenu',e=>{if(walkMode)e.preventDefault();});
function saveOrbit(){bridge?.orbit(cameraYaw,cameraPitch);}
function resetOrbit(){setOrbitAngles(0,0);fit();saveOrbit();}
function dragMessage(phase,e){bridge?.drag(phase,Math.round(e.screenX),Math.round(e.screenY));}
canvas.addEventListener('pointermove',e=>{hoverPoint={x:e.clientX,y:e.clientY};});canvas.addEventListener('pointerleave',()=>{hoverPoint=null;touchDwell.reset();canvas.style.cursor='default';});window.addEventListener('blur',()=>{hoverPoint=null;touchDwell.reset();canvas.style.cursor='default';});
receiveHUD.addEventListener('pointermove',()=>{controlsUntil=performance.now()+1000;});
canvas.addEventListener('pointerdown',e=>{
    if(!(walkMode?[0,1,2]:[0,1]).includes(e.button)||!bridge||dragPointer!==null)return;interruptStroll();canvas.focus();
    touchDwell.update(touchDwell.region,performance.now(),false);touchPhysics.cancel();
    canvas.setPointerCapture(e.pointerId);dragPointer=e.pointerId;
    dragButton=e.button;lastX=e.screenX;lastY=e.screenY;middleTravel=0;leftTravel=0;
    const onBody=!!(maskRows&&containsMaskPoint(maskRows,{x:e.clientX,y:e.clientY},innerWidth,innerHeight));
    rightBody=dragButton===2&&onBody;
    if(dragButton===0){
        leftBody=onBody;
        floorClick=walkMode&&!leftBody;if(!walkMode)dragMessage('start',e);
    }
    e.preventDefault();
});
canvas.addEventListener('pointermove',e=>{
    if(e.pointerId!==dragPointer)return;
    if(!(e.buttons&(dragButton===1?4:dragButton===2?2:1))){finishDrag(e);return;}
    const dx=e.screenX-lastX,dy=e.screenY-lastY;
    // Keep the press point until the drag threshold is crossed.
    if(dragButton===2 && middleTravel===0 && Math.hypot(dx,dy)<=5)return;
    if(director.first && dragButton!==0){
        if(walkMode&&!studioInput.allows('rotate')){middleTravel+=Math.hypot(dx,dy);lastX=e.screenX;lastY=e.screenY;return;}
        if(walkMode)studioInput.manualCamera();
        middleTravel+=Math.hypot(dx,dy);
        director.look(-dx*.25,-dy*.25);
        lastX=e.screenX;lastY=e.screenY;return;
    }
    if(walkMode&&dragButton!==0){
        const key=dragButton===1&&e.shiftKey?'pan':'rotate';
        if(!studioInput.allows(key)){middleTravel+=Math.hypot(dx,dy);lastX=e.screenX;lastY=e.screenY;return;}
        if(dx||dy)studioInput.manualCamera();
    }
    if(director.dynamic && dragButton!==0) switchCamera('free',true);
    if(dragButton===0){
        leftTravel+=Math.hypot(dx,dy);
        if(!director.first && walkMode && leftBody && vrm && studioInput.allows('pan')){if(dx||dy)studioInput.manualCamera();panStagePixels(dx,dy,true);}
        else if(!floorClick&&!walkMode)dragMessage('move',e);
        lastX=e.screenX;lastY=e.screenY;
    }
    else if(walkMode&&dragButton===1&&e.shiftKey){
        middleTravel+=Math.hypot(dx,dy);
        if(stageSettings.follow)stageChange({...stageSettings,follow:false},true);
        panStagePixels(dx,dy,false);
        lastX=e.screenX;lastY=e.screenY;
    }
    else if(walkMode){cameraMove=null;middleTravel+=Math.hypot(e.screenX-lastX,e.screenY-lastY);setStageOrbitAngles(stageYaw-(e.screenX-lastX)*.4,THREE.MathUtils.clamp(stagePitch+(e.screenY-lastY)*.4,-89.9,89.9));stageView='free';stageBar.view('free');lastX=e.screenX;lastY=e.screenY;fit();}
    else{cameraMove=null;middleTravel+=Math.hypot(e.screenX-lastX,e.screenY-lastY);setOrbitAngles(((cameraYaw-(e.screenX-lastX)*.4)%360+360)%360,THREE.MathUtils.clamp(cameraPitch+(e.screenY-lastY)*.4,-89.9,89.9));lastX=e.screenX;lastY=e.screenY;fit();}
});
function finishDrag(e){
    if(e.pointerId!==dragPointer)return;
    const openMenu=walkMode && rightBody && e.type==='pointerup' && e.button===2 &&
        middleTravel===0 && Math.hypot(e.screenX-lastX,e.screenY-lastY)<=5;
    if(dragButton!==0||(walkMode&&leftBody))lastMouseCamera=performance.now();
    dragPointer=null;
    if(dragButton===0){
        if(floorClick){if(e.type==='pointerup'&&leftTravel<=5&&studioInput.allows('move',walkMode)){const p=floorHit(e.clientX,e.clientY);if(p)startWalk(p);}floorClick=false;}else if(!walkMode)dragMessage('end',e);

    }else{
        if(walkMode){if(e.type==='pointerup'&&middleTravel<=5&&dragButton===1){if(studioInput.allows('rotate')&&studioInput.allows('pan')&&studioInput.allows('zoom')){studioInput.manualCamera();if(director.first)director.reset();else stageRecenter(true);}}}
        else if(e.type==='pointerup'&&middleTravel<=5){const now=performance.now();if(lastMiddleClick&&now-lastMiddleClick<350){resetOrbit();lastMiddleClick=0;}else{lastMiddleClick=now;saveOrbit();}}else{lastMiddleClick=0;saveOrbit();}
    }
    dragButton=null;
    if(canvas.hasPointerCapture(e.pointerId))canvas.releasePointerCapture(e.pointerId);
    if(openMenu)stageAction('settings');
}
for(const event of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(event,finishDrag);
function cancelDrag(){
    lastMiddleClick=0;
    if(dragPointer===null)return;
    const id=dragPointer,button=dragButton;
    dragPointer=dragButton=null;
    leftBody=rightBody=floorClick=false;
    if(!walkMode){
        if(button===0)bridge?.drag('end',0,0);
        else saveOrbit();
    }
    if(canvas.hasPointerCapture(id))canvas.releasePointerCapture(id);
}
window.addEventListener('blur',cancelDrag);
document.addEventListener('visibilitychange',()=>{if(document.hidden)cancelDrag();});

canvas.addEventListener('auxclick',e=>{if(e.button===1)e.preventDefault();});
canvas.addEventListener('wheel',e=>{if(!bridge)return;if(walkMode){e.preventDefault();if(!studioInput.allows('zoom'))return;studioInput.manualCamera();}lastMouseCamera=performance.now();interruptStroll();e.preventDefault();if(director.first){director.look(0,0,e.deltaY<0?4:-4);return;}if(walkMode){cameraMove=null;setStageZoom(THREE.MathUtils.clamp(stageZoom*(e.deltaY<0?1.1:1/1.1),.5,2));fit();}else bridge.wheel(e.deltaY<0?1.1:1/1.1,e.ctrlKey,e.shiftKey);},{passive:false});
// Simulation is scheduled independently of the compositor. The Qt pulse
// uses the same clock when Chromium delays timers, never a second simulation.
const simulationClock=new SimulationClock(simulationTick);
function scheduleSimulation(){
    const now=performance.now();
    try{simulationClock.step(now);}
    finally{setTimeout(scheduleSimulation,Math.max(0,1000/60-(performance.now()-simulationClock.last)));}
}
window.__fusionvrmSimulationPulse=()=>simulationClock.step(performance.now(),true);
setTimeout(scheduleSimulation,1000/60);
new DrawScheduler(drawTick,drawingMode).start();
