// Single-frame observations. World Y measures height. Anatomical sides come
// from VRM bone names, never the viewer's left/right or a camera projection.
import {Vector3, MathUtils} from 'three';

const sides = [['left','左'], ['right','右']];
const round = Math.round;
const valid = v => v && v.toArray().every(Number.isFinite);
const lengthOK = v => valid(v) && v.lengthSq() > 1e-12;

function jointAngle(a,b,c) {
    if (![a,b,c].every(valid)) return null;
    const u=a.clone().sub(b), v=c.clone().sub(b);
    if (!lengthOK(u) || !lengthOK(v)) return null;
    return round(MathUtils.radToDeg(u.angleTo(v)));
}

function bend(angle) {
    if (angle>=165) return 'ほぼ伸びています';
    if (angle>=135) return '少し曲がっています';
    return angle>=75 ? '曲がっています' : '深く曲がっています';
}

function handLevel(y,head,shoulder,hips,tol) {
    if (y>head+tol) return '頭より上';
    if (y<head-tol && y<hips-tol && y<shoulder-tol) return '腰より下';
    if (Math.abs(y-head)<=tol) return '頭と同じ高さ';
    if (Math.abs(y-shoulder)<=tol) return '肩と同じ高さ';
    if (Math.abs(y-hips)<=tol) return '腰と同じ高さ';
    return y>shoulder ? '肩より上' : '肩より下';
}

export function snapshotPose(humanoid) {
    if (!humanoid) throw Error('モデル未ロード');
    const captured_at=new Date().toISOString();
    function point(name) {
        const v=humanoid.getRawBoneNode(name)?.getWorldPosition(new Vector3());
        return valid(v) ? v : null;
    }
    const hips=point('hips'), head=point('head');
    const top=point('neck') ?? head;
    if (!hips || !head || !top) throw Error('姿勢の基準ボーンが不足しています');
    const trunk=top.clone().sub(hips);
    if (!lengthOK(trunk)) throw Error('胴体の方向が不明です');
    const tilt=round(MathUtils.radToDeg(trunk.angleTo(new Vector3(0,1,0))));
    const tol=trunk.length()*.09;
    const result={captured_at,torso_tilt_deg:tilt};
    const phrases=[tilt<=10 ? '上体はほぼ垂直です' :
        Math.abs(tilt-90)<=10 ? '上体はほぼ水平です' : '上体は鉛直上向きから約'+tilt+'度傾いています'];
    const shoulders={left:point('leftUpperArm'),right:point('rightUpperArm')};
    const right=shoulders.left && shoulders.right && shoulders.right.clone().sub(shoulders.left);
    const forward=right && trunk.clone().cross(right);
    const oriented=lengthOK(forward) && forward.length()>trunk.length()*right.length()*.2;
    if (oriented) forward.normalize();
    const legs=[], thighs=[], feet={};
    for (const [side,label] of sides) {
        const shoulder=shoulders[side], elbow=point(side+'LowerArm'), hand=point(side+'Hand');
        const knee=point(side+'LowerLeg'), foot=point(side+'Foot'), hip=point(side+'UpperLeg');
        feet[side]=foot;
        const arm=jointAngle(shoulder,elbow,hand), leg=jointAngle(hip,knee,foot);
        const obs={elbow_deg:arm,knee_deg:leg,hand_height:null,hand_depth:null,hand_side:null};
        result[side]=obs;
        if (hip && knee) {
            const thigh=knee.clone().sub(hip);
            if (lengthOK(thigh)) {
                const angle=round(MathUtils.radToDeg(thigh.angleTo(new Vector3(0,-1,0))));
                obs.thigh_from_down_deg=angle;
                const direction=angle<=20?'ほぼ真下':angle<70?'斜め下':angle<=110?'ほぼ水平':angle<160?'斜め上':'ほぼ真上';
                thighs.push([label,direction]);
            }
        }
        if (hand && shoulder) {
            obs.hand_height=handLevel(hand.y,head.y,shoulder.y,hips.y,tol);
            if (oriented) {
                const depth=hand.clone().sub(shoulder).dot(forward);
                const margin=trunk.length()*.35;
                if (Math.abs(depth)>margin) obs.hand_depth=depth>0?'前方':'後方';
            }
            if (lengthOK(right)) {
                const lateral=hand.clone().sub(shoulder).dot(right)/right.length();
                if ((side==='right'?lateral:-lateral)>trunk.length()*.55) obs.hand_side='外側';
            }
            const where=[obs.hand_depth,obs.hand_side].filter(Boolean).join('かつ');
            phrases.push(label+'手は'+obs.hand_height+(where?'で，肩より'+where:'')+'にあります');
        }
        if (arm!==null) phrases.push(label+'肘は'+bend(arm));
        if (leg!==null) legs.push([label,bend(leg)]);
    }
    if (thighs.length===2 && thighs[0][1]===thighs[1][1]) phrases.push('両太ももは'+thighs[0][1]+'です');
    else for (const [label,direction] of thighs) phrases.push(label+'の太ももは'+direction+'です');
    if (legs.length===2 && legs[0][1]===legs[1][1]) phrases.push('両膝は'+legs[0][1]);
    else for (const [label,state] of legs) phrases.push(label+'膝は'+state);
    if (feet.left && feet.right) {
        const dy=feet.right.y-feet.left.y;
        result.higher_ankle=Math.abs(dy)<=tol ? 'level' : dy>0?'right':'left';
        if (result.higher_ankle!=='level') phrases.push((dy>0?'右':'左')+'足首のほうが高い位置にあります');
    }
    result.description=phrases.join('．')+'．';
    return result;
}
