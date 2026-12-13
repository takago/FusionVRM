// Rotate camera position AND look target around a world-space pivot.
// This keeps the pivot at the same camera-space coordinates, unlike lookAt(pivot),
// which would recenter the avatar and erase its desktop displacement.
export function orbitPoint(point,pivot,radians){
    const x=point.x-pivot.x,z=point.z-pivot.z;
    const c=Math.cos(radians),s=Math.sin(radians);
    return {x:pivot.x+c*x+s*z,y:point.y,z:pivot.z-s*x+c*z};
}

// Camera basis with a world-up lookAt and no roll. Angles in radians.
function basis(yaw,pitch){
    const cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
    return [
        {x:cy,y:0,z:-sy},
        {x:-sy*sp,y:cp,z:-cy*sp},
        {x:sy*cp,y:sp,z:cy*cp}
    ];
}
const dot=(a,b)=>a.x*b.x+a.y*b.y+a.z*b.z;

// Change the viewing direction without translating the avatar in camera space.
// The offset is persistent between angle changes, NOT recomputed as the avatar
// walks: the camera remains stationary until the next orbit operation.
export function orbitOffset(target,offset,pivot,oldYaw,oldPitch,newYaw,newPitch){
    if(oldYaw===newYaw&&oldPitch===newPitch)return {...offset};
    const v={x:target.x+offset.x-pivot.x,y:target.y+offset.y-pivot.y,z:target.z+offset.z-pivot.z};
    const old=basis(oldYaw,oldPitch),next=basis(newYaw,newPitch);
    const coordinates=old.map(axis=>dot(v,axis));
    const result={x:pivot.x-target.x,y:pivot.y-target.y,z:pivot.z-target.z};
    for(let i=0;i<3;i++)for(const k of ['x','y','z'])result[k]+=coordinates[i]*next[i][k];
    return result;
}

// Compensate the optical magnification with a translation in the camera's
// image plane. Depth, view direction and portrait-lens distance stay fixed.
// The avatar pivot retains its pixel position even with an off-axis projection.
export function zoomTarget(target,pivot,yaw,pitch,oldZoom,newZoom){
    const result={...target};
    if(oldZoom===newZoom||!(oldZoom>0&&newZoom>0))return result;
    const v={x:pivot.x-target.x,y:pivot.y-target.y,z:pivot.z-target.z};
    const factor=1-oldZoom/newZoom;
    for(const axis of basis(yaw,pitch).slice(0,2)){
        const shift=dot(v,axis)*factor;
        for(const k of ['x','y','z'])result[k]+=axis[k]*shift;
    }
    return result;
}
