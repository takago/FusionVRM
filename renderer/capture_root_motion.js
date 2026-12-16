// Horizontal live-capture displacement in normalized hips coordinates.
// Absolute input relative to an anchor prevents integration drift. Keep the
// currently displayed position on a tracking switch or long receive gap.
const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
export class CaptureRootMotion {
    constructor() { this.reset(); }
    reset() {
        this.anchor = null;
        this.anchorOffset = [0,0];
        this.from = [0,0]; this.target = [0,0]; this.output = [0,0];
    }
    receive(root, height, scale, elapsed, reanchor=false) {
        this.from = this.output.slice();
        if (reanchor) {
            this.anchor = null;
            this.target = this.output.slice();
        }
        if (!Array.isArray(root) || root.length!==3 || !root.every(Number.isFinite) ||
            !Number.isFinite(height) || height<=0) return;
        // Factor matches existing VRMA-normalized hips conversion.
        const factor = height/.95 * clamp(Number.isFinite(scale)?scale:1,.1,3);
        const raw = [root[0]*factor, root[2]*factor];
        if (!raw.every(Number.isFinite)) return;
        if (!this.anchor) {
            this.anchor = raw;
            this.anchorOffset = this.output.slice();
            this.target = this.output.slice();
            return;
        }
        const desired = raw.map((x,i)=>this.anchorOffset[i]+x-this.anchor[i]);
        const delta = desired.map((x,i)=>x-this.target[i]);
        const distance = Math.hypot(...delta);
        if (!Number.isFinite(distance) || distance < .02*factor) return;
        // Suppress sudden large estimates; rate-limit rather than integrate raw
        // camera velocity. Thresholds are heuristics, in source meters.
        const maxStep = 3*factor*clamp(elapsed/1000,.03,.15);
        const weight = Math.min(1,maxStep/distance);
        this.target = this.target.map((x,i)=>x+delta[i]*weight);
    }
    sample(t) {
        t=clamp(t,0,1);
        this.output = this.from.map((x,i)=>x+(this.target[i]-x)*t);
        return this.output;
    }
}

// Capture a FIXED basis at session start, matching the existing VRMA hips
// translation convention. Apply an absolute offset to the world group, not
// the hips bone: stopping, resetting the skeleton and camera follow then
// agree on the same position. The caller keeps hips X/Z at rest.
export function captureRootBasis(avatarRoot, hip, Vector3) {
    const origin = avatarRoot.position.clone();
    const parent = hip?.parent;
    const point = (x,z)=>new Vector3(x,0,z);
    const transform = (x,z)=>parent ? parent.localToWorld(point(x,z)) : point(x,z);
    const zero = transform(0,0), x=transform(1,0).sub(zero), z=transform(0,1).sub(zero);
    return {origin,x,z};
}
export function applyCaptureRoot(avatarRoot, basis, offset) {
    if (!basis) return;
    avatarRoot.position.set(basis.origin.x+basis.x.x*offset[0]+basis.z.x*offset[1],
        basis.origin.y,basis.origin.z+basis.x.z*offset[0]+basis.z.z*offset[1]);
}
