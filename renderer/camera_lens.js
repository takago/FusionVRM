// Perspective portrait camera. A composition (or zoom) changes the lens,
// not the orbit radius. Keep the previous focal-plane pixel scale, including
// the desktop's off-axis projection on a larger transparent canvas.
const radians=degrees=>degrees*Math.PI/180;
const degrees=radians=>radians*180/Math.PI;
const positive=(value,fallback)=>Number.isFinite(value)&&value>0?value:fallback;
export const PORTRAIT_FOV=20;
export const LEGACY_FOV=30;
const MARGIN=1.12;

export function framingDistance(height,scale=1,zoom=1){
    return positive(height,1.7)*MARGIN/(2*Math.tan(radians(LEGACY_FOV/2))*positive(scale,1)*positive(zoom,1));
}

// The signed offset is the subject's displacement from the look target
// toward the eye. Only a following camera should compensate for this:
// with follow disabled the subject is free to approach/leave a fixed camera.
export function perspectiveLens({fullHeight,height,scale=1,zoom=1,layoutFov=LEGACY_FOV,depthOffset=0}){
    const body=positive(fullHeight,1.7);
    const reference=body*MARGIN/(2*Math.tan(radians(PORTRAIT_FOV/2)));
    const minDepth=body*2;
    const distance=Math.max(reference,minDepth+(Number.isFinite(depthOffset)?depthOffset:0));
    const oldDistance=framingDistance(height,scale,zoom);
    const tangent=Math.tan(radians(layoutFov/2))*oldDistance/distance;
    return {distance,fov:degrees(2*Math.atan(tangent))};
}

export function subjectDepthOffset(target,subject,yaw,pitch){
    const cp=Math.cos(pitch);
    return (subject.x-target.x)*cp*Math.sin(yaw)+(subject.y-target.y)*Math.sin(pitch)+(subject.z-target.z)*cp*Math.cos(yaw);
}
