export function makeMapping(names) {
  const required = ['hips',...['left','right'].flatMap(s=>[s+'UpperLeg',s+'LowerLeg',s+'Foot'])];
  const missing = required.filter(n=>!names.has(n));
  if(missing.length) throw new Error('必須Humanoidボーンがありません: '+missing.join(', '));
  const b=n=>names.has(n)?n:undefined;
  const leg=s=>({thigh:b(s+'UpperLeg'),shin:b(s+'LowerLeg'),foot:b(s+'Foot'),toe:b(s+'Toes')});
  const arm=s=>{
    if(![s+'UpperArm',s+'LowerArm',s+'Hand'].every(n=>names.has(n)))return undefined;
    return {shoulder:b(s+'Shoulder'),upperArm:b(s+'UpperArm'),forearm:b(s+'LowerArm'),hand:b(s+'Hand')};
  };
  return {hips:'hips',left:leg('left'),right:leg('right'),spine:b('spine'),chest:b('chest')??b('upperChest'),neck:b('neck'),head:b('head'),leftArm:arm('left'),rightArm:arm('right')};
}

