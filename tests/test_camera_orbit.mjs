import test from 'node:test';
import assert from 'node:assert/strict';
import {orbitPoint} from '../renderer/camera_orbit.js';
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
