// VRM pose wire v1. Model-neutral, named bones; positions in a 0.9 m hip-rest scale.
export const BODY22 = Object.freeze(['hips','leftUpperLeg','rightUpperLeg','spine','leftLowerLeg','rightLowerLeg','chest','leftFoot','rightFoot','upperChest','leftToes','rightToes','neck','leftShoulder','rightShoulder','head','leftUpperArm','rightUpperArm','leftLowerArm','rightLowerArm','leftHand','rightHand']);
const OPTIONAL = ['leftEye','rightEye','jaw',...['left','right'].flatMap(side=>['Thumb','Index','Middle','Ring','Little'].flatMap(f=> (f==='Thumb'?['Metacarpal','Proximal','Distal']:['Proximal','Intermediate','Distal']).map(s=>side+f+s)))];
const MID={upperChest:['chest','neck'],leftShoulder:['upperChest','leftUpperArm'],rightShoulder:['upperChest','rightUpperArm'],chest:['spine','neck'],neck:['upperChest','head']};
export function samplePose(h, Vector3, seq, time){
  const rest=h.normalizedRestPose.hips.position[1]; if(!(rest>0))throw Error('Invalid rest hip height');
  const scale=.9/rest, local=h.getNormalizedPose(), rotations={}, positions={};
  for(const b of [...BODY22,...OPTIONAL]){
    if(BODY22.includes(b)||h.getNormalizedBoneNode(b))rotations[b]=Array.from(local[b]?.rotation??[0,0,0,1]);
    const node=h.getNormalizedBoneNode(b);if(node)positions[b]=node.getWorldPosition(new Vector3()).multiplyScalar(scale).toArray();
  }
  // Optional humanoid bones may be absent. Synthesize joints without changing rotations.
  if(!positions.chest&&positions.spine&&positions.head)positions.chest=positions.spine.map((v,j)=>v+(positions.head[j]-v)*.45);
  if(!positions.neck&&positions.chest&&positions.head)positions.neck=positions.chest.map((v,j)=>v+(positions.head[j]-v)*.65);
  for(let i=0;i<3;i++)for(const [b,[a,c]] of Object.entries(MID))if(!positions[b]&&positions[a]&&positions[c])positions[b]=positions[a].map((v,j)=>(v+positions[c][j])*.5);
  for(const side of ['left','right']){
    const b=side+'Toes',foot=h.getNormalizedBoneNode(side+'Foot');
    if(!positions[b]&&foot)positions[b]=foot.localToWorld(new Vector3(0,-.055/scale,.12/scale)).multiplyScalar(scale).toArray();
  }
  if(BODY22.some(b=>!positions[b]))throw Error('Required humanoid joint missing');
  const hipsOffset=Array.from(local.hips?.position??[0,0,0],v=>v*scale);
  // Horizontal root movement belongs to positions, not the ARDY start condition.
  hipsOffset[0]=hipsOffset[2]=0;
  return {type:'pose',seq,time,rotations,positions,hipsOffset};
}
export function constraint(frame){return {rotations:frame.rotations,hipsOffset:frame.hipsOffset};}
