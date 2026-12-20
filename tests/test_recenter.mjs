import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {Vector3} from 'three';
import {HorizontalCameraFollow} from '../renderer/camera_follow.js';

const source=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const fn=name=>{
    const start=source.indexOf('function '+name+'(');
    assert.ok(start>=0, 'missing renderer function: '+name);
    const next=source.slice(start+1).search(/\n(?:async )?function /);
    assert.ok(next>=0, 'missing function boundary: '+name);
    return source.slice(start,start+1+next);
};
const view=source.slice(source.indexOf('case \'view\':'),source.indexOf("case 'idle':",source.indexOf('case \'view\':')));
const code=fn('stageRecenter')+'\n'+fn('horizontalAvatarPosition')+'\n'+fn('applyViewCommand')+'\nswitch(c.op){'+view+'}';
for(const walkMode of [false,true])for(const follow of [false,true]){
    test('center displaced avatar including VRMA hips, stage='+walkMode+', follow='+follow,()=>{
        const root=new Vector3(8,0,-4),hip=new Vector3(1,.9,2);
        const ctx={bridge:{stageAction:op=>assert.equal(op,"reset_projection")},c:{op:'view',walk_mode:walkMode,stage:true,anchor_x:640,anchor_y:360,recenter:true},
            walkMode,frontEnabled:false,autoOrbit:false,desktopPadDirty:true,configurePerformance(){},layoutDirectorFade(){},setWalkMode(){},interruptStroll(){},
            avatarRoot:{position:root},motionHipRest:new Vector3(0,.9,0),
            vrm:{humanoid:{getNormalizedBoneNode:()=>({position:hip})}},
            cameraOrbitOffset:new Vector3(20,1,30),stageTarget:new Vector3(20,1,30),
            stageFollowPos:new Vector3(),cameraFollow:new HorizontalCameraFollow(),
            desiredFrame:()=>({y:1}),center:new Vector3(),strollSchedule:{},innerHeight:720,
            fit(){ctx.cameraFollow.update(new Vector3(9,0,-2),ctx.cameraOrbitOffset,follow&&!walkMode);}};
        runInNewContext(code,ctx);
        assert.deepEqual([ctx.anchorX,ctx.anchorY],[640,360]);
        const target=walkMode?ctx.stageTarget:ctx.cameraOrbitOffset;
        assert.deepEqual(target.toArray(),[9,walkMode?1:0,-2]);
        assert.deepEqual(root.toArray(),[8,0,-4]);
        target.x+=4;
        ctx.c.recenter=false;
        runInNewContext(code,ctx);
        assert.equal(target.x,13);
        ctx.c.recenter=true;
        runInNewContext(code,ctx);
        assert.equal(target.x,9);
    });
}
