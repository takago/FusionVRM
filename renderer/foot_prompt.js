import {Vector3,MathUtils} from 'three';

const clamp=MathUtils.clamp;

// Project both feet in canvas coordinates, then constrain text to the
// active monitor. In close-ups the caption stays at the bottom of the shot.
export class FootPrompt {
    constructor(){
        const el=this.el=document.createElement('div');
        el.id='foot-prompt';
        el.setAttribute('aria-hidden','true');
        el.style.cssText=`position:absolute;left:0;top:0;pointer-events:none;user-select:none;
            z-index:9;opacity:0;transition:opacity .18s ease;white-space:normal;
            font:650 17px/1.46 sans-serif;color:white;text-align:center;overflow-wrap:anywhere;
            -webkit-text-stroke:3px #101622;paint-order:stroke fill;text-shadow:0 2px 4px #000;
            display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;
            overflow:hidden;width:max-content;padding:3px;box-sizing:border-box;`;
        document.body.append(el);
        this.point=new Vector3();
        this.position=null;
    }
    set(id,text){
        this.id=id;
        this.text=text || '';
    }
    update(vrm,camera,id,hidden,viewport,dt,controls){
        const el=this.el;
        if(hidden || !vrm || !id || id!==this.id || !this.text){
            if(hidden || !vrm || (id && id!==this.id))el.style.visibility='hidden';
            if(this.position)el.style.opacity='0';
            this.position=null;
            return;
        }
        const v=viewport??{x:0,y:0,width:innerWidth,height:innerHeight};
        let x=0,y=-Infinity,n=0;
        for(const name of ['leftFoot','rightFoot','leftToes','rightToes']){
            const node=vrm.humanoid.getRawBoneNode(name);
            if(!node)continue;
            const p=node.getWorldPosition(this.point).project(camera);
            if(p.z < -1 || p.z > 1)continue;
            x+=(p.x+1)*innerWidth/2;
            y=Math.max(y,(1-p.y)*innerHeight/2);
            n++;
        }
        x=n?x/n:v.x+v.width/2;
        y=n?y+12:v.y+v.height;
        if(el.textContent!==this.text)el.textContent=this.text;
        const width=Math.max(1,Math.min(630,v.width-20))+'px';
        if(el.style.maxWidth!==width)el.style.maxWidth=width;
        const w=el.offsetWidth,h=el.offsetHeight;
        const left=v.x+8,top=v.y+8,right=v.x+v.width-w-8,bottom=v.y+v.height-h-8;
        x=clamp(x-w/2,left,right);
        y=clamp(y,top,bottom);
        const last=this.position;
        if(last && Math.hypot(last.x-x,last.y-y)<120){
            const a=1-Math.exp(-dt*14);
            x=clamp(last.x+(x-last.x)*a,left,right);
            y=clamp(last.y+(y-last.y)*a,top,bottom);
        }
        if(controls?.classList.contains('visible')){
            const box=controls.getBoundingClientRect();
            if(x+w>box.left && x<box.right && y+h>box.top-4 && y<box.bottom+4){
                y=box.bottom+6<=bottom?box.bottom+6:Math.max(top,box.top-h-6);
            }
        }
        this.position={x,y};
        el.style.transform='translate('+Math.round(x)+'px,'+Math.round(y)+'px)';
        el.style.visibility='visible';
        el.style.opacity='1';
    }
}
