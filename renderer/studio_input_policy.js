// User permissions are independent of the scene supplied by the LLM.
export const STUDIO_INPUT_DEFAULTS=Object.freeze({rotate:true,zoom:true,pan:true,move:true,touch:true,director_camera:true,effects_follow:true});
export class StudioInputPolicy {
    constructor(){this.options={...STUDIO_INPUT_DEFAULTS};this.manual=false;}
    configure(raw={}){
        const before=this.options.director_camera;
        this.options=Object.fromEntries(Object.entries(STUDIO_INPUT_DEFAULTS).map(([k,v])=>[k,typeof raw?.[k]==='boolean'?raw[k]:v]));
        if(!before&&this.options.director_camera)this.manual=false;
    }
    allows(key,studio=true){return !studio||this.options[key]===true;}
    manualCamera(){this.manual=true;}
    newScene(){this.manual=false;}
    get directorCamera(){return this.options.director_camera&&!this.manual;}
    filter(input,studio=true){
        if(!studio)return input;
        const v={...input};
        if(!this.allows('rotate'))v.yaw=v.pitch=0;
        if(!this.allows('zoom'))v.zoom=0;
        if(!this.allows('pan'))v.panX=v.panY=0;
        if(!this.allows('move')){v.stick=null;v.turn=v.forward=0;}
        return v;
    }
}
