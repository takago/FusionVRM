// Pure vector helpers. Force is applied as an impulse at a world-space point.
export const add=(a,b)=>a.map((x,i)=>x+b[i]);
export const sub=(a,b)=>a.map((x,i)=>x-b[i]);
export const scale=(a,s)=>a.map(x=>x*s);
export const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
export function clampLength(v,max){const n=Math.hypot(...v);return n>max&&n>0?scale(v,max/n):v.slice();}
export function applyImpulse(body,point,impulse){
  if(!body.invM)return;
  body.v=add(body.v,scale(impulse,body.invM));
  body.w=add(body.w,scale(cross(sub(point,body.p),impulse),body.invI));
}
export function springForce(body,point,target,maxForce,k=90,damping=8){
  const velocity=add(body.v,cross(body.w,sub(point,body.p)));
  return clampLength(sub(scale(sub(target,point),k),scale(velocity,damping)),maxForce);
}
export function fixedSteps(acc,dt,step=1/60,max=4){
  acc=Math.min(acc+Math.max(0,dt),step*max);
  const count=Math.min(max,Math.floor((acc+1e-10)/step));
  return {count,remaining:Math.max(0,acc-count*step)};
}
