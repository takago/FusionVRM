// Convert the stop button's CSS bounds to the native input-mask grid.
export function buttonMaskRect(rect, viewportWidth, viewportHeight, w, h) {
    if (!rect || viewportWidth<=0 || viewportHeight<=0 || w<=0 || h<=0) return null;
    const x=Math.max(0,Math.floor(rect.left*w/viewportWidth));
    const y=Math.max(0,Math.floor(rect.top*h/viewportHeight));
    const right=Math.min(w,Math.ceil(rect.right*w/viewportWidth));
    const bottom=Math.min(h,Math.ceil(rect.bottom*h/viewportHeight));
    return right>x&&bottom>y?[x,y,right-x,bottom-y]:null;
}
