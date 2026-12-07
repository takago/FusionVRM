// Off-axis perspective: preserve avatar pixel size as the desktop canvas grows.
export function stageProjection(w,h,x,y,avatarHeight){
    return {fov:2*Math.atan(Math.tan(Math.PI/12)*h/Math.max(1,avatarHeight))*180/Math.PI,
        offsetX:w/2-x,offsetY:h/2-y};
}
