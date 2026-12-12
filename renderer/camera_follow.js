import {orbitPoint} from './camera_orbit.js';

// Horizontal root tracking, independent of the renderer and the VRM skeleton.
// All positions are world-space metres; the vertical coordinate is never changed.
export class HorizontalCameraFollow {
    constructor(){this.reset();}
    reset(position={x:0,z:0}){this.x=position.x;this.z=position.z;}
    update(position,offset,following){
        const dx=position.x-this.x,dz=position.z-this.z;
        this.reset(position);
        if(!following||(!dx&&!dz))return false;
        offset.x+=dx;offset.z+=dz;
        return true;
    }
    // New walking origin = currently displayed effective root, not the old
    // desktop anchor. Translate both the model and camera by the same amount.
    // An in-progress hip translation stays on the skeleton until normal commit.
    rebase(root,position,offset){
        const {x,z}=position;
        root.x-=x;root.z-=z;
        offset.x-=x;offset.z-=z;
        this.reset();
    }
}

// Fold a visual orbit into the camera's persistent offset (or undo it).
// Its yaw is transferred separately, preserving the actual eye and look target.
export function transferSwayOffset(target,offset,pivot,radians){
    const look=orbitPoint({x:target.x+offset.x,y:target.y+offset.y,z:target.z+offset.z},pivot,radians);
    return {x:look.x-target.x,y:look.y-target.y,z:look.z-target.z};
}
