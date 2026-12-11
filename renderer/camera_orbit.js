// Rotate camera position AND look target around a world-space pivot.
// This keeps the pivot at the same camera-space coordinates, unlike lookAt(pivot),
// which would recenter the avatar and erase its desktop displacement.
export function orbitPoint(point,pivot,radians){
    const x=point.x-pivot.x,z=point.z-pivot.z;
    const c=Math.cos(radians),s=Math.sin(radians);
    return {x:pivot.x+c*x+s*z,y:point.y,z:pivot.z-s*x+c*z};
}
