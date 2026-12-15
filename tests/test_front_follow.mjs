import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Vector3, Euler} from 'three';
import {chestHeading, FrontFollow} from '../renderer/front_follow.js';
import {shortestAngle} from '../renderer/stage_input.js';

function heading(yaw, flip=0) {
    const rot = new Euler(flip*Math.PI/180, yaw*Math.PI/180, 0, 'YXZ');
    const bones = {spine:[0,0,0],leftUpperArm:[.2,.35,0],rightUpperArm:[-.2,.35,0]};
    return chestHeading({getRawBoneNode(name) {
        return bones[name] && {getWorldPosition:v=>v.set(...bones[name]).applyEuler(rot).add(new Vector3(3,1,-5))};
    }});
}
test('chest normal has the same yaw as the camera, including a pitched dancer',()=>{
    for(const yaw of [-175,-90,0,62,170])
        assert.ok(Math.abs(shortestAngle(yaw,heading(yaw,30)))<1e-6);
    for(const angle of [70,90,180,270]) assert.equal(heading(0,angle),null);
    assert.equal(chestHeading({getRawBoneNode:()=>null}),null);
});
test('a turn and backflip do not drag the camera around',()=>{
    const follow=new FrontFollow();
    for(let i=0;i<120;i++)assert.equal(follow.step(0,0,1/60),0);
    for(let i=0;i<120;i++)assert.equal(follow.step(0,heading(i*3),1/60),0);
    for(let i=0;i<120;i++)assert.equal(follow.step(0,heading(0,i*3),1/60),0);
    for(let i=0;i<60;i++)assert.equal(follow.step(0,90,1/60),0);
});
test('small rhythmic twists do not start an orbit',()=>{
    const follow = new FrontFollow();
    for(let i=0;i<1800;i++)assert.equal(follow.step(0,20*Math.sin(i/10),1/60),0);
});
test('gentle approach at different frame rates, pause while upside down',()=>{
    for(const fps of [20,30,60,120]){
        let yaw=0;
        const follow=new FrontFollow();
        for(let i=0;i<16*fps;i++){
            const d=follow.step(yaw,90,1/fps);
            assert.ok(d>=0 && d<=10/fps+1e-9);
            yaw+=d;
        }
        assert.ok(yaw>86 && yaw<=90);
        assert.equal(follow.step(yaw,null,1/fps),0);
        assert.equal(follow.step(yaw,-90,1/fps),0);
    }
});
test('shortest route across 180° and no reversal near a rear view',()=>{
    let yaw=165;
    const follow=new FrontFollow();
    for(let i=0;i<600;i++)yaw+=follow.step(yaw,-165,1/60);
    assert.ok(yaw>191 && yaw<196);
    follow.reset();yaw=0;
    for(let i=0;i<300;i++){
        const d=follow.step(yaw,i%2?179:-179,1/60);
        yaw+=d;
        assert.ok(d*yaw>=0);
    }
    assert.ok(Math.abs(yaw)>30);
});
