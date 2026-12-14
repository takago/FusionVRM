import test from 'node:test';
import assert from 'node:assert/strict';
import {Object3D} from 'three';
import {snapshotPose} from '../renderer/pose_snapshot.js';

function rig(){
    const root=new Object3D(),nodes={};
    const coords={hips:[0,1,0],neck:[0,1.5,0],head:[0,1.65,0],
        rightUpperArm:[-.2,1.45,0],rightLowerArm:[-.2,1.75,0],rightHand:[-.2,2,0],
        leftUpperArm:[.2,1.45,0],leftLowerArm:[.2,1.15,0],leftHand:[.2,1.15,.3],
        leftUpperLeg:[.1,1,0],leftLowerLeg:[.1,.55,0],leftFoot:[.1,.1,0],
        rightUpperLeg:[-.1,1,0],rightLowerLeg:[-.1,.55,0],rightFoot:[-.1,.1,0]};
    for(const [k,p] of Object.entries(coords)){
        const node=nodes[k]=new Object3D();node.position.set(...p);root.add(node);
    }
    return {root,nodes,getRawBoneNode:name=>nodes[name]};
}

test('single frame observes anatomical sides, angles and current raw bones',()=>{
    const h=rig(),pose=snapshotPose(h);
    assert.ok(Number.isFinite(Date.parse(pose.captured_at)));
    assert.equal(pose.right.hand_height,'頭より上');
    assert.equal(pose.left.hand_depth,'前方');
    assert.equal(pose.right.elbow_deg,180);assert.equal(pose.left.elbow_deg,90);
    assert.equal(pose.higher_ankle,'level');
    assert.match(pose.description,/右手は頭より上/);
    assert.doesNotMatch(pose.description,/振って|歩いて|走って/);
    h.nodes.rightHand.position.set(-.2,.9,0);
    h.nodes.rightFoot.position.set(-.1,.55,-.4);
    const next=snapshotPose(h);
    assert.equal(next.right.hand_height,'腰より下');
    assert.equal(next.right.knee_deg,90);
    assert.equal(next.higher_ankle,'right');
    assert.equal(pose.right.hand_height,'頭より上');
});
test('scale, position and yaw do not change anatomical labels',()=>{
    const h=rig();h.nodes.leftHand.position.set(.8,1.45,0);
    const {captured_at,...first}=snapshotPose(h);
    assert.equal(first.left.hand_side,'外側');
    h.root.rotation.y=2.3;h.root.position.set(-4,2,7);h.root.scale.setScalar(.53);
    const {captured_at:time,...second}=snapshotPose(h);assert.deepEqual(second,first);
});
test('horizontal torso and missing or degenerate data do not invent observations',()=>{
    const h=rig();h.root.rotation.x=Math.PI/2;
    delete h.nodes.neck;delete h.nodes.leftHand;
    h.nodes.rightFoot.position.copy(h.nodes.rightLowerLeg.position);
    const pose=snapshotPose(h);
    assert.equal(pose.torso_tilt_deg,90);assert.equal(pose.left.elbow_deg,null);
    assert.equal(pose.right.knee_deg,null);assert.doesNotMatch(pose.description,/左手|右膝|寝て/);
    assert.throws(()=>snapshotPose(null));h.nodes.head.position.y=NaN;
    assert.throws(()=>snapshotPose(h));
});
test('upright torso with horizontal thighs does not imply standing or sitting',()=>{
    const h=rig();
    for (const side of ['left','right']) {
        const knee=h.nodes[side+'LowerLeg'].position, foot=h.nodes[side+'Foot'].position;
        knee.set(knee.x,1,.45);foot.set(foot.x,.55,.45);
    }
    const p=snapshotPose(h);
    assert.equal(p.torso_tilt_deg,0);assert.equal(p.left.thigh_from_down_deg,90);
    assert.match(p.description,/両太ももはほぼ水平/);
    assert.doesNotMatch(p.description,/立って|座って/);
});
