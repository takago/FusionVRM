// Virtual click destinations in the fixed walking-session frame. The initial
// rig forward can be +Z, -Z or another horizontal direction. No camera state.
const wrap=a=>Math.atan2(Math.sin(a),Math.cos(a));
export function stickDirection(rest,heading,stick){
    // Positive engine heading turns left. Positive stick X means body-right.
    const angle=heading-Math.atan2(stick.x,stick.y),c=Math.cos(angle),s=Math.sin(angle);
    return {x:rest.x*c+rest.z*s,z:rest.z*c-rest.x*s};
}
export function createStickTarget(rest){
    let angle=null,direction=null,origin=null,goal=null,lastRun=false,lastMagnitude=0,lookahead=0;
    return {
        reset(){angle=null;direction=null;origin=null;goal=null;},
        next(position,heading,stick,run,arrived=false){
            const a=Math.atan2(stick.x,stick.y),m=stick.magnitude;
            // A held direction is relative to the character when selected, not
            // to its changing yaw each frame (which would cause endless turns).
            const changed=angle===null||Math.abs(wrap(a-angle))>=Math.PI/12;
            if(changed){angle=a;direction=stickDirection(rest,heading,stick);}
            const progress=origin?(position.x-origin.x)*direction.x+(position.z-origin.z)*direction.z:0;
            const speedChanged=run!==lastRun||Math.abs(m-lastMagnitude)>=.10;
            if(!goal||changed||speedChanged||arrived||progress>=Math.max(.07,lookahead*.25)){
                // Shorter virtual destinations let moveTo's own approach/braking
                // controller slow down for small inputs, without overriding gait.
                const v=m*(run?3:1.4);
                lookahead=.20+.40*v+v*v/5;
                origin={x:position.x,z:position.z};
                goal={x:origin.x+direction.x*lookahead,z:origin.z+direction.z*lookahead};
                lastRun=run;lastMagnitude=m;
                return goal;
            }
            return null;
        }
    };
}
