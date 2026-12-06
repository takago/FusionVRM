// Capture normalized bone transforms, not the raw/skinned skeleton.
export const RETURN_SECONDS = 0.8;
export function capturePose(humanoid) {
    const names = new Set([...Object.keys(humanoid.humanBones || {}), ...Object.keys(humanoid.getNormalizedPose())]);
    return [...names].map(name => humanoid.getNormalizedBoneNode(name)).filter(Boolean)
        .map(node => ({node, position: node.position.clone(), quaternion: node.quaternion.clone()}));
}
export function restorePose(pose) {
    for (const {node, position, quaternion} of pose) {
        node.position.copy(position);
        node.quaternion.copy(quaternion);
    }
}
export function blendPose(pose, progress) {
    const t = Math.max(0, Math.min(1, progress));
    const weight = t*t*(3-2*t); // smoothstep, zero slope at both ends
    for (const {node, position, quaternion} of pose) {
        node.position.lerp(position, 1-weight);
        node.quaternion.slerp(quaternion, 1-weight);
    }
    return t >= 1;
}
