import * as THREE from 'three';
import {pickRegion} from './touch.js';
const pos=new THREE.Vector3(),world=new THREE.Vector3(),forward=new THREE.Vector3(),q=new THREE.Quaternion();
export function bodyRegion(vrm,camera,x,y,width,height,detail=false){
    const bone=n=>vrm.humanoid.getRawBoneNode(n);
    const project=n=>{
        const b=bone(n);if(!b)return null;
        b.getWorldPosition(pos);pos.project(camera);
        if(pos.z < -1 || pos.z > 1)return null;
        return {x:(pos.x+1)*width/2,y:(1-pos.y)*height/2,z:pos.z};
    };
    const h=project('head'),neck=project('neck'),hips=project('hips'),chest=project('chest')||project('spine');
    if(!h||!hips)return null;
    const unit=Math.max(10,Math.hypot(h.x-hips.x,h.y-hips.y),neck&&chest?Math.hypot(neck.x-chest.x,neck.y-chest.y)*2.5:0);
    const segments=[];
    const add=(region,a,b,r,bias=0,boneName=null)=>{if(a&&b)segments.push({region,a,b,radius:Math.max(5,unit*r),bias,boneName});};
    // Head point is typically at neck base; estimate skull direction from neck.
    const dx=neck?h.x-neck.x:0,dy=neck?h.y-neck.y:-unit*.13;
    const len=Math.hypot(dx,dy)||1;
    const up={x:dx/len,y:dy/len};
    if(len<2){up.x=0;up.y=-1;}
    const p=(n)=>({x:h.x+up.x*unit*n,y:h.y+up.y*unit*n,z:h.z});
    add('head',p(.15),p(.29),.17,0,'head');add('face',p(.035),p(.14),.125,-.07,'head');
    // Approximate front/back by normalized hips orientation and camera direction.
    const hip=vrm.humanoid.getNormalizedBoneNode('hips');let back=false;
    if(hip){hip.getWorldQuaternion(q);hip.getWorldPosition(world);forward.set(0,0,vrm.meta?.metaVersion==='0'?-1:1).applyQuaternion(q);pos.copy(camera.position).sub(world);back=forward.dot(pos)<0;}
    add(back?'back':'torso',neck||chest,chest,.24,.05,'chest');
    add(back?'back':'belly',chest,hips,.21,.08,'spine');
    for(const side of ['left','right']){
        const sh=project(side+'Shoulder'),a=project(side+'UpperArm'),b=project(side+'LowerArm'),c=project(side+'Hand');
        add('shoulder',sh||a,a,.13,-.05,side+'Shoulder');add('arm',a,b,.10,0,side+'UpperArm');add('arm',b,c,.085,0,side+'LowerArm');add('hand',c,c,.115,-.08,side+'Hand');
        const u=project(side+'UpperLeg'),l=project(side+'LowerLeg'),f=project(side+'Foot'),t=project(side+'Toes');
        add('leg',u,l,.145);add('leg',l,f,.10);add('foot',f,t||f,.12,-.04);
    }
    return pickRegion(x,y,segments,detail);
}
