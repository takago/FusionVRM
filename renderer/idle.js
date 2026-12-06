// Small, continuous normalized-bone offsets (radians). No root translation.
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
export function idlePose(t,strength=1,phase=0){
    const s=clamp(Number.isFinite(strength)?strength:1,0,1.5);
    const breath=Math.sin(t*1.55+phase)+.13*Math.sin(t*2.1+phase);
    const shift=.7*Math.sin(t*.38+phase)+.3*Math.sin(t*.19+phase*2);
    const head=.65*Math.sin(t*.47+phase*3)+.35*Math.sin(t*.27+phase);
    const arms=.65*Math.sin(t*.55+phase)+.35*Math.sin(t*.31+phase*2);
    return {chest:[s*.022*breath,0,0],spine:[0,s*.018*shift,s*.025*shift],
        head:[s*.018*head,s*.035*head,-s*.025*shift],
        leftShoulder:[0,0,s*.012*breath],rightShoulder:[0,0,-s*.012*breath],
        leftArm:s*.035*arms,rightArm:s*.035*shift,
        leftElbow:s*.045*(1+.6*arms),rightElbow:s*.045*(1-.6*arms)};
}
