import {FramePacer,FloorMaskCache,maskRuns,Metrics} from './performance.js';
import {TouchPhysics} from './touch-physics.js';
import {TouchDwell,contactCursor} from './touch.js';
import {bodyRegion} from './touch-bones.js';
import {createWalker} from './locomotion.js';
import {GRID_SIZE,inFloor} from './walk-state.js';
import {buttonMaskRect,controlStates} from './receive_controls.js';
import {createRealtimeStatus} from './realtime_status.js';
import {frameFor,frameAspect,interpolateFrame} from './framing.js';
import {stageProjection} from './desktop_stage.js';
import {advanceSway} from './camera_sway.js';
import {orbitPoint,orbitOffset} from './camera_orbit.js';
import {HorizontalCameraFollow, transferSwayOffset} from './camera_follow.js';
import {idlePose} from './idle.js';
import {capturePose,restorePose,blendPose} from './pose_transition.js';
import {fromNormalizedPose,classifyStanding} from './pose_constraints.js';
let idleReturnRevision=0;
import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {VRMLoaderPlugin,VRMUtils} from '@pixiv/three-vrm';
import {VRMAnimationLoaderPlugin,createVRMAnimationClip,VRMLookAtQuaternionProxy} from '@pixiv/three-vrm-animation';
const scene=new THREE.Scene(), camera=new THREE.PerspectiveCamera(30,1,.01,100), renderer=new THREE.WebGLRenderer({alpha:true,antialias:true});
const basePixelRatio=Math.min(devicePixelRatio,2);let renderScale=1;
renderer.setPixelRatio(basePixelRatio);renderer.setClearColor(0,0);document.body.appendChild(renderer.domElement);
const avatarRoot=new THREE.Group();scene.add(avatarRoot);
scene.add(new THREE.HemisphereLight(0xffffff,0x777788,2));const light=new THREE.DirectionalLight(0xffffff,2);light.position.set(2,4,3);scene.add(light);
let vrm,mixer,action,bridge,modelGeneration=0,motionGeneration=0,scale=1,frameHeight=1.7,center=new THREE.Vector3(0,.85,0),mouth=0,mouthTarget=0,lastAudio=0,expression={},gaze=[0,0],blinkAt=3,blinkStart=-10,auto=true;
let walkMode=false, walker=null, motionHipRest=null, motionNotify=true, heldPose=null, motionId=null, sampledPose=null;
const floor=new THREE.Mesh(new THREE.PlaneGeometry(1000,1000),new THREE.MeshBasicMaterial({visible:false,side:THREE.DoubleSide}));
floor.rotation.x=-Math.PI/2;scene.add(floor);floor.updateMatrixWorld(true);
const walkGrid=new THREE.GridHelper(GRID_SIZE,20,0x829aa8,0x829aa8);walkGrid.material.transparent=true;walkGrid.material.opacity=.38;walkGrid.material.depthWrite=false;walkGrid.position.y=.003;walkGrid.visible=false;scene.add(walkGrid);
const destination=new THREE.Mesh(new THREE.RingGeometry(.12,.17,40),new THREE.MeshBasicMaterial({color:0x66e4a2,side:THREE.DoubleSide,transparent:true,opacity:.9,depthWrite:false}));destination.rotation.x=-Math.PI/2;destination.position.y=.009;destination.visible=false;scene.add(destination);
const floorRay=new THREE.Raycaster(),floorNdc=new THREE.Vector2(),floorPlane=new THREE.Plane(new THREE.Vector3(0,1,0),0),floorPoint=new THREE.Vector3();
function floorHit(x,y){floorNdc.set(x/innerWidth*2-1,1-y/innerHeight*2);floorRay.setFromCamera(floorNdc,camera);const p=floorRay.ray.intersectPlane(floorPlane,floorPoint);return p&&inFloor(p.x,p.z)?p:null;}
function endWalk(){if(!walker)return;const finalPose=capturePose(vrm.humanoid);walker.dispose();walker=null;holdBodyPose(finalPose);destination.visible=false;}
function startWalk(point){
    ++idleReturnRevision;
    if(!vrm||action||poseTransition)return false;
    touchPhysics.cancel();
    if(Math.hypot(point.x-avatarRoot.position.x,point.z-avatarRoot.position.z)<0.025){endWalk();return false;}
    try{
        if(!walker){const before=capturePose(vrm.humanoid);idleAction?.stop();try{resetBodyPose();walker=createWalker(vrm,avatarRoot,scene,floor);heldPose=null;}catch(e){holdBodyPose(before);throw e;}}
        walker.moveTo(point.clone());destination.position.set(point.x,.009,point.z);destination.visible=walkMode;return true;
    }catch(e){endWalk();console.warn('locomotion:',e);statusHUD.message('歩行処理エラー',3,'normal');return false;}
}
// Manual reset: cancel locomotion and VRMA so neither can overwrite the reset.
// Keep the current root orientation and desktop anchor unchanged.
function resetWorldPosition(resetPose=false){
    if(!vrm)return false;
    touchPhysics.reset();
    ++motionGeneration;
    const notify=motionNotify&&(!!action||!!poseTransition?.notify);
    commitMotionPosition();
    const finalPose=capturePose(vrm.humanoid);
    endWalk();
    releaseAction(action);action=null;poseTransition=null;motionExpressions.clear();
    idleAction?.stop();motionHipRest=null;
    if(!resetPose){avatarRoot.position.set(0,0,0);cameraOrbitOffset.set(0,0,0);cameraFollow.reset();fit();}destination.visible=false;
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
    if(motionNotify&&motionId)report({event:'motion_done',motion_id:motionId,reason});
    motionNotify=false;motionId=null;sampledPose=null;
}
function setWalkMode(on){
    if(walkMode===on)return;
    ++idleReturnRevision;
    // A walker owns a fixed local-to-world frame; dispose it before rebasing.
    endWalk();destination.visible=false;
    if(vrm){
        const position=horizontalAvatarPosition();
        cameraFollow.update(position,cameraOrbitOffset,!walkMode);
        if(on){
            touchPhysics.cancel();
            cameraFollow.rebase(avatarRoot.position,position,cameraOrbitOffset);
            avatarRoot.updateMatrixWorld(true);
        }
        // Freeze the actually displayed camera (including idle sway). Do not
        // rotate around the moving avatar again while the walking camera is fixed.
        if(currentFrame){
            const target=frameTarget(currentFrame),pivot=avatarPivot(target);
            const angle=on?cameraSway:-walkYawBias;
            const offset=transferSwayOffset(target,cameraOrbitOffset,pivot,radians(angle));
            cameraOrbitOffset.set(offset.x,offset.y,offset.z);
        }
    }
    if(on){walkYawBias=cameraSway;cameraSway=0;}
    else{cameraSway=walkYawBias;walkYawBias=0;}
    walkMode=on;walkGrid.visible=on;lastMask=-100;
    fit();
}
let emotional={}, emotionTransition=null;
let gazeHeld=false, gazeCurrent=[0,0];
let motionExpressions=new Set(), poseTransition=null;
// Release generated clips after playback/fade; the mixer otherwise retains each unique clip.
function releaseAction(a){if(a){a.stop();mixer.uncacheAction(a.getClip());mixer.uncacheClip(a.getClip());}}
function beginPoseTransition(pose,duration,notify=false){
    poseTransition=duration>0?{pose,start:time,duration,notify}:null;
    if(!poseTransition&&notify)finishMotion();
}
function resetBodyPose(){vrm.humanoid.resetNormalizedPose();bone('leftUpperArm',0,0,armRestZ('left'));bone('rightUpperArm',0,0,armRestZ('right'));}
function holdBodyPose(pose=capturePose(vrm.humanoid)){heldPose=pose;restorePose(heldPose);idleBlend=0;}
function animatedExpression(n){return Boolean(action?.isRunning()&&motionExpressions.has(n));}
let framing="full", cameraZoom=1, cameraYaw=0, cameraPitch=0, maskEnabled=true, idleMode="natural", idleStrength=1, idleBlend=0, idlePhase=Math.random()*6.28, idleURL=null, idleAction=null, idleGeneration=0, bounds=null, framingBottom={}, lastMask=0;
let cameraSway=0, walkYawBias=0, desktopStage=false, anchorX=0, anchorY=0, avatarHeight=680;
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
function updateControls(c){const states=controlStates(c.ear,c.camera,c.can_cancel);setIcon(earButton,states.ear,earPath);setIcon(cameraButton,states.camera,cameraPath);setIcon(boardButton,{on:!!c.board,disabled:false,title:c.board?"ボードを非表示":"ボードを表示"},boardPath);cancelButton.disabled=states.stop.disabled;cancelButton.dataset.state=states.stop.on?'stop':'off';cancelButton.title=states.stop.title;cancelButton.setAttribute('aria-label',states.stop.title);}
updateControls({});
earButton.addEventListener('click',e=>{e.stopPropagation();if(!earButton.disabled)bridge?.toggleMic();});cameraButton.addEventListener('click',e=>{e.stopPropagation();bridge?.toggleCamera();});
boardButton.addEventListener('click',e=>{e.stopPropagation();bridge?.toggleBoard();});
let hoverPoint=null,bodyHover=false,maskRows=null,controlsUntil=0;
let touchEnabled=false,touchAvailable=false,lastTouchCheck=0;const touchDwell=new TouchDwell();const touchPhysics=new TouchPhysics();
function shortcutButton(id,title,path,activate){
    const button=document.createElement('button');button.type='button';button.id=id;button.title=title;button.setAttribute('aria-label',title);
    button.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${path}</svg>`;
    button.addEventListener('click',e=>{e.stopPropagation();activate();});return button;
}
const chatButton=shortcutButton('text-chat','テキストチャット','<path d="M4 4h16v12H9l-5 4z"/><path d="M8 8h8M8 12h5"/>',()=>bridge?.openTextInput());
const folderButton=shortcutButton('generated-folder','生成物フォルダを開く','<path d="M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z"/>',()=>bridge?.openGeneratedFolder());
const taskButton=document.createElement('button');taskButton.type='button';taskButton.id='media-tasks';taskButton.hidden=true;taskButton.title='作業・生成物を確認';taskButton.addEventListener('click',e=>{e.stopPropagation();bridge?.openMediaTasks();});
function updateTasks(n){n=Number.isInteger(n)&&n>0?n:0;if(taskButton.hidden!==!n)taskButton.hidden=!n;const text=n?`作業中：${n}件`:'';if(taskButton.textContent!==text)taskButton.textContent=text;}
receiveHUD.append(earButton,chatButton,cameraButton,boardButton,cancelButton,folderButton,taskButton);document.body.append(receiveHUD);let headTopOffset=.15;const headPoint=new THREE.Vector3(), headBase=new THREE.Vector3();
const msg=document.getElementById('msg');const clock=new THREE.Clock();let time=0;
const framePacer=new FramePacer(),floorMasks=new FloorMaskCache(),metrics=new Metrics();
let idleFPS=30,activeFPS=60,projectionKey='';
function configurePerformance(p={}){
    idleFPS=p.idle_fps??30;activeFPS=p.active_fps??60;
    const next=p.render_scale??1;
    if(next!==renderScale){renderScale=next;renderer.setPixelRatio(basePixelRatio*renderScale);}
    metrics.configure(!!p.log,performance.now());framePacer.invalidate();
}
function resize(){const w=Math.max(1,innerWidth),h=Math.max(1,innerHeight);renderer.setSize(w,h);fit();framePacer.invalidate();lastMask=-100;}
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
function syncCameraFollow(){return cameraFollow.update(horizontalAvatarPosition(),cameraOrbitOffset,!walkMode);}
function avatarPivot(target){
    const pivot=avatarRoot.localToWorld(target.clone()),position=horizontalAvatarPosition();
    pivot.x+=position.x-avatarRoot.position.x;pivot.z+=position.z-avatarRoot.position.z;
    return pivot;
}
const radians=THREE.MathUtils.degToRad;
// Switching modes must not change the viewing angle or magnification.
function effectivePitch(pitch){return pitch;}
function setOrbitAngles(yaw,pitch){
    if(currentFrame&&vrm){
        syncCameraFollow();
        const target=frameTarget(currentFrame);
        const next=orbitOffset(target,cameraOrbitOffset,avatarPivot(target),radians(cameraYaw+walkYawBias),radians(effectivePitch(cameraPitch)),radians(yaw+walkYawBias),radians(effectivePitch(pitch)));
        cameraOrbitOffset.set(next.x,next.y,next.z);
    }
    cameraYaw=yaw;cameraPitch=pitch;
}
function desiredFrame(){return bounds?frameFor(framing,bounds.min.y,bounds.max.y,framingBottom.hips,framingBottom.chest):{y:center.y,height:frameHeight};}
function fit(){
    if(vrm)syncCameraFollow();
    const w=Math.max(1,innerWidth),h=Math.max(1,innerHeight);
    const key=desktopStage?`stage:${w}:${h}:${anchorX}:${anchorY}:${avatarHeight}`:`compact:${w}:${h}`;
    if(key!==projectionKey){
        projectionKey=key;
        if(desktopStage){
            const p=stageProjection(w,h,anchorX,anchorY,avatarHeight);
            camera.fov=p.fov;camera.setViewOffset(w,h,p.offsetX,p.offsetY,w,h);
        }else{camera.fov=30;camera.aspect=w/h;camera.clearViewOffset();}
    }
    const goal=desiredFrame();
    if(frameTransition){const t=(time-frameTransition.start)/.45;currentFrame=interpolateFrame(frameTransition.from,goal,t);if(t>=1)frameTransition=null;}
    else currentFrame=goal;
    const frameCenter=frameTarget(currentFrame),target=frameCenter.clone().add(cameraOrbitOffset);
    const d=currentFrame.height/(2*Math.tan(THREE.MathUtils.degToRad(15)))*1.12/(scale*cameraZoom);
    const yaw=radians(cameraYaw+walkYawBias),pitch=radians(effectivePitch(cameraPitch));
    camera.position.set(target.x+d*Math.cos(pitch)*Math.sin(yaw),target.y+d*Math.sin(pitch),target.z+d*Math.cos(pitch)*Math.cos(yaw));
    // Keep the manual camera and desktop anchor unchanged. Rotate its entire
    // coordinate frame around the avatar's current horizontal world position.
    const pivot=avatarPivot(frameCenter);
    const sway=THREE.MathUtils.degToRad(walkMode?0:cameraSway);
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
    return Object.fromEntries(['full','upper','bust'].map(mode=>[mode,frameAspect(frameFor(mode,bounds.min.y,bounds.max.y,framingBottom.hips,framingBottom.chest),reach)]));
}
resize();addEventListener('resize',resize);
function report(data){bridge?.report(JSON.stringify(data));}
function expr(name,v){const e=vrm?.expressionManager;if(e?.getExpression(name))e.setValue(name,v);}
async function load(url){const gen=++modelGeneration;++motionGeneration;msg.textContent='読み込み中…';const loader=new GLTFLoader();loader.register(p=>new VRMLoaderPlugin(p));const gltf=await loader.loadAsync(url);const next=gltf.userData.vrm;if(!next)throw Error('VRMモデルではありません');if(gen!==modelGeneration){VRMUtils.deepDispose(next.scene);return false;}++motionGeneration;if(vrm){touchPhysics.reset();endWalk();mixer?.stopAllAction();avatarRoot.remove(vrm.scene);VRMUtils.deepDispose(vrm.scene);}finishMotion('model_changed');vrm=next;VRMUtils.rotateVRM0(vrm);cameraOrbitOffset.set(0,0,0);cameraFollow.reset();walkYawBias=0;cameraSway=0;avatarRoot.position.set(0,0,0);avatarRoot.quaternion.identity();motionHipRest=null;avatarRoot.add(vrm.scene);if(vrm.lookAt){const proxy=new VRMLookAtQuaternionProxy(vrm.lookAt);proxy.name='VRMLookAtQuaternionProxy';vrm.scene.add(proxy);}mixer=new THREE.AnimationMixer(vrm.scene);action=null;poseTransition=null;heldPose=null;motionExpressions.clear();idleAction=null;++idleGeneration;expression={};emotional={};emotionTransition=null;resetBodyPose();vrm.update(0);vrm.scene.updateMatrixWorld(true);const box=new THREE.Box3().setFromObject(vrm.scene,true);bounds=box.clone();box.getCenter(center);frameHeight=Math.max(.5,box.max.y-box.min.y);const head=vrm.humanoid.getRawBoneNode('head');headTopOffset=head?Math.max(.04,box.max.y-head.getWorldPosition(headPoint).y):frameHeight*.1;framingBottom={};for(const name of ["hips","chest"]){const n=vrm.humanoid.getNormalizedBoneNode(name);if(n)framingBottom[name]=n.getWorldPosition(new THREE.Vector3()).y;}frameTransition=null;fit();msg.textContent='';prepareIdle();report({event:'loaded',expressions:Object.keys(vrm.expressionManager?.expressionMap||{}),frame_aspects:modelAspects()});return true;}
function canIdleReturn(){return !!vrm&&!walker&&!action&&!poseTransition&&dragPointer===null&&!touchPhysics.active&&!msg.textContent;}
function currentBodyPose(){
    if(!vrm)throw Error('モデル未ロード');
    const h=vrm.humanoid;
    const pose=fromNormalizedPose(h.getNormalizedPose(),h.normalizedRestPose.hips.position[1]);
    // Horizontal displacement is committed to avatarRoot on replacement. Do not replay it twice.
    pose.hipsOffset[0]=0;pose.hipsOffset[2]=0;
    const world=name=>h.getNormalizedBoneNode(name)?.getWorldPosition(new THREE.Vector3()).toArray();
    const posture=classifyStanding(pose,world('hips'),world('neck')??world('head'));
    return {pose,posture,idleReturnRevision,eligible:canIdleReturn()};
}
async function motion(url,loop,fade,speed=1,id,autonomous=false,returnRevision=null){
    if(!vrm)throw Error('モデル未ロード');
    if(returnRevision!==null&&(returnRevision!==idleReturnRevision||!canIdleReturn()))return false;
    if(autonomous&&(action||walker||poseTransition))return false;
    const gen=++motionGeneration,model=vrm;
    const l=new GLTFLoader();l.register(p=>new VRMAnimationLoaderPlugin(p));
    const g=await l.loadAsync(url);
    if(gen!==motionGeneration||model!==vrm)return false;
    if(returnRevision!==null&&(returnRevision!==idleReturnRevision||!canIdleReturn()))return false;
    if(autonomous&&(action||walker||poseTransition))return false;
    const a=g.userData.vrmAnimations?.[0];if(!a)throw Error('VRMA animation not found');
    // Build the replacement before touching the current animation.
    const clip=createVRMAnimationClip(a,vrm);
    endWalk();if(action)commitMotionPosition();const from=capturePose(vrm.humanoid);
    if(returnRevision!==null){gazeHeld=false;gaze=[0,0];gazeCurrent=[0,0];}
    idleAction?.stop();releaseAction(action);action=null;finishMotion('replaced');heldPose=null;
    resetBodyPose();motionNotify=true;motionId=id;
    motionHipRest=vrm.humanoid.getNormalizedBoneNode('hips')?.position.clone()??null;
    const next=mixer.clipAction(clip);
    motionExpressions=new Set([...(a.expressionTracks?.preset?.keys()||[]),...(a.expressionTracks?.custom?.keys()||[])]);
    next.reset().setLoop(loop?THREE.LoopRepeat:THREE.LoopOnce,loop?Infinity:1);
    next.setEffectiveTimeScale(speed);next.clampWhenFinished=true;next.setEffectiveWeight(1).play();action=next;
    mixer.update(0);sampledPose=capturePose(vrm.humanoid);restorePose(from);
    beginPoseTransition(from,fade??.6);
    report({event:'motion_started',motion_id:id});return true;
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
function emotionChange(name,value,duration,fadeIn,fadeOut){
    const from={...emotional};
    emotionTransition={from,name,value,start:time,fadeIn,duration,fadeOut};
}
function updateEmotion(){
    if(!emotionTransition)return;
    const e=emotionTransition,t=time-e.start;
    const f=e.fadeIn?Math.min(1,t/e.fadeIn):1;
    const decay=t<=e.fadeIn+e.duration?1:Math.max(0,1-(t-e.fadeIn-e.duration)/Math.max(.001,e.fadeOut));
    const keys=new Set([...Object.keys(e.from),...Object.keys(emotional),e.name]);
    for(const n of keys){if(n==='neutral')continue;emotional[n]=((e.from[n]||0)*(1-f)+(n===e.name?e.value*f:0))*decay;if(!animatedExpression(n))expr(n,Math.max(expression[n]||0,emotional[n]));}
    if(decay===0){emotional={};emotionTransition=null;}
}
async function command(c){switch(c.op){case 'receive_progress':touchPhysics.configure(c.touch_physics);touchEnabled=!!c.touch_enabled;touchAvailable=!!c.touch_available;touchDwell.configure(c.touch_dwell,c.touch_cooldown);if(!touchEnabled)touchDwell.reset();if(receiveText.textContent!==(c.text||''))receiveText.textContent=c.text||'';updateControls(c);updateTasks(c.task_count);statusHUD.notice(c.notice||'');statusHUD.activity(c.activity||'');break;case 'realtime_status':statusHUD.set(c.phase,c.elapsed);break;case 'show_message':statusHUD.message(c.text,c.duration,c.style);break;case 'load':return await load(c.url);case 'get_body_pose':return currentBodyPose();case 'invalidate_idle_return':++idleReturnRevision;break;case 'motion':return await motion(c.url,c.loop,c.fade,c.speed,c.id,!!c.autonomous,c.return_revision??null);case 'speed':action?.setEffectiveTimeScale(c.value);break;case 'stop':touchPhysics.cancel();if(c.user_motion_token!==undefined){gazeHeld=false;gaze=[0,0];gazeCurrent=[0,0];}++motionGeneration;endWalk();if(vrm&&(action||poseTransition)){commitMotionPosition();const from=capturePose(vrm.humanoid);releaseAction(action);action=null;motionExpressions.clear();poseTransition=null;holdBodyPose(from);finishMotion('stopped');}break;case 'reset_world_position':return resetWorldPosition();case 'reset_body_pose':return resetWorldPosition(true);case 'walk_home':if(action||poseTransition||!vrm)return false;if(avatarRoot.position.length()>0.025)return startWalk(new THREE.Vector3());break;case 'expression':expression[c.name]=c.value;break;case 'emotion':emotionChange(c.name,c.value,c.duration,c.fade_in,c.fade_out);break;case 'emotion_clear':emotionChange('neutral',0,0,.25,0);break;case 'reset_expression':expression={};emotional={};emotionTransition=null;for(const n of Object.keys(vrm?.expressionManager?.expressionMap||{}))expr(n,0);break;case 'gaze':gaze=[c.yaw,c.pitch];gazeHeld=c.hold!==false;break;case 'scale':scale=c.value;fit();break;case 'view':configurePerformance(c.performance);lastMask=-100;if(framing!==c.framing&&currentFrame)frameTransition={from:{...currentFrame},start:time};framing=c.framing;cameraZoom=c.zoom;setOrbitAngles(c.yaw??0,c.pitch??0);maskEnabled=c.mask;desktopStage=!!c.stage;setWalkMode(!!c.walk_mode&&desktopStage);anchorX=c.anchor_x??innerWidth/2;anchorY=c.anchor_y??innerHeight/2;avatarHeight=c.avatar_height??innerHeight;fit();break;case 'idle':idleMode=c.mode;idleURL=c.url;idleStrength=c.strength??1;prepareIdle();break;case 'idle_strength':idleStrength=c.value;break;case 'auto':auto=c.value;if(!auto)expr('blink',expression.blink||0);break;case 'mouth':mouthTarget=c.value;lastAudio=time;break;default:throw Error('unknown command');}return true;}
function tick(now=performance.now()){requestAnimationFrame(tick);if(metrics.enabled)metrics.ticks++;const dt=Math.min(clock.getDelta(),.05);time+=dt;if(vrm){if(idleAction){if(!action&&!walker&&!heldPose&&idleMode==="custom"&&auto){if(!idleAction.isRunning())idleAction.reset().play();}else if(idleAction.isRunning())idleAction.stop();}if(!walker&&!action&&heldPose){restorePose(heldPose);}else if(!walker&&!action&&!idleAction?.isRunning()){vrm.humanoid.resetNormalizedPose();const leftRest=armRestZ('left'),rightRest=armRestZ('right');bone('leftUpperArm',0,0,leftRest);bone('rightUpperArm',0,0,rightRest);const idleTarget=auto&&idleMode==='natural'?1:0;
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
if(action&&!action.isRunning()&&!poseTransition){
    commitMotionPosition();const finalPose=capturePose(vrm.humanoid);
    releaseAction(action);action=null;motionExpressions.clear();restorePose(finalPose);
    poseTransition=null;holdBodyPose(finalPose);finishMotion();
}
if(walker){try{if(walker.update(dt)){endWalk();}}catch(e){console.warn('walk update:',e);endWalk();}}
// Apply explicit head direction after animations, so VRMA/idle cannot reset it.
// Keep other bones, blink, facial expressions and lip sync independent.
if(gazeHeld&&!walker){const head=vrm.humanoid.getNormalizedBoneNode('head');if(head){const f=1-Math.exp(-dt*12);for(let i=0;i<2;i++)gazeCurrent[i]+=(gaze[i]-gazeCurrent[i])*f;head.rotation.set(THREE.MathUtils.degToRad(gazeCurrent[1]),THREE.MathUtils.degToRad(gazeCurrent[0]),0,'YXZ');}}if(time>blinkAt){blinkStart=time;blinkAt=time+3+Math.random()*4;}for(const [n,v] of Object.entries(expression))if(!animatedExpression(n))expr(n,v);updateEmotion();if(auto)expr('blink',Math.max(expression.blink||0,Math.max(0,1-Math.abs((time-blinkStart)-.09)/.09)));if(time-lastAudio>.15)mouthTarget=0;mouth+=(mouthTarget-mouth)*Math.min(1,dt*18);expr('aa',Math.max(expression.aa||0,mouth));let restorePhysics=null;try{restorePhysics=touchPhysics.update(vrm,camera,hoverPoint,!walker&&!action&&!poseTransition&&dragPointer===null&&!msg.textContent,dt,performance.now(),innerWidth,innerHeight,bodyHover);}catch(e){console.warn('touch physics:',e);statusHUD.message('マウス接触反応（揺れ）エラー（設定を切り替えて再試行）',3,'normal');}try{vrm.update(dt);}finally{restorePhysics?.();}const swayEnabled=!walkMode&&!walker&&!action&&!poseTransition&&dragPointer===null;const nextSway=walkMode?0:advanceSway(cameraSway,time,dt,swayEnabled);const settled=!swayEnabled&&Math.abs(nextSway)<.001?0:nextSway;const followed=syncCameraFollow();if(followed||frameTransition||settled!==cameraSway||settled!==0){cameraSway=settled;fit();}}
// Keep VRM, animation, physics and audio timing at the original simulation rate.
const active=!!(walker||action||poseTransition||frameTransition||dragPointer!==null||hoverPoint||touchPhysics.active||emotionTransition||idleAction?.isRunning()||mouthTarget>.005||mouth>.005);
if(!framePacer.due(now,active?activeFPS:idleFPS))return;
const renderStart=metrics.enabled?performance.now():0;
if(desktopStage&&!walkMode&&framing!=="full"){
    // Retain the requested waist/chest crop, but never crop the sides or top at the old window boundary.
    renderer.setScissorTest(false);renderer.clear();
    const bottom=Math.max(0,Math.min(innerHeight,Math.round(innerHeight-anchorY-avatarHeight/2)));
    renderer.setScissor(0,bottom,innerWidth,innerHeight-bottom);renderer.setScissorTest(true);
    renderer.render(scene,camera);renderer.setScissorTest(false);
}else renderer.render(scene,camera);
if(metrics.enabled){metrics.frames++;metrics.render+=performance.now()-renderStart;}
let statusAnchor=null;
const head=vrm?.humanoid.getRawBoneNode('head');
if(head&&!msg.textContent){
    head.getWorldPosition(headPoint);headBase.copy(headPoint).project(camera);headPoint.y+=headTopOffset;
    headPoint.project(camera);
    if(headPoint.z>=-1&&headPoint.z<=1)statusAnchor={x:(headPoint.x+1)*innerWidth/2,y:(1-headPoint.y)*innerHeight/2,headPixels:Math.abs(headBase.y-headPoint.y)*innerHeight/2};
}
bodyHover=!!(hoverPoint&&maskRows&&maskRows.rects.some(([x,y,w,h])=>{const px=hoverPoint.x*maskRows.w/innerWidth,py=hoverPoint.y*maskRows.h/innerHeight;return px>=x&&px<x+w&&py>=y&&py<y+h;}));
const touchNow=performance.now();
const cursor=contactCursor(bodyHover,dragPointer!==null&&dragButton===0&&!floorClick,!!(walkMode&&hoverPoint&&!bodyHover&&floorHit(hoverPoint.x,hoverPoint.y)));
if(canvas.style.cursor!==cursor)canvas.style.cursor=cursor;
if(!touchEnabled||!bodyHover||!vrm||msg.textContent){touchDwell.reset();}
else if(touchNow-lastTouchCheck>=100){lastTouchCheck=touchNow;
    // Do not change the latched body part while animated/dragging.
    const eligible=touchAvailable&&!walker&&!action&&!poseTransition&&dragPointer===null;
    const region=(walker||action||poseTransition||dragPointer!==null)?touchDwell.region:bodyRegion(vrm,camera,hoverPoint.x,hoverPoint.y,innerWidth,innerHeight);
    const fired=touchDwell.update(region,touchNow,eligible);if(fired)bridge?.bodyTouch(fired);
}
statusHUD.hover(bodyHover?receiveText.textContent:'');statusHUD.update(statusAnchor,framePacer.delta);
if(bodyHover||[earButton,chatButton,cameraButton,boardButton,cancelButton,folderButton].some(b=>b.matches(':hover')))controlsUntil=performance.now()+1000;
const controlsVisible=!!statusAnchor&&performance.now()<controlsUntil;
receiveHUD.classList.toggle('controls-visible',controlsVisible);
receiveHUD.classList.toggle('visible',!!statusAnchor&&(controlsVisible||!taskButton.hidden));
if(receiveHUD.classList.contains('visible')){
const rootScreen=horizontalAvatarPosition().project(camera);
const rootZero=hudReference.clone().project(camera);
const hudDx=(rootScreen.x-rootZero.x)*innerWidth/2,hudDy=(rootZero.y-rootScreen.y)*innerHeight/2;
const receiveHalf=Math.min(innerWidth/2,receiveHUD.offsetWidth/2+4);
receiveHUD.style.left=`${Math.max(receiveHalf,Math.min(innerWidth-receiveHalf,desktopStage?anchorX+hudDx:innerWidth/2))}px`;
receiveHUD.style.top=`${Math.max(20,Math.min(innerHeight-6,desktopStage?anchorY+avatarHeight/2-8+hudDy:innerHeight-8))}px`;
}
const maskStart=metrics.enabled?performance.now():0;
if(updateMask()&&metrics.enabled){metrics.masks++;metrics.mask+=performance.now()-maskStart;}
const sample=metrics.sample(now);if(sample)report({event:'performance',...sample});
}
const maskCanvas=document.createElement('canvas');
const maskContext=maskCanvas.getContext('2d',{willReadFrequently:true});
let stageMaskTarget=null,stagePixels=null;
function stageMaskPixels(w,h){
    if(!stageMaskTarget)stageMaskTarget=new THREE.WebGLRenderTarget(w,h,{depthBuffer:true,stencilBuffer:false});
    if(stageMaskTarget.width!==w||stageMaskTarget.height!==h)stageMaskTarget.setSize(w,h);
    if(!stagePixels||stagePixels.length!==w*h*4)stagePixels=new Uint8Array(w*h*4);
    const pixels=stagePixels,target=stageMaskTarget;const gridWas=walkGrid.visible,markWas=destination.visible;walkGrid.visible=false;destination.visible=false;
    const bottom=walkMode||framing==='full'?0:Math.max(0,Math.min(h,Math.floor((innerHeight-anchorY-avatarHeight/2)*h/innerHeight)));
    try{
        target.scissorTest=false;renderer.setRenderTarget(target);
        // Full-height render already clears this target (WebGLRenderer.autoClear).
        // Cropped / empty targets still need a full clear to discard old pixels.
        if(bottom>0)renderer.clear();
        if(bottom<h){
            if(bottom>0){target.scissor.set(0,bottom,w,h-bottom);target.scissorTest=true;renderer.setRenderTarget(target);}
            renderer.render(scene,camera);
        }
        renderer.readRenderTargetPixels(target,0,0,w,h,pixels);
    }finally{walkGrid.visible=gridWas;destination.visible=markWas;renderer.setRenderTarget(null);renderer.setScissorTest(false);}
    return pixels;
}
function controlMasks(w,h){
    if(!receiveHUD.classList.contains('visible'))return [];
    return [earButton,chatButton,cameraButton,boardButton,cancelButton,folderButton,taskButton].filter(b=>!b.hidden&&(b===taskButton||receiveHUD.classList.contains('controls-visible'))).map(b=>buttonMaskRect(b.getBoundingClientRect(),innerWidth,innerHeight,w,h)).filter(Boolean);
}
function sendMask(payload){
    if(!maskEnabled)return;
    const raw=JSON.stringify(payload);if(metrics.enabled)metrics.bytes+=raw.length;
    bridge.mask(raw);
}
function updateMask(){
    if(!bridge||time-lastMask<.12||dragPointer!==null)return false;
    lastMask=time;
    if(!vrm||msg.textContent){maskRows=null;sendMask(desktopStage?{width:1,height:1,rects:[]}:{full:true});return true;}
    const w=Math.min(desktopStage?256:112,Math.max(1,Math.round(innerWidth/6))),h=Math.min(desktopStage?256:160,Math.max(1,Math.round(innerHeight/6)));
    if(maskCanvas.width!==w||maskCanvas.height!==h){maskCanvas.width=w;maskCanvas.height=h;}
    try{
        let pixels;
        if(desktopStage)pixels=stageMaskPixels(w,h);
        else{maskContext.clearRect(0,0,w,h);maskContext.drawImage(renderer.domElement,0,0,w,h);pixels=maskContext.getImageData(0,0,w,h).data;}
        const body=maskRuns(w,h,(x,y)=>pixels[((desktopStage?h-1-y:y)*w+x)*4+3]>20,true);
        maskRows={w,h,rects:body};
        const rects=body.slice();
        if(walkMode){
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
    const gen=++idleGeneration,model=vrm;idleAction?.stop();idleAction=null;
    if(!vrm||idleMode!=="custom"||!idleURL)return;
    try{
        const loader=new GLTFLoader();loader.register(p=>new VRMAnimationLoaderPlugin(p));
        const g=await loader.loadAsync(idleURL);if(gen!==idleGeneration||model!==vrm)return;
        const a=g.userData.vrmAnimations?.[0];if(!a)throw Error('VRMA animation not found');
        idleAction=mixer.clipAction(createVRMAnimationClip(a,vrm));idleAction.setLoop(THREE.LoopRepeat,Infinity);
    }catch(e){console.warn('idle VRMA:',e);idleMode='natural';report({event:'idle_error',error:String(e)});}
}
const channelScript=document.createElement('script');channelScript.src='qrc:///qtwebchannel/qwebchannel.js';channelScript.onerror=()=>{msg.textContent='QWebChannel load failed';};channelScript.onload=()=>new QWebChannel(qt.webChannelTransport,ch=>{bridge=ch.objects.bridge;bridge.command.connect(async raw=>{const c=JSON.parse(raw);try{const ok=await command(c);if(c.id)report({event:'result',id:c.id,ok:ok!==false,...(ok&&typeof ok==='object'?ok:{})});}catch(e){if(c.op==='load')msg.textContent=String(e);report({event:'result',id:c.id,ok:false,error:String(e)});}});bridge.ready();});

document.head.appendChild(channelScript);

// Drag via QWebChannel instead of a native application-wide Qt event filter.
const canvas=renderer.domElement;
canvas.style.touchAction='none';
let floorClick=false;let dragPointer=null,dragButton=null,lastX=0,lastY=0,lastMiddleClick=0,middleTravel=0,leftTravel=0,leftBody=false;
canvas.tabIndex=0;
function saveOrbit(){bridge?.orbit(cameraYaw,cameraPitch);}
function resetOrbit(){setOrbitAngles(0,0);fit();saveOrbit();}
function dragMessage(phase,e){bridge?.drag(phase,Math.round(e.screenX),Math.round(e.screenY));}
canvas.addEventListener('pointermove',e=>{hoverPoint={x:e.clientX,y:e.clientY};});canvas.addEventListener('pointerleave',()=>{hoverPoint=null;touchDwell.reset();canvas.style.cursor='default';});window.addEventListener('blur',()=>{hoverPoint=null;touchDwell.reset();canvas.style.cursor='default';});
receiveHUD.addEventListener('pointermove',()=>{controlsUntil=performance.now()+1000;});
canvas.addEventListener('pointerdown',e=>{
    if(![0,1].includes(e.button)||!bridge||dragPointer!==null)return;
    touchDwell.update(touchDwell.region,performance.now(),false);touchPhysics.cancel();dragPointer=e.pointerId;
    canvas.setPointerCapture(e.pointerId);
    dragButton=e.button;lastX=e.screenX;lastY=e.screenY;middleTravel=0;leftTravel=0;
    if(dragButton===0){
        leftBody=!!(maskRows&&maskRows.rects.some(([x,y,w,h])=>{const px=e.clientX*maskRows.w/innerWidth,py=e.clientY*maskRows.h/innerHeight;return px>=x&&px<x+w&&py>=y&&py<y+h;}));
        floorClick=walkMode&&!leftBody;if(!floorClick)dragMessage('start',e);
    }
    e.preventDefault();
});
canvas.addEventListener('pointermove',e=>{
    if(e.pointerId!==dragPointer)return;
    if(!(e.buttons&(dragButton===1?4:1))){finishDrag(e);return;}
    if(dragButton===0){leftTravel+=Math.hypot(e.screenX-lastX,e.screenY-lastY);lastX=e.screenX;lastY=e.screenY;if(!floorClick)dragMessage('move',e);}
    else{middleTravel+=Math.hypot(e.screenX-lastX,e.screenY-lastY);setOrbitAngles(((cameraYaw-(e.screenX-lastX)*.4)%360+360)%360,THREE.MathUtils.clamp(cameraPitch+(e.screenY-lastY)*.4,-65,65));lastX=e.screenX;lastY=e.screenY;fit();}
});
function finishDrag(e){
    if(e.pointerId!==dragPointer)return;
    dragPointer=null;
    if(dragButton===0){
        if(floorClick){if(e.type==='pointerup'&&leftTravel<=5){const p=floorHit(e.clientX,e.clientY);if(p)startWalk(p);}floorClick=false;}else dragMessage('end',e);

    }else{
        if(e.type==='pointerup'&&middleTravel<=5){const now=performance.now();if(lastMiddleClick&&now-lastMiddleClick<350){resetOrbit();lastMiddleClick=0;}else{lastMiddleClick=now;saveOrbit();}}else{lastMiddleClick=0;saveOrbit();}
    }
    dragButton=null;
    if(canvas.hasPointerCapture(e.pointerId))canvas.releasePointerCapture(e.pointerId);
}
for(const event of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(event,finishDrag);
window.addEventListener('blur',()=>{
    if(dragPointer===null)return;
    const id=dragPointer;dragPointer=null;if(dragButton===0){if(!floorClick)bridge?.drag('end',0,0);floorClick=false;}else{lastMiddleClick=0;saveOrbit();}dragButton=null;
    if(canvas.hasPointerCapture(id))canvas.releasePointerCapture(id);
});

canvas.addEventListener('auxclick',e=>{if(e.button===1)e.preventDefault();});
canvas.addEventListener('wheel',e=>{if(!bridge)return;e.preventDefault();bridge.wheel(e.deltaY<0?1.1:1/1.1,e.ctrlKey,e.shiftKey);},{passive:false});
tick();
