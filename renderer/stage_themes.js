// Camera-relative volumes with world-space particles. Only the active theme
// owns GPU resources. No extra animation loop, external assets or timers.
import * as T from 'three';

export const THEMES = [
    ['none','なし'],['stars','星空'],['rain','雨'],['snow','雪'],
    ['sakura','桜'],['fireflies','蛍']
];
const palettes = {
    stars:['#04091f','#1e3760','#554267'],
    rain:['#15263e','#435672','#8ca2af'],
    snow:['#243c5a','#7295b3','#dcecf8'],
    sakura:['#6168a1','#e493ab','#f9d9bd'],
    fireflies:['#060f22','#0a3337','#224744']
};
const counts = {stars:4200,rain:1800,snow:1250,sakura:680,fireflies:220};
const wrap = (x,n) => x - n*Math.floor(x/n);
const tau = 2*Math.PI;

function texture(kind){
    const el=document.createElement('canvas');
    el.width=el.height=64;
    const ctx=el.getContext('2d');
    if(kind==='sakura'){
        const g=ctx.createLinearGradient(10,0,48,60);
        g.addColorStop(0,'#fff9ff'); g.addColorStop(1,'#ff6294');
        ctx.fillStyle=g;ctx.beginPath();ctx.moveTo(32,60);
        ctx.bezierCurveTo(2,37,9,2,28,5);
        ctx.lineTo(32,13);ctx.lineTo(38,5);
        ctx.bezierCurveTo(59,4,56,41,32,60);ctx.fill();
    }else if(kind==='ring'){
        ctx.strokeStyle='#c6ecff';ctx.lineWidth=2.5;
        ctx.beginPath();ctx.arc(32,32,28,0,tau);ctx.stroke();
    }else if(kind==='rain'||kind==='meteor'){
        const g=ctx.createLinearGradient(0,0,0,64);
        g.addColorStop(0,kind==='rain'?'#c9eaff':'#ffffff');
        g.addColorStop(1,'rgba(163,212,255,0)');
        ctx.fillStyle=g;ctx.fillRect(0,0,64,64);
    }else{
        const g=ctx.createRadialGradient(32,32,0,32,32,32);
        const glow=kind==='fireflies';
        g.addColorStop(0,'white');
        g.addColorStop(glow ? .12 : .32,glow?'#feff89':'#eff8ff');
        g.addColorStop(.5,glow?'#dcff4766':'#d5e8ffb0');
        g.addColorStop(1,glow?'#e3ff4100':'#d5e8ff00');
        ctx.fillStyle=g;ctx.fillRect(0,0,64,64);
    }
    const map=new T.CanvasTexture(el);
    map.colorSpace=T.SRGBColorSpace;
    return map;
}

export function themeBackground(kind){
    if(!Object.hasOwn(palettes,kind))return null;
    const el=document.createElement('canvas');
    el.width=el.height=64;
    const ctx=el.getContext('2d'),g=ctx.createLinearGradient(0,0,0,64);
    palettes[kind].forEach((color,i)=>g.addColorStop(i/2,color));
    ctx.fillStyle=g;ctx.fillRect(0,0,64,64);
    const map=new T.CanvasTexture(el);
    map.colorSpace=T.SRGBColorSpace;
    return map;
}

