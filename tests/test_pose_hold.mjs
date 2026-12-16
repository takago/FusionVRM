import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const hold=src.slice(src.indexOf('function holdBodyPose('),src.indexOf('function animatedExpression('));
const end=src.slice(src.indexOf('function endWalk('),src.indexOf('function startWalk('));
const final=src.slice(src.indexOf('if(action&&!action.isRunning()&&!poseTransition&&(!streamBuffer||streamBuffer.drained)){'),src.indexOf('if(walker){try{if(walker.update'));
const idle=src.slice(src.indexOf('if(idleAction){if(!action'),src.indexOf('// Blend against the freshly'));
function context(){let c={captureToken:null,streamBuffer:null,strolling:false,heldPose:null,idleBlend:1,vrm:{humanoid:{}},pose:27,restorePose(p){c.pose=p},capturePose(){return c.pose},destination:{visible:true},walkingReturn:true,motionNotify:true,report(){c.notified=true},walker:null,action:null,poseTransition:null,motionExpressions:new Set(['happy']),commitMotionPosition(){c.committed=true},releaseAction(){c.pose=0},finishMotion(){c.finished=true},mixer:{update(){}},dt:.016,idleAction:null};return c;}
test('walk captures pose before dispose without motion notification',()=>{const c=context();c.walker={dispose(){c.pose=0}};runInNewContext(hold+end+'endWalk(true)',c);assert.equal(c.heldPose,27);assert.equal(c.pose,27);assert.equal(c.walker,null);assert.equal(c.notified,undefined);});
test('VRMA final pose survives release and finishes without return-to-rest transition',()=>{const c=context();c.action={isRunning(){return false}};c.poseTransition=null;runInNewContext(hold+final,c);assert.equal(c.heldPose,27);assert.equal(c.pose,27);assert.equal(c.poseTransition,null);assert.equal(c.committed,true);assert.equal(c.finished,true);});
test('held pose survives repeated idle frames and suppresses custom idle',()=>{const c=context();c.heldPose=27;c.idleMode='custom';c.auto=true;c.idleAction={isRunning(){return false},reset(){throw Error('unexpected idle start')}};for(let i=0;i<20;i++){c.pose=0;runInNewContext(idle,c);assert.equal(c.pose,27);}});

test('short clip waits for active transition before holding pose',()=>{const c=context();c.action={isRunning(){return false}};c.poseTransition={};runInNewContext(hold+final,c);assert.equal(c.heldPose,null);assert.equal(c.finished,undefined);c.poseTransition=null;runInNewContext(hold+final,c);assert.equal(c.heldPose,27);});

for(const idleMode of ['natural','custom','off'])test(`stroll arrival retains moveTo pose with idle mode ${idleMode}`,()=>{
    const c=context();Object.assign(c,{strolling:true,idleMode,auto:true,time:4,stageSettings:{},horizontalAvatarPosition:()=>({x:2,z:1}),cameraFollow:{reset(){c.reset=true}},strollSchedule:{finish(){c.rest=true}},fit(){},walker:{dispose(){c.pose=0}}});
    runInNewContext(hold+end+'endWalk()',c);
    assert.equal(c.heldPose,27);assert.equal(c.pose,27);assert.equal(c.strolling,false);assert.ok(c.reset&&c.rest);
    for(let i=0;i<20;i++){c.pose=0;runInNewContext(idle,c);assert.equal(c.pose,27);}
});
test('underrun holds without committing the root until final and drain',()=>{
    const c=context();c.action={isRunning:()=>false};c.streamBuffer={drained:false};
    runInNewContext(hold+final,c);assert.equal(c.committed,undefined);assert.equal(c.finished,undefined);
    c.streamBuffer.drained=true;runInNewContext(hold+final,c);assert.equal(c.finished,true);
});

test('only a successful automatic arrival produces a remark',()=>{
    for(const [strolling,arrived,enabled,blocked] of [[true,true,true,false],[false,true,true,false],[true,false,true,false],[true,true,false,false],[true,true,true,true]]){
        const c=context();
        Object.assign(c,{strolling,arrived,time:4,stageSettings:{strollRemarks:enabled},strollBlocked:blocked,
            horizontalAvatarPosition:()=>({x:2,z:1}),cameraFollow:{reset(){}},strollSchedule:{finish(){}},
            fit(){},walker:{dispose(){}},lastRemark:'',strollRemark:()=> '異常なし！',statusHUD:{showRemark(){return true}}});
        runInNewContext(hold+end+'endWalk(arrived)',c);
        assert.equal(c.lastRemark,strolling&&arrived&&enabled&&!blocked?'異常なし！':'');
    }
});
