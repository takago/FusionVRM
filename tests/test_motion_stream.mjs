import {test} from 'node:test';
import assert from 'node:assert/strict';
import {MotionBuffer} from '../renderer/motion_stream.js';
import {createVRMAnimationClip} from '@pixiv/three-vrm-animation';
import {AnimationMixer, Object3D, LoopOnce} from 'three';
const chunk=i=>({index:i,startFrame:i*2,
    hips:[0,1].map(j=>({t:(2*i+j)/20,p:[2*i+j,0,0]})),
    tracks:{hips:[0,1].map(j=>({r:[0,30*(2*i+j),0]}))}});
test('stream clips preserve world displacement and interpolate a one-frame seam',()=>{
    const b=new MotionBuffer('1');
    const hip=new Object3D();hip.name='Hips';
    const vrm={meta:{metaVersion:'1'},humanoid:{getNormalizedBoneNode:()=>hip,normalizedRestPose:{hips:{position:[0,.9,0]}}}};
    const mixer=new AnimationMixer(hip);
    function play(dt) {
        const clip=createVRMAnimationClip(b.queue.shift(),vrm);
        const action=mixer.clipAction(clip);
        action.setLoop(LoopOnce,1);action.clampWhenFinished=true;action.play();mixer.update(dt);
        const state=[hip.position.x,hip.quaternion.y];
        action.stop();mixer.uncacheClip(clip);return state;
    }
    b.append(chunk(0));assert.ok(Math.abs(play(.1)[0]-1)<1e-6);assert.equal(b.drained,false);
    b.append(chunk(1));b.ended=true;assert.equal(b.drained,false);
    const [x,y]=play(.025);
    assert.ok(Math.abs(x-1.5)<1e-5);assert.ok(Math.abs(y-Math.sin(Math.PI/8))<1e-5);
    assert.equal(b.drained,true);assert.throws(()=>b.append(chunk(2)));
});
test('reject duplicate, skipped, malformed and nonfinite frames',()=>{
    const b=new MotionBuffer('2');b.append(chunk(0));
    assert.throws(()=>b.append(chunk(0)));assert.throws(()=>b.append(chunk(2)));
    const bad=chunk(1);bad.tracks.hips[0].r[0]=NaN;assert.throws(()=>b.append(bad));
    assert.equal(b.queue.length,1);
});
