import {Euler, Quaternion, QuaternionKeyframeTrack, VectorKeyframeTrack, MathUtils} from 'three';
import {VRMAnimation} from '@pixiv/three-vrm-animation';

// ARDY emits absolute key times, local XYZ angles in degrees, and hip offsets
// from the same 0.9 m rest position used by the server's VRMA writer.
export class MotionBuffer {
    constructor(id) {
        this.id=id;
        this.queue=[];
        this.previous=null;
        this.ended=false;
        this.index=0;
        this.frames=0;
    }
    append(piece) {
        if(this.ended || piece.index!==this.index || piece.startFrame!==this.frames ||
           this.queue.length>=256 || !piece.hips?.length || this.frames+piece.hips.length>7200)
            throw Error('Invalid or excessive motion stream');
        const prev=this.previous;
        const origin=prev?.hips.at(-1).t ?? 0;
        const animation=new VRMAnimation();
        animation.restHipsPosition.set(0,.9,0);
        const times=[];
        const positions=[];
        function vector(key) {
            if(!Array.isArray(key)||key.length!==3||!key.every(n=>Number.isFinite(n)&&Math.abs(n)<1e5))
                throw Error('Invalid motion vector');
            return key;
        }
        // Prepend the last sample once, so the mixer interpolates across the seam.
        for(const key of prev?[prev.hips.at(-1),...piece.hips]:piece.hips) {
            if(!Number.isFinite(key.t)||key.t<0||key.t>3600||key.t-origin<=(times.at(-1)??-1))
                throw Error('Invalid motion timestamp');
            times.push(key.t-origin);
            const [x,y,z]=vector(key.p);
            positions.push(x,.9+y,z);
        }
        animation.duration=Math.max(.001,times.at(-1));
        animation.humanoidTracks.translation.set('hips',new VectorKeyframeTrack('hips.position',times,positions));
        const names=Object.keys(piece.tracks);
        if(!names.length||names.length>80||prev&&names.length!==Object.keys(prev.tracks).length)
            throw Error('Invalid motion skeleton');
        for(const bone of names) {
            const keys=piece.tracks[bone];
            if(!Array.isArray(keys)||keys.length!==piece.hips.length||prev&&!Object.hasOwn(prev.tracks,bone))
                throw Error('Inconsistent motion tracks');
            const values=[];
            for(const key of prev?[prev.tracks[bone].at(-1),...keys]:keys) {
                const [x,y,z]=vector(key.r).map(MathUtils.degToRad);
                values.push(...new Quaternion().setFromEuler(new Euler(x,y,z,'XYZ')).toArray());
            }
            animation.humanoidTracks.rotation.set(bone,new QuaternionKeyframeTrack(bone+'.quaternion',times,values));
        }
        this.previous=piece;
        this.index++;
        this.frames+=piece.hips.length;
        this.queue.push(animation);
    }
    get drained() {return this.ended && !this.queue.length;}
}
