import test from 'node:test';
import assert from 'node:assert/strict';
import {perspectiveLens,framingDistance,subjectDepthOffset} from '../renderer/camera_lens.js';
import {stageProjection} from '../renderer/desktop_stage.js';
import {frameFor,interpolateFrame} from '../renderer/framing.js';
const tanHalf=fov=>Math.tan(fov*Math.PI/360);
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-9,`${a} != ${b}`);
const frames=['full','upper','bust','face'];

test('20 degree reference lens for full body at normal viewport and scale',()=>{
    const lens=perspectiveLens({fullHeight:1.7,height:1.7});
    close(lens.fov,20);assert.ok(lens.distance>5);
});
for(const height of [.5,1.7,2.3])test(`framing and zoom preserve focal-plane pixel scale at body height ${height}`,()=>{
    const reference=perspectiveLens({fullHeight:height,height});
    for(const mode of frames){
        const frame=frameFor(mode,0,height,height*.5,height*.72,height*.9);
        for(const zoom of [.5,1,2])for(const scale of [.5,1,2])for(const fov of [30,stageProjection(3840,1080,2900,620,680).fov]){
            const lens=perspectiveLens({fullHeight:height,height:frame.height,zoom,scale,layoutFov:fov});
            close(lens.distance,reference.distance);
            close(lens.distance*tanHalf(lens.fov),framingDistance(frame.height,scale,zoom)*tanHalf(fov));
            assert.ok(lens.fov>0&&lens.fov<180);
        }
    }
});
test('zoom and framing change the lens smoothly without dollying into the face',()=>{
    let prior=Infinity;
    for(let i=0;i<=100;i++){
        const frame=interpolateFrame({y:.85,height:1.7},{y:1.55,height:.3},i/100);
        const lens=perspectiveLens({fullHeight:1.7,height:frame.height,zoom:1+i/100});
        assert.ok(lens.distance>=5);assert.ok(lens.fov<=prior);prior=lens.fov;
    }
    assert.ok(prior<3);
});
test('tracking safety prevents a panned/orbited subject from approaching the camera plane',()=>{
    const target={x:0,y:1,z:0};
    for(const pitch of [-89.9,0,89.9].map(a=>a*Math.PI/180))for(const yaw of [0,1,Math.PI]){
        const dir={x:Math.cos(pitch)*Math.sin(yaw),y:Math.sin(pitch),z:Math.cos(pitch)*Math.cos(yaw)};
        const subject={x:target.x+dir.x*5,y:target.y+dir.y*5,z:target.z+dir.z*5};
        const offset=subjectDepthOffset(target,subject,yaw,pitch);
        close(offset,5);
        const lens=perspectiveLens({fullHeight:1.7,height:.3,zoom:2,depthOffset:offset});
        assert.ok(lens.distance-offset>=3.4-1e-9);
        close(lens.distance*tanHalf(lens.fov),framingDistance(.3,1,2)*tanHalf(30));
    }
});
test('close-up perspective near/far magnification ratio is reduced',()=>{
    const d0=framingDistance(.3,1,2),d1=perspectiveLens({fullHeight:1.7,height:.3,zoom:2}).distance;
    const ratio=d=>(d+.15)/(d-.15);
    assert.ok(ratio(d0)>2);assert.ok(ratio(d1)<1.07);
});
