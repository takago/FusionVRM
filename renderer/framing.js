// Vertical framing is independent of the transparent window's width.
export function frameFor(mode, minY, maxY, hips, chest, head) {
    const full=Math.max(.5,maxY-minY);
    if(mode==='full')return {y:(minY+maxY)/2,height:full};
    const top=maxY+full*.035;
    const bottom=mode==='face'?(head??minY+full*.86)-full*.055:mode==='upper'?(hips??minY+full*.48):(chest??minY+full*.72);
    const height=Math.max(full*(mode==='face'?.15:.22),top-bottom);
    return {y:top-height/2,height};
}
export function frameAspect(frame, reach, zoom=1) {
    return Math.max(.65,2*reach*zoom/frame.height);
}
export function interpolateFrame(a,b,t) {
    t=Math.max(0,Math.min(1,t));const s=t*t*(3-2*t);
    return {y:a.y+(b.y-a.y)*s,height:a.height+(b.height-a.height)*s};
}