export class StageThemes {
    constructor(scene, random=Math.random){
        this.root=new T.Group();
        this.root.name='Stage themes';
        scene.add(this.root);
        this.random=random;
        this.mode='none';
        this.sprite=new T.Object3D();
        this.color=new T.Color();
        this.start=new T.Vector3();
        this.velocity=new T.Vector3();
        this.background=null;
    }
    batch(kind,count){
        const mat=new T.MeshBasicMaterial({map:texture(kind),transparent:true,
            depthWrite:false,side:T.DoubleSide,toneMapped:false});
        if(kind==='ring')mat.opacity=.48;
        mat.forceSinglePass=true;
        const mesh=new T.InstancedMesh(new T.PlaneGeometry(),mat,count);
        mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
        mesh.frustumCulled=false;
        mesh.renderOrder=3;
        mesh.count=0;
        this.root.add(mesh);
        return mesh;
    }
    configure(options,enabled){
        const mode=enabled && Object.hasOwn(counts,options.theme)?options.theme:'none';
        this.strength=options.themeStrength/100;
        this.speed=options.themeSpeed/100;
        this.root.visible=mode!=='none' && this.strength>0;
        if(mode===this.mode)return;
        for(const m of [...this.root.children]){
            this.root.remove(m);
            m.geometry.dispose();m.material.map.dispose();m.material.dispose();m.dispose();
        }
        this.background?.dispose();
        this.background=themeBackground(mode);
        this.mode=mode;
        this.main=this.extra=this.seeds=null;
        if(mode==='none')return;
        const n=counts[mode],rand=this.random;
        this.main=this.batch(mode,n);
        if(mode==='rain')this.extra=this.batch('ring',n);
        if(mode==='stars')this.extra=this.batch('meteor',1);
        this.seeds=Array.from({length:n},()=>({
            x:rand(),y:rand(),z:rand(),phase:rand()*tau,size:.6+rand()*.8
        }));
        this.shot=null;
        this.time=0;
        this.next=1+rand()*2;
    }
    put(mesh,width,height,brightness=1){
        const s=this.sprite;
        s.scale.set(width,height,1);
        s.updateMatrix();
        mesh.setMatrixAt(mesh.count,s.matrix);
        mesh.setColorAt(mesh.count++,this.color.setScalar(brightness));
    }
    tick(camera,dt){
        if(!this.root.visible || this.mode==='none')return;
        const t=this.time+=dt*this.speed, mode=this.mode, s=this.sprite;
        const center=camera.position;
        const n=Math.ceil(this.seeds.length*this.strength);
        this.main.count=0;
        if(this.extra)this.extra.count=0;
        for(let i=0;i<n;i++){
            const {x,y,z,phase,size}=this.seeds[i];
            s.quaternion.copy(camera.quaternion);
            if(mode==='stars'){
                const h=2*y-1,r=Math.sqrt(1-h*h);
                s.position.set(r*Math.cos(tau*x),h,r*Math.sin(tau*x)).multiplyScalar(65).add(center);
                const w=.12*size*size;
                this.put(this.main,w,w,.6+.4*Math.sin(t*size*2+phase));
                continue;
            }
            // Wrap only at the distant edges so walking produces parallax.
            const span=12,wind=Math.sin(t*.9+phase);
            const dx=mode==='rain'?-.85*t:mode==='fireflies'?wind*.55:wind*.24;
            const px=center.x+wrap(x*span+dx-center.x,span)-span/2;
            const pz=center.z+wrap(z*span+.18*Math.sin(t+phase)-center.z,span)-span/2;
            const h=wrap(y*6-t*(mode==='rain'?5.6:mode==='snow' ? .56 : .72)*size,6);
            s.position.set(px,h,pz);
            // Suppress near-lens flashes as the camera passes a particle.
            if(s.position.distanceToSquared(center)<.16 && mode!=='fireflies')continue;
            if(mode==='rain'){
                s.rotateZ(-.14);
                this.put(this.main,.006,.20*size,.85);
                if(h>4.6){
                    const age=(6-h)/1.4;
                    s.position.set(px+.85*(6-h)/(5.6*size),.012,pz);
                    s.rotation.set(-Math.PI/2,0,0);
                    this.put(this.extra,.24*age,.24*age,1.35-.55*age);
                }
            }else if(mode==='fireflies'){
                s.position.y=.3+2.2*y+.22*Math.sin(t*.7+phase);
                if(s.position.distanceToSquared(center)<.49)continue;
                const glow=.5+.5*Math.sin(t*size*2+phase);
                const w=(.04+.13*glow)*size;
                this.put(this.main,w,w,.2+.8*glow);
            }else if(mode==='sakura'){
                s.rotateZ(t*size+phase);
                this.put(this.main,.052*size*(.25+.75*Math.abs(wind)),.064*size);
            }else this.put(this.main,.029*size,.029*size);
        }
        if(mode==='stars')this.meteor(camera,t);
        for(const m of this.root.children){
            m.instanceMatrix.needsUpdate=true;
            if(m.instanceColor)m.instanceColor.needsUpdate=true;
        }
    }
    meteor(camera,t){
        if(t<this.next)return;
        const s=this.sprite,age=t-this.next;
        if(age>.85){this.next=t+3+this.random()*7;this.shot=null;return;}
        if(!this.shot){
            this.shot=camera.quaternion.clone();
            this.start.set(-8+this.random()*10,2+this.random()*3,-38).applyQuaternion(this.shot);
            this.velocity.set(16,-8,0).applyQuaternion(this.shot);
        }
        s.position.copy(this.start).add(camera.position).addScaledVector(this.velocity,age);
        s.quaternion.copy(this.shot);s.rotateZ(Math.atan2(-16,-8));
        this.put(this.extra,.07,4,Math.sin(Math.PI*age/.85));
    }
}
