import * as THREE from 'three';
import {World,Body,Attach,Motor,Contact,GroundContact} from 'xpbd-body';
import {applyImpulse,springForce,scale,clampLength} from './physics-forces.js';

// Explicit VRM humanoid topology. Missing optional nodes are bypassed.
export const topology=[
 ['hips',null],['spine','hips'],['chest','spine'],['upperChest','chest'],['neck','upperChest'],['head','neck'],
 ...['left','right'].flatMap(s=>[[s+'Shoulder','upperChest'],[s+'UpperArm',s+'Shoulder'],[s+'LowerArm',s+'UpperArm'],[s+'Hand',s+'LowerArm']])
];
const massFor=n=>n==='hips'?8:n==='head'?4:n==='neck'?1:n.includes('Shoulder')?.8:n.includes('UpperArm')?1.8:n.includes('LowerArm')?1.2:n.includes('Hand')?.45:4;
const V=a=>new THREE.Vector3().fromArray(a), Q=a=>new THREE.Quaternion().fromArray(a);
const pos=n=>n.getWorldPosition(new THREE.Vector3());
const quat=n=>n.getWorldQuaternion(new THREE.Quaternion());
const localPoint=(body,p)=>p.clone().sub(V(body.p)).applyQuaternion(Q(body.q).invert()).toArray();
const qrel=(a,b)=>a.clone().invert().multiply(b).normalize().toArray();
const up=new THREE.Vector3(0,1,0);

