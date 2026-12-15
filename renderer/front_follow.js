import {Vector3} from 'three';
import {shortestAngle} from './stage_input.js';

// Chest plane in world space. Upper-arm origins are the shoulder joints,
// independent of elbow swings. The shoulder midpoint avoids head tracking.
export function chestHeading(humanoid) {
    const point = name => humanoid.getRawBoneNode(name)?.getWorldPosition(new Vector3());
    const base = point('spine') ?? point('hips');
    const left = point('leftUpperArm'), right = point('rightUpperArm');
    if (!base || !left || !right) return null;
    const up = new Vector3().lerpVectors(left, right, .5).sub(base).normalize();
    const across = right.sub(left).normalize();
    if (up.y < .65 || Math.hypot(across.x, across.z) < .75) return null;
    const normal = up.cross(across);
    if (Math.hypot(normal.x, normal.z) < .55) return null;
    return Math.atan2(normal.x, normal.z) * 180 / Math.PI;
}

export class FrontFollow {
    constructor() { this.reset(); }
    reset() {
        this.anchor = null;
        this.age = this.speed = this.direction = 0;
    }
    // All angles in degrees. Return a yaw increment, never a replacement pose.
    step(yaw, heading, dt) {
        if (!Number.isFinite(heading) || !(dt > 0) || dt > .2) {
            this.reset();
            return 0;
        }
        if (this.anchor === null || Math.abs(shortestAngle(this.anchor, heading)) > 32) {
            this.reset();
            this.anchor = this.target = heading;
            return 0;
        }
        this.age += dt;
        this.target += shortestAngle(this.target, heading) * (1 - Math.exp(-dt / .65));
        if (this.age < 1.25) return 0;
        // Refresh the stability reference, without tracking a turn frame by frame.
        this.anchor += shortestAngle(this.anchor, this.target) * (1 - Math.exp(-dt / 1.5));
        let error = shortestAngle(yaw, this.target);
        // Keep the chosen direction when a dancer sways across the rear seam.
        if (Math.abs(error) > 155 && this.direction && Math.sign(error) !== this.direction)
            error += this.direction * 360;
        if (!this.direction && Math.abs(error) > 12) this.direction = Math.sign(error);
        if (this.direction && error * this.direction <= 3) {
            this.direction = this.speed = 0;
            return 0;
        }
        if (!this.direction) return 0;
        const distance = Math.abs(error) - 3;
        const desired = Math.min(10, distance * .85);
        this.speed += Math.max(-18 * dt, Math.min(12 * dt, desired - this.speed));
        if (distance < .3) {
            this.direction = this.speed = 0;
            return 0;
        }
        return this.direction * Math.min(distance, this.speed * dt);
    }
}
