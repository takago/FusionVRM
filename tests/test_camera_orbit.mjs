import test from 'node:test';
import assert from 'node:assert/strict';
import {orbitPoint,orbitOffset} from '../renderer/camera_orbit.js';
const sub=(a,b)=>({x:a.x-b.x,y:a.y-b.y,z:a.z-b.z});
const dot=(a,b)=>a.x*b.x+a.y*b.y+a.z*b.z;
const norm=a=>{const n=Math.sqrt(dot(a,a));return {x:a.x/n,y:a.y/n,z:a.z/n};};
const cross=(a,b)=>({x:a.y*b.z-a.z*b.y,y:a.z*b.x-a.x*b.z,z:a.x*b.y-a.y*b.x});
function view(p,eye,target){const f=norm(sub(target,eye)),r=norm(cross(f,{x:0,y:1,z:0})),u=cross(r,f),v=sub(p,eye);return [dot(v,r),dot(v,u),dot(v,f)];}
const close=(a,b)=>a.forEach((x,i)=>assert.ok(Math.abs(x-b[i])<1e-9,`${x} != ${b[i]}`));
test('avatar pivot stays at the same projected position and depth',()=>{
 for(const pivot of [{x:0,y:.8,z:0},{x:4,y:1.2,z:-3},{x:-3,y:0,z:2}]){
  for(const eye of [{x:0,y:1,z:5},{x:3,y:4,z:6}]){
   const target={x:0,y:.8,z:0};
   for(const angle of [-Math.PI/30,0,Math.PI/30]){
    const e=orbitPoint(eye,pivot,angle),t=orbitPoint(target,pivot,angle);
    close(view(pivot,e,t),view(pivot,eye,target));
    const origin={x:0,y:0,z:0};close(view(orbitPoint(origin,pivot,angle),e,t),view(origin,eye,target));
    close(view({...pivot,y:pivot.y+1},e,t),view({...pivot,y:pivot.y+1},eye,target));
   }
  }
 }
});
test('zero sway leaves the original camera unchanged',()=>{const p={x:3,y:4,z:5};assert.deepEqual(orbitPoint(p,{x:-2,y:0,z:3},0),p);});

// Model the exact camera constructed by fit(): perspective eye and target
// share the world-space offset; optional idle sway rotates both around pivot.
const add=(a,b)=>({x:a.x+b.x,y:a.y+b.y,z:a.z+b.z});
const zero={x:0,y:0,z:0},target={x:.07,y:.85,z:-.04};
function cameraPose(offset,yaw,pitch,pivot,sway=0,d=4){
    const look=add(target,offset);
    const eye=add(look,{x:d*Math.cos(pitch)*Math.sin(yaw),y:d*Math.sin(pitch),z:d*Math.cos(pitch)*Math.cos(yaw)});
    return {eye:orbitPoint(eye,pivot,sway),look:orbitPoint(look,pivot,sway)};
}
const project=(p,c)=>view(p,c.eye,c.look);
test('manual yaw and pitch preserve the displaced avatar pivot, including perspective depth',()=>{
    for(const pivot of [target,{x:1.8,y:1.25,z:-.7},{x:-2.2,y:.85,z:1.4}]){
        for(const [yaw,pitch] of [[0,0],[1.2,.31],[6.27,-.4]]){
            for(const [nextYaw,nextPitch] of [[Math.PI/2,0],[-.2,1.1],[.01,-1.1],[0,0]]){
                const offset={x:.3,y:-.13,z:.2};
                const next=orbitOffset(target,offset,pivot,yaw,pitch,nextYaw,nextPitch);
                const a=cameraPose(offset,yaw,pitch,pivot,.08),b=cameraPose(next,nextYaw,nextPitch,pivot,-.06);
                close(project(pivot,a),project(pivot,b));
                // Radius from the actual avatar pivot is unchanged as well.
                close([dot(sub(a.eye,pivot),sub(a.eye,pivot))],[dot(sub(b.eye,pivot),sub(b.eye,pivot))]);
            }
        }
    }
});
test('centered avatar needs no camera translation',()=>{
    const next=orbitOffset(target,zero,target,0,0,2,1);
    close(Object.values(next),[0,0,0]);
});
test('repeated orbit operations after walking preserve the new pivot, not the previous pivot',()=>{
    let offset=zero,yaw=0,pitch=0;
    for(const [pivot,newYaw,newPitch] of [
        [{x:2,y:.85,z:.3},1.5,.2],
        [{x:-1,y:.85,z:-2},3.1,-.6],
        [{x:-1,y:.85,z:-2},0,0],
    ]){
        const before=cameraPose(offset,yaw,pitch,pivot);
        offset=orbitOffset(target,offset,pivot,yaw,pitch,newYaw,newPitch);
        close(project(pivot,before),project(pivot,cameraPose(offset,newYaw,newPitch,pivot)));
        yaw=newYaw;pitch=newPitch;
    }
    // A stationary camera with sway disabled does not track further walking.
    assert.deepEqual(cameraPose(offset,yaw,pitch,target),cameraPose(offset,yaw,pitch,{x:2,y:.85,z:1}));
});
test('full revolution and return to the original pitch do not accumulate drift at a fixed pivot',()=>{
    const pivot={x:1.3,y:.85,z:2.1};let offset=zero,yaw=0,pitch=0;
    for(let i=1;i<=360;i++){
        const nextYaw=i*Math.PI/180,nextPitch=.9*Math.sin(nextYaw);
        offset=orbitOffset(target,offset,pivot,yaw,pitch,nextYaw,nextPitch);
        yaw=nextYaw;pitch=nextPitch;
    }
    close(Object.values(offset),[0,0,0]);
});
