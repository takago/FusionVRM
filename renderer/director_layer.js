import * as T from 'three';
import {compileTimeline,sceneTime,sampleTimeline,audioLevels} from './director_timeline.js';
const TAU=2*Math.PI;
const noise=`float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}float fbm(vec2 p){return .52*noise(p)+.28*noise(p*2.03+13.)+.13*noise(p*4.09+21.)+.07*noise(p*8.13);}`;
export class DirectorLayer{
    constructor(scene,light,ambient){
        this.scene=scene;this.light=light;this.ambient=ambient;this.plan=null;this.origin=null;this.state=null;this.elapsed=0;this.rms=0;this.audio=audioLevels(0);this.enabled=false;this.batches=new Map();this.textures=new Map();this.sprite=new T.Object3D();this.root=new T.Group();this.root.visible=false;scene.add(this.root);
        this.under=new T.DirectionalLight(0xffffff,0);this.root.add(this.under,this.under.target);
        this.floor=new T.Mesh(new T.PlaneGeometry(24,24),new T.ShaderMaterial({transparent:true,depthWrite:false,side:T.DoubleSide,uniforms:{time:{value:0},colorA:{value:new T.Color()},colorB:{value:new T.Color()},opacity:{value:0},glow:{value:0},shimmer:{value:0},scale:{value:1},rms:{value:0}},vertexShader:`varying vec2 p;void main(){p=position.xy;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,fragmentShader:`varying vec2 p;uniform float time,opacity,glow,shimmer,scale,rms;uniform vec3 colorA,colorB;${noise}void main(){vec2 q=p*scale*.42;float t=time*shimmer*.28;float n=fbm(q+vec2(t,-t*.35));float m=fbm(q*.58+vec2(-t*.3,t*.8)+n*2.);float band=exp(-pow((p.y+sin(p.x*.45+t)*1.4)*.42,2.));float cloud=smoothstep(.23,.78,m*.74+n*.26)*(.28+.72*band);float edge=1.-smoothstep(3.,11.7,length(p));float a=clamp(cloud*edge*opacity*(1.+rms*.8),0.,1.);vec3 c=mix(colorA,colorB,smoothstep(.25,.75,n))*(.65+glow*(.35+cloud));gl_FragColor=vec4(c,a);}` }));
        this.floor.rotation.x=-Math.PI/2;this.floor.position.y=.006;this.floor.renderOrder=1;this.root.add(this.floor);
        this.sky=new T.Mesh(new T.SphereGeometry(70,24,12),new T.ShaderMaterial({side:T.BackSide,depthWrite:false,uniforms:{top:{value:new T.Color()},bottom:{value:new T.Color()}},vertexShader:`varying vec3 p;void main(){p=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,fragmentShader:`varying vec3 p;uniform vec3 top,bottom;void main(){gl_FragColor=vec4(mix(bottom,top,smoothstep(-.5,.7,normalize(p).y)),1.);}`}));this.sky.renderOrder=-100;this.root.add(this.sky);
    }
    configure(plan){
        this.plan=plan;this.origin=null;this.keys=plan?compileTimeline(plan):null;this.elapsed=0;this.rms=0;this.audio=audioLevels(0);this.state=null;this.sampleTime=null;this.sampleState=null;this.clearBatches();
        // Each distinct validated SVG becomes one texture, never executable DOM.
        for(const texture of this.textures.values())texture.dispose();this.textures.clear();
        this.root.visible=false;
    }
    clearBatches(){for(const b of this.batches.values()){this.root.remove(b.mesh);b.mesh.geometry.dispose();b.mesh.material.dispose();b.mesh.dispose();}this.batches.clear();}
    texture(svg){
        if(this.textures.has(svg))return this.textures.get(svg);
        const image=new Image();const texture=new T.Texture(image);texture.colorSpace=T.SRGBColorSpace;image.onload=()=>{if(this.textures.get(svg)===texture)texture.needsUpdate=true;};
        this.textures.set(svg,texture);image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg);return texture;
    }
    clock(seconds,rms,spectrum){this.elapsed=Number.isFinite(seconds)?Math.max(0,seconds):0;this.audio=audioLevels(rms,spectrum);this.rms=this.audio.rms;}
    setEnabled(on){this.enabled=!!on;this.root.visible=!!(on&&this.plan);if(!this.root.visible)this.under.intensity=0;}
    sample(){
        if(!this.plan||!this.enabled)return null;
        const t=sceneTime(this.plan,this.elapsed);
        // Camera, effects and input-mask readers share the same read-only sample.
        if(t!==this.sampleTime){this.sampleState=sampleTimeline(this.keys,t);this.sampleTime=t;}
        return this.sampleState;
    }
    batch(p){
        let b=this.batches.get(p.id);
        if(b&&b.svg===p.svg&&b.glow===p.glow)return b;
        if(b){this.root.remove(b.mesh);b.mesh.geometry.dispose();b.mesh.material.dispose();b.mesh.dispose();}
        const mat=new T.MeshBasicMaterial({map:this.texture(p.svg),transparent:true,depthWrite:false,side:T.DoubleSide,blending:p.glow?T.AdditiveBlending:T.NormalBlending});
        const mesh=new T.InstancedMesh(new T.PlaneGeometry(),mat,256);mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);mesh.frustumCulled=false;mesh.renderOrder=3;mesh.count=0;this.root.add(mesh);
        // Stable pseudo-random positions across edits and timeline seeks.
        let seed=2166136261;for(const c of p.id)seed=Math.imul(seed^c.charCodeAt(0),16777619);const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
        b={mesh,svg:p.svg,glow:p.glow,seeds:Array.from({length:256},()=>[rand(),rand(),rand(),rand(),rand()])};this.batches.set(p.id,b);return b;
    }
    update(position,camera,effectsFollow=true){
        const s=this.sample();this.state=s;this.root.visible=!!s;if(!s){this.under.intensity=0;return null;}
        const t=this.elapsed, floor=s.floor,l=s.lighting,bg=s.background;
        // Keep a stable world anchor; follow the avatar or camera only when requested.
        if(!this.origin)this.origin={x:position.x,z:position.z};
        const anchor=mode=>!effectsFollow||mode==='world'?this.origin:mode==='camera'?camera.position:position;
        const floorOrigin=anchor(floor.anchor);
        this.floor.visible=floor.enabled&&camera.position.y>=0;this.floor.position.set(floorOrigin.x,.006,floorOrigin.z);
        const u=this.floor.material.uniforms;u.time.value=t;u.colorA.value.set(floor.color);u.colorB.value.set(floor.secondary);u.opacity.value=floor.opacity;u.glow.value=floor.glow;u.shimmer.value=floor.shimmer;u.scale.value=floor.scale;u.rms.value=(this.audio?.[floor.audio_band]??this.rms)*floor.audio;
        this.sky.visible=bg.mode!=='desktop';this.sky.position.copy(camera.position);this.sky.material.uniforms.top.value.set(bg.top);this.sky.material.uniforms.bottom.value.set(bg.mode==='solid'?bg.top:bg.bottom);
        this.scene.background=null;
        this.light.color.set(l.key_color);const lightBoost=1+.5*(l.audio||0)*(this.audio?.[l.audio_band]??this.rms);this.light.intensity=Math.min(4,l.key_intensity*lightBoost);this.ambient.color.set(l.ambient_color);this.ambient.intensity=Math.min(4,l.ambient_intensity*lightBoost);
        const az=T.MathUtils.degToRad(l.azimuth),el=T.MathUtils.degToRad(l.elevation);
        this.light.position.set(position.x+8*Math.cos(el)*Math.sin(az),.8+8*Math.sin(el),position.z+8*Math.cos(el)*Math.cos(az));
        this.under.color.set(l.under_color);this.under.intensity=Math.min(2,l.under_intensity*lightBoost);this.under.position.set(position.x,-2,position.z+1);this.under.target.position.set(position.x,.8,position.z);this.under.target.updateMatrixWorld();
        const ids=new Set(s.particles.map(p=>p.id));for(const [id,b] of this.batches)if(!ids.has(id)){b.mesh.visible=false;b.spawns=[];}
        let remaining=256;
        for(const p of s.particles){const b=this.batch(p),m=b.mesh;const n=Math.min(remaining,p.count);remaining-=n;m.visible=n>0;m.count=0;m.material.opacity=p.opacity;m.material.color.set(p.color);const audio=this.audio?.[p.audio_band]??this.rms;
            const mode=effectsFollow?(p.anchor||'character'):'world', source=anchor(mode);
            if(b.anchorMode!==mode||t<b.lastTime){b.spawns=[];b.anchorMode=mode;}
            b.spawns??=[];b.lastTime=t;
            for(let i=0;i<n;i++){
                const [x,y,z,phase,size]=b.seeds[i],o=this.sprite;
                const phaseHeight=y*6-t*p.speed*(.65+size*.7);
                const cycle=Math.floor(phaseHeight/6), h=((phaseHeight%6)+6)%6;
                // Existing particles keep their world spawn position until wrapping.
                let spawn=b.spawns[i];
                if(!spawn||spawn.cycle!==cycle||Math.hypot(spawn.x-source.x,spawn.z-source.z)>p.span*(.35+.25*size)){spawn={cycle,x:source.x,z:source.z};b.spawns[i]=spawn;}
                const origin=mode==='world'||p.speed===0?source:spawn;
                o.position.set(origin.x+(x-.5)*p.span+Math.sin(t*.8+phase*TAU)*p.sway,h,origin.z+(z-.5)*p.span+Math.cos(t*.57+phase*TAU)*p.sway);
                if(o.position.distanceToSquared(camera.position)<.12)continue;
                o.quaternion.copy(camera.quaternion);o.rotateZ(phase*TAU+t*p.spin*(i%2?-1:1));const scale=p.size*(.6+size*.8)*(1+p.audio*audio*.6);o.scale.set(scale,scale,1);o.updateMatrix();m.setMatrixAt(m.count++,o.matrix);
            }m.instanceMatrix.needsUpdate=true;
        }return s;
    }
}