export class PhysicsRig {
 constructor(vrm,{compliance=6.3e-6,damping=.045,gravity=true,contacts=true,floorContact=true}={}){
  this.vrm=vrm;this.world=new World({gravity:[0,gravity?-9.81:0,0],linDamp:1-damping*.35,angDamp:1-damping});
  this.entries=[];this.byName=new Map();this.motors=[];this.pick=[];this.group=new THREE.Group();this.group.name='XPBD diagnostics';
  const human=vrm.humanoid;const available=new Map(topology.map(([n])=>[n,human.getNormalizedBoneNode(n)]).filter(([,n])=>n));
  if(!available.has('hips')||!available.has('spine'))throw Error('hips / spine ボーンが見つかりません．');
  const parentNames=new Map(topology);const resolve=n=>{while(n&&!available.has(n))n=parentNames.get(n);return n;};
  const head=available.get('head'),height=head?Math.max(.4,pos(head).y-(human.getNormalizedBoneNode('leftFoot')?pos(human.getNormalizedBoneNode('leftFoot')).y:0)) : 1.4;
  // Segment mass centers and radii are estimated from the loaded VRM, not a stock skeleton.
  for(const [name,nominalParent] of topology){
   const node=available.get(name);if(!node)continue;
   const parent=resolve(nominalParent),p=pos(node),q=quat(node);
   let next;
   if(name==='hips')next=null;
   else if(name==='head')next=null;
   else if(name.endsWith('Hand'))next=human.getNormalizedBoneNode(name.startsWith('left')?'leftMiddleProximal':'rightMiddleProximal');
   else if(name.endsWith('Shoulder'))next=available.get(name.replace('Shoulder','UpperArm'));
   else if(name.endsWith('UpperArm'))next=available.get(name.replace('UpperArm','LowerArm'));
   else if(name.endsWith('LowerArm'))next=available.get(name.replace('LowerArm','Hand'));
   else next=topology.map(([n,pa])=>[available.get(n),resolve(pa),n]).find(([n,pa,k])=>n&&pa===name&&!/left|right/.test(k))?.[0];
   let segment=next?pos(next).sub(p):new THREE.Vector3();
   if(name==='head')segment.set(0,height*.09,0).applyQuaternion(q);
   if(name.endsWith('Hand')&&segment.length()<.01){const prev=this.byName.get(parent);segment=p.clone().sub(prev?pos(prev.node):p);if(segment.lengthSq()>1e-8)segment.normalize().multiplyScalar(height*.055);}
   const length=segment.length();const center=p.clone().addScaledVector(segment,.5);
   const radius=height*(name==='head'?.075:/hips|chest|spine/i.test(name)?.075:name.endsWith('Hand')?.025:.033);
   const fixed=name==='hips';const body=this.world.add(new Body({pos:center.toArray(),q:q.toArray(),mass:massFor(name),radius:Math.max(radius,length*.3),cr:radius,fixed}));
   const entry={name,node,parent,body,centerLocal:localPoint(body,p),targetQ:q.clone(),radius,length,segmentLocal:segment.clone().applyQuaternion(q.clone().invert())};
   this.entries.push(entry);this.byName.set(name,entry);
   if(parent){const a=this.byName.get(parent);if(!a)throw Error('物理骨格の親がありません: '+name);
    entry.motor=this.world.constrain(Motor(a.body,body,qrel(quat(a.node),q),compliance));this.motors.push(entry.motor);
    this.world.constrain(Attach(a.body,localPoint(a.body,p),body,localPoint(body,p)));
   }
   // Visible debug spheres / ellipsoids double as picking geometry. These are approximate.
   const mesh=new THREE.Mesh(new THREE.SphereGeometry(1,16,10),new THREE.MeshBasicMaterial({color:fixed?0xe7ba6e:0x6dc7e7,wireframe:true,transparent:true,opacity:.65,depthWrite:false}));
   mesh.userData.entry=entry;mesh.scale.set(radius,Math.max(radius,length*.5+radius*.35),radius);
   entry.pickRotation=length>1e-5?new THREE.Quaternion().setFromUnitVectors(up,entry.segmentLocal.clone().normalize()):new THREE.Quaternion();
   this.group.add(mesh);entry.mesh=mesh;if(!fixed)this.pick.push(mesh);
   // Floor contact is sphere-based, not a full mesh collision model.
   if(!fixed&&floorContact)this.world.constrain(GroundContact(body,{y:0,compliance:1e-7}));
  }
  this.contactConstraints=[];
  for(const t of ['hips','spine','chest','upperChest'])for(const l of ['leftLowerArm','rightLowerArm','leftHand','rightHand']){
   const a=this.byName.get(t),b=this.byName.get(l);if(!a||!b)continue;
   const c=Contact(a.body,b.body,{compliance:1e-6});this.contactConstraints.push(c);
  }
  this.setContacts(contacts);
  this.lineGeometry=new THREE.BufferGeometry();this.lines=new THREE.LineSegments(this.lineGeometry,new THREE.LineBasicMaterial({color:0xf8cf80,transparent:true,opacity:.8}));this.group.add(this.lines);
  this.updateDebug(false);
 }
 setContacts(on){const set=new Set(this.contactConstraints);this.world.constraints=this.world.constraints.filter(c=>!set.has(c));if(on)this.world.constraints.push(...this.contactConstraints);}
 configure({compliance,damping,gravity}){this.world.gravity=[0,gravity?-9.81:0,0];this.world.linDamp=1-damping*.35;this.world.angDamp=1-damping;for(const m of this.motors)m.compliance=compliance;}
 // Called after restoring the unmodified target pose and evaluating VRMA.
 captureTargets(){
  for(const e of this.entries){e.targetQ=quat(e.node);if(!e.parent){e.body.q=e.targetQ.toArray();e.body.p=pos(e.node).sub(V(e.centerLocal).applyQuaternion(e.targetQ)).toArray();e.body.v=[0,0,0];e.body.w=[0,0,0];}else{const parent=this.byName.get(e.parent);e.motor.rest=qrel(parent.targetQ,e.targetQ);}}
 }
 reset(){for(const e of this.entries){const q=quat(e.node);e.body.q=q.toArray();e.body.p=pos(e.node).sub(V(e.centerLocal).applyQuaternion(q)).toArray();e.body.v=[0,0,0];e.body.w=[0,0,0];e.body.pp=e.body.p.slice();e.body.pq=e.body.q.slice();}this.captureTargets();}
 step(dt,drag,maxForce){
  if(drag){const b=drag.entry.body;const point=b.worldPoint(drag.local);const f=springForce(b,point,drag.target.toArray(),maxForce);applyImpulse(b,point,scale(f,dt));}
  // Limit extreme user impulses before integration, not the VRM bone angles.
  for(const e of this.entries){e.body.v=clampLength(e.body.v,5);e.body.w=clampLength(e.body.w,20);}
  this.world.step(dt,20);
  return this.entries.every(e=>[...e.body.p,...e.body.q,...e.body.v,...e.body.w].every(Number.isFinite));
 }
 apply(){
  // Body orientations are WORLD quaternions. Convert through the actual current
  // normalized-node parent, never write a world quaternion into a local bone.
  // Keep normalized bone translations intact (no stretching, no lower-body edits).
  for(const e of this.entries){if(!e.parent)continue;const parent=e.node.parent;if(!parent)continue;parent.updateWorldMatrix(true,false);e.node.quaternion.copy(quat(parent).invert().multiply(Q(e.body.q)).normalize());e.node.updateWorldMatrix(false,true);}
 }
 updateDebug(show){
  const points=[];for(const e of this.entries){e.mesh.position.fromArray(e.body.p);e.mesh.quaternion.copy(Q(e.body.q).multiply(e.pickRotation));e.mesh.visible=show;if(e.parent){points.push(...this.byName.get(e.parent).body.p,...e.body.p);}}
  let a=this.lineGeometry.getAttribute('position');if(!a||a.array.length!==points.length)this.lineGeometry.setAttribute('position',new THREE.Float32BufferAttribute(points,3));else{a.array.set(points);a.needsUpdate=true;}this.lineGeometry.computeBoundingSphere();this.lines.visible=show;this.group.updateMatrixWorld(true);
 }
 dispose(){for(const o of [...this.group.children]){o.geometry?.dispose();o.material?.dispose();}this.group.removeFromParent();}
}
