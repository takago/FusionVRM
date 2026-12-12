// Canonical 20-channel VRMA body pose (quaternion xyzw, hip offset in metres).
export const POSE_BONES = Object.freeze([
  'hips', 'spine', 'chest', 'upperChest', 'neck', 'head',
  'leftShoulder', 'leftUpperArm', 'leftLowerArm', 'leftHand',
  'rightShoulder', 'rightUpperArm', 'rightLowerArm', 'rightHand',
  'leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'rightUpperLeg', 'rightLowerLeg', 'rightFoot',
]);
const vec = (v, n) => Array.isArray(v) && v.length === n && v.every(Number.isFinite);
export function validatePose(pose) {
  if (!pose || typeof pose !== 'object' || Array.isArray(pose) ||
      Object.keys(pose).length !== 2 || !vec(pose.hipsOffset, 3) ||
      pose.hipsOffset.some(x => Math.abs(x) > 10) || pose.hipsOffset[1] < -.9 || pose.hipsOffset[1] > 2) {
    throw new Error('姿勢には有効な hipsOffset（VRMA基準のxyz）と rotations が必要です');
  }
  const r = pose.rotations;
  if (!r || typeof r !== 'object' || Array.isArray(r) || Object.keys(r).length !== POSE_BONES.length) {
    throw new Error('rotationsには20個のボーンをすべて指定してください');
  }
  for (const name of POSE_BONES) {
    if (!Object.hasOwn(r, name) || !vec(r[name], 4) || Math.abs(Math.hypot(...r[name])-1) > .01 + 1e-12) {
      throw new Error(`${name} は単位クォータニオン [x,y,z,w] で指定してください`);
    }
  }
  return pose;
}

// three-vrm 3.x getNormalizedPose(): rest-relative local rotation/translation.
// External scene/root transforms are deliberately excluded. The caller must
// supply the normalized rest hip height, in the avatar's local units.
export function fromNormalizedPose(pose, restHipHeight) {
  if (!Number.isFinite(restHipHeight) || restHipHeight <= 0) throw new Error('restHipHeight must be positive');
  const rotations = Object.fromEntries(POSE_BONES.map(b => [b, Array.from(pose[b]?.rotation ?? [0,0,0,1])]));
  const hipsOffset = Array.from(pose.hips?.position ?? [0,0,0], x => x * .9/restHipHeight);
  return validatePose({ rotations, hipsOffset });
}

// The canonical hip offset uses a 0.9 m rest height; the torso vector is
// measured in world coordinates (independent of camera and character yaw).
export function classifyStanding(pose, hips, neck) {
  if (!vec(hips,3) || !vec(neck,3) || !vec(pose?.hipsOffset,3)) return null;
  const delta=neck.map((x,i)=>x-hips[i]);
  const length=Math.hypot(...delta);
  if (!Number.isFinite(length) || length<1e-6) return null;
  const torsoTiltDeg=Math.acos(Math.max(-1,Math.min(1,delta[1]/length)))*180/Math.PI;
  const hipHeightRatio=1+pose.hipsOffset[1]/.9;
  return {standing:hipHeightRatio>=.8-1e-9 && torsoTiltDeg<=30+1e-9,hipHeightRatio,torsoTiltDeg};
}
