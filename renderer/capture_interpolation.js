// Live capture only. Interpolate normalized, rest-relative LOCAL transforms.
// No Euler angles, world positions, extrapolation or unbounded pose queue.
import {capturePose, restorePose} from './pose_transition.js';
import {CaptureRootMotion} from './capture_root_motion.js';

const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
const copyPose = pose => pose.map(({node, position, quaternion}) => ({
    node, position: position.clone(), quaternion: quaternion.clone(),
}));
const validVector = (v, n) => Array.isArray(v) && v.length === n && v.every(Number.isFinite);

export class CaptureInterpolation {
    constructor() { this.reset(); }
    reset() {
        this.base = this.from = this.target = this.output = null;
        this.lastAt = null; this.lastFrame = null; this.lastSwitches = null;
        this.interval = 80; this.start = 0; this.duration = 0;
        this.horizontal = new CaptureRootMotion();
    }
    // `now` is monotonic milliseconds on the renderer clock. Frame IDs identify
    // repeated HTTP polls; they are NOT assumed to be time in milliseconds.
    receive(humanoid, rotations, root, rest, now, {enabled = true, frame, switches, rootMotion = false, rootScale = 1, blendFirst = false} = {}) {
        const frameId = Number.isSafeInteger(frame) && frame >= 0 ? frame : null;
        const person = Number.isSafeInteger(switches) && switches >= 0 ? switches : null;
        const switched = person !== null && this.lastSwitches !== null && person !== this.lastSwitches;
        if (!switched && frameId !== null && this.lastFrame !== null && frameId <= this.lastFrame) return false;
        if (!this.base) this.base = capturePose(humanoid);
        const target = copyPose(this.target && !switched ? this.target : this.base);
        const byNode = new Map(target.map(p => [p.node, p]));
        let valid = false;
        for (const [name, q] of Object.entries(rotations)) {
            if (!validVector(q, 4)) continue;
            const length = Math.hypot(...q);
            if (!Number.isFinite(length) || length < 1e-5) continue;
            const bone = byNode.get(humanoid.getNormalizedBoneNode(name));
            if (!bone) continue;
            bone.quaternion.fromArray(q.map(v => v / length)).normalize();
            valid = true;
        }
        if (!valid) return false;
        const hips = byNode.get(humanoid.getNormalizedBoneNode('hips'));
        if (hips && rest && validVector(root, 3)) {
            const x = rest.x;
            const y = rest.y + (root[1]-.95)*rest.y/.95;
            const z = rest.z;
            if ([x,y,z].every(Number.isFinite)) hips.position.set(x,y,z);
        }
        // Preserve the displayed pose when a new target arrives early. On a
        // person switch, do not blend two different people. Do not extrapolate.
        const first = !this.target;
        const elapsed = this.lastAt === null ? 80 : now-this.lastAt;
        this.interval = first || switched || elapsed > 500 ? 80 :
            .7*this.interval + .3*clamp(elapsed,30,150);
        const snap = (first && !blendFirst) || switched || !enabled;
        // Rebase on a long outage even if the server did not report a person switch.
        // Start movement from the last displayed position, never an unseen target.
        if (!first) this.sample(now);
        if (rootMotion) this.horizontal.receive(root,rest?.y,rootScale,elapsed,first||switched||elapsed>500);
        else this.horizontal.reset();
        if (snap) this.horizontal.sample(1);
        this.from = snap ? copyPose(target) : copyPose(first ? this.base : this.output);
        this.target = target;
        this.output = copyPose(this.from);
        this.start = now;
        this.duration = snap ? 0 : clamp(this.interval,30,150);
        this.lastAt = now;
        if (frameId !== null) this.lastFrame = frameId;
        if (person !== null) this.lastSwitches = person;
        return true;
    }
    sample(now) {
        if (!this.target) return null;
        if (!this.duration) return this.output;
        const t = clamp((now-this.start)/this.duration,0,1);
        this.horizontal.sample(t);
        for (let i=0; i<this.output.length; i++) {
            const out = this.output[i], from = this.from[i], target = this.target[i];
            out.position.copy(from.position).lerp(target.position,t);
            // Three.js Quaternion.slerp selects the shortest rotation path,
            // including q/-q equivalence. Normalize for numerical stability.
            out.quaternion.copy(from.quaternion).slerp(target.quaternion,t).normalize();
        }
        if (t === 1) this.duration = 0;
        return this.output;
    }
    apply(now) { const pose = this.sample(now); if (pose) restorePose(pose); return pose; }
    active(now) { return !!this.target && this.duration > 0 && now < this.start+this.duration; }
}
