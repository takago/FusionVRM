import {Vector3, Quaternion, MathUtils} from 'three';
import {VRMFirstPerson} from '@pixiv/three-vrm';
import {chestHeading} from './front_follow.js';
import {shortestAngle} from './stage_input.js';

const {clamp, degToRad, radToDeg} = MathUtils;
const up = new Vector3(0, 1, 0);
const moving = new Set(['fps','tps','orbit','live']);
export const automaticMode = mode => moving.has(mode) || mode === 'track';

// All automatic shots are applied after composing the normal view. No animation,
// avatar transforms or saved orbit controls are changed by these shots.
export class CameraDirector {
    constructor() {
        this.mode = 'free';
        this.reset();
    }
    reset() {
        this.elapsed = this.lookX = this.lookY = 0;
        this.fov = 74;
        this.heading = this.eye = null;
        this.pitch = 0;
    }
    bind(vrm, height) {
        this.vrm = vrm;
        this.height = height;
        const bone = name => vrm.humanoid.getRawBoneNode(name);
        this.head = bone('head');
        this.left = bone('leftEye');
        this.right = bone('rightEye');
        // Calibrate in the loaded rest pose, including the VRM0 scene correction.
        this.inverseRest = this.head?.getWorldQuaternion(new Quaternion()).invert();
        this.layers = null;
        this.reset();
    }
    get dynamic() { return moving.has(this.mode); }
    get first() { return this.mode === 'fps'; }
    select(mode, camera) {
        if (mode !== this.mode) this.reset();
        if (mode === 'fps' && this.vrm && !this.layers) {
            if (!this.head) throw Error('頭ボーンがありません');
            let fp = this.vrm.firstPerson;
            if (!fp) {
                const meshes = [];
                this.vrm.scene.traverse(node => { if (node.isMesh) meshes.push(node); });
                fp = new VRMFirstPerson(this.vrm.humanoid, [{type:'auto', meshes}]);
            }
            fp.setup();
            // First-person setup may create additional skinned meshes. Their
            // rest-pose bounds are not reliable for arbitrary generated poses.
            this.vrm.scene.traverse(node => {if(node.isSkinnedMesh)node.frustumCulled=false;});
            this.layers = fp;
        }
        this.mode = mode;
        camera.layers.set(0);
        if (this.layers) camera.layers.enable(this.first ?
            this.layers.firstPersonOnlyLayer : this.layers.thirdPersonOnlyLayer);
    }
    look(dx, dy, zoom=0) {
        this.lookX = clamp(this.lookX + dx, -110, 110);
        this.lookY = clamp(this.lookY + dy, -70, 70);
        this.fov = clamp(this.fov - zoom, 45, 100);
    }
    firstPerson(camera, dt, width, height, viewport) {
        const q = this.head.getWorldQuaternion(new Quaternion()).multiply(this.inverseRest);
        const forward = new Vector3(0,0,1).applyQuaternion(q);
        const valid = new Vector3(0,1,0).applyQuaternion(q).y > .35;
        const heading = radToDeg(Math.atan2(forward.x,forward.z));
        const pitch = clamp(radToDeg(Math.asin(clamp(forward.y,-1,1))), -55, 55);
        if (this.heading === null) this.heading = valid ? heading : 0;
        if (valid) {
            this.heading += clamp(shortestAngle(this.heading,heading)*(1-Math.exp(-10*dt)), -140*dt,140*dt);
            this.pitch += (pitch-this.pitch)*(1-Math.exp(-8*dt));
        }
        const yaw = degToRad(this.heading+this.lookX);
        const elevation = degToRad(clamp(this.pitch+this.lookY,-80,80));
        const direction = new Vector3(Math.sin(yaw)*Math.cos(elevation),Math.sin(elevation),Math.cos(yaw)*Math.cos(elevation));
        const origin = this.left && this.right ?
            this.left.getWorldPosition(new Vector3()).lerp(this.right.getWorldPosition(new Vector3()),.5) :
            this.head.getWorldPosition(new Vector3()).add(new Vector3(0,.045,.05).applyQuaternion(q).multiplyScalar(this.height));
        if (!this.eye || this.eye.distanceTo(origin) > this.height*.3) this.eye = origin;
        else this.eye.lerp(origin, 1-Math.exp(-26*dt));
        camera.position.copy(this.eye).addScaledVector(direction,this.height*.022);
        camera.lookAt(camera.position.clone().add(direction));
        const v = viewport ?? {x:0,y:0,width,height};
        camera.fov = radToDeg(2*Math.atan(Math.tan(degToRad(this.fov/2))*height/Math.max(1,v.height)));
        camera.setViewOffset(width,height,(width-v.width)/2-v.x,(height-v.height)/2-v.y,width,height);
        camera.updateMatrixWorld(true);
    }
    external(camera, dt, pivot, yaw) {
        this.elapsed += dt;
        const facing = chestHeading(this.vrm.humanoid);
        if (this.heading === null) this.heading = facing ?? yaw;
        if (Number.isFinite(facing)) {
            const error = shortestAngle(this.heading,facing);
            this.heading += clamp(error*(1-Math.exp(-3*dt)), -65*dt,65*dt);
        }
        let target = this.heading+180, distance = 1, lift = 0;
        if (this.mode === 'orbit') target = yaw+this.elapsed*6;
        if (this.mode === 'live') {
            // Continuous 32 s camera move. Independent of music and playback.
            const phase = this.elapsed*Math.PI/16;
            target = this.heading + 48*Math.sin(phase);
            distance = 1 + .16*(1-Math.cos(phase*2));
            lift = .09*this.height*Math.sin(phase*2);
        }
        const angle = degToRad(target-yaw);
        const look = camera.getWorldDirection(new Vector3()).applyAxisAngle(up,angle);
        camera.position.sub(pivot).applyAxisAngle(up,angle).multiplyScalar(distance).add(pivot);
        camera.position.y += lift;
        camera.lookAt(camera.position.clone().addScaledVector(look,camera.position.distanceTo(pivot)).addScaledVector(up,-lift));
        camera.updateMatrixWorld(true);
    }
}
