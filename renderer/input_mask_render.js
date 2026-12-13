// Dedicated body-only input-mask pass. The visible canvas is not cropped.
export class InputMaskRender {
    constructor(renderer,scene,camera,stage,destination,Target){
        Object.assign(this,{renderer,scene,camera,stage,destination,Target});
        this.target=null;this.pixels=null;
    }
    read(w,h){
        const {renderer,scene,camera,stage,destination,Target}=this;
        if(!this.target)this.target=new Target(w,h,{depthBuffer:true,stencilBuffer:false});
        const target=this.target;
        if(target.width!==w||target.height!==h)target.setSize(w,h);
        if(!this.pixels||this.pixels.length!==w*h*4)this.pixels=new Uint8Array(w*h*4);
        const pixels=this.pixels,markWas=destination.visible;
        destination.visible=false;
        try{
            target.scissorTest=false;renderer.setRenderTarget(target);
            stage.maskRender(()=>renderer.render(scene,camera));
            renderer.readRenderTargetPixels(target,0,0,w,h,pixels);
        }finally{
            destination.visible=markWas;renderer.setRenderTarget(null);renderer.setScissorTest(false);
        }
        return pixels;
    }
    dispose(){this.target?.dispose();this.target=null;this.pixels=null;}
}
