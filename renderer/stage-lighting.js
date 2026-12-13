// World-space light direction, independent of the camera's vertical angle.
export const LIGHT_MODES = ['camera', 'fixed', 'overhead'];
export function lightDirection(mode, azimuth=35, elevation=60, view=null, right=null) {
    if (mode === 'overhead') return {x:0,y:1,z:0};
    const a=azimuth*Math.PI/180, e=elevation*Math.PI/180;
    let x=Math.sin(a), z=Math.cos(a);
    if (mode === 'camera' && view) {
        // Camera forward points toward the subject; the light comes from the opposite side.
        let hx=-view.x, hz=-view.z, length=Math.hypot(hx,hz);
        // At a pole use the camera's screen-right axis to recover its horizontal bearing.
        if (length<1e-6 && right) {hx=-right.z;hz=right.x;length=Math.hypot(hx,hz);}
        if (Number.isFinite(length)&&length>=1e-6) {x=hx/length;z=hz/length;}
    }
    return {x:x*Math.cos(e),y:Math.sin(e),z:z*Math.cos(e)};
}
