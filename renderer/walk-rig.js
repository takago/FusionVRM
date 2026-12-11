import * as THREE from 'three';
import { makeMapping } from './walk-control.js';
// three-vrm normalized humanoid nodes are Object3D, not Bone. Clone their
// hierarchy as a separate Bone rig; the locomotion engine accepts Bone only.
// Copy local transforms back to the normalized rig, never overwrite raw bones.
export function createVrmRig(vrm, avatarRoot) {
  const h=vrm.humanoid;
  h.resetNormalizedPose();
  const root=h.normalizedHumanBonesRoot;
  if(!root)throw new Error('正規化Humanoid骨格が見つかりません．');
  const names=new Map(Object.entries(h.normalizedHumanBones).map(([name,b])=>[b.node,name]));
  const mapping=makeMapping(new Set(names.values()));
  const proxy=new THREE.Group(); proxy.name='Locomotion root';
  const pairs=[];
  function cloneNode(n,parent){
    const name=names.get(n);
    const clone=name?new THREE.Bone():new THREE.Group();
    clone.name=name??('proxy_'+n.name);
    clone.position.copy(n.position);clone.quaternion.copy(n.quaternion);clone.scale.copy(n.scale);
    parent.add(clone);
    if(name)pairs.push({name,source:n,clone});
    for(const child of n.children)cloneNode(child,clone);
  }
  // Preserve any transform of the normalized root's ancestors (including
  // VRM0's rotation correction) relative to the existing avatar root.
  const parent=new THREE.Group();
  if(root.parent&&avatarRoot){
    root.parent.updateWorldMatrix(true,false);avatarRoot.updateWorldMatrix(true,false);
    const relative=avatarRoot.matrixWorld.clone().invert().multiply(root.parent.matrixWorld);
    relative.decompose(parent.position,parent.quaternion,parent.scale);
  }
  proxy.add(parent);
  cloneNode(root,parent);
  proxy.updateMatrixWorld(true);
  // VRM0 and VRM1 use opposite rest forward conventions. Toe positions are
  // preferred because some exports differ; lateral axis is the fallback.
  const nodes=new Map(pairs.map(p=>[p.name,p.clone]));
  const pos=n=>nodes.get(n)?.getWorldPosition(new THREE.Vector3());
  const forward=new THREE.Vector3();
  for(const s of ['left','right']){
    const toe=pos(s+'Toes'),ankle=pos(s+'Foot');
    if(toe&&ankle)forward.add(toe.sub(ankle).setY(0));
  }
  if(forward.lengthSq()<1e-6){
    const lateral=pos('leftUpperLeg').sub(pos('rightUpperLeg')).setY(0);
    forward.crossVectors(lateral,new THREE.Vector3(0,1,0));
  }
  if(forward.lengthSq()<1e-6)forward.set(0,0,vrm.meta?.metaVersion==='0'?-1:1);
  forward.normalize();
  return {proxy,pairs,mapping,forward};
}
