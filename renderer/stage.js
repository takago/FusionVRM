// Shared lighting and shadows; background and grid belong to the stage.
import * as THREE from 'three';
import {LIGHT_MODES,lightDirection} from './stage-lighting.js';
import {STROLL_DEFAULTS,strollOptions} from './stroll.js';
export const STAGE_DEFAULTS={background:'desktop',backgroundColor:'#343940',image:'',grid:true,spacing:.5,gridColor:'#a0a0a0',gridOpacity:40,gridWidth:1,axes:true,major:true,follow:true,shadow:'map',shadowOpacity:35,shadowSize:1024,shadowRadius:2,lightMode:'camera',lightAzimuth:35,lightElevation:60,lightIntensity:2,ambient:2,selfShadow:false,deadzone:.18,...STROLL_DEFAULTS};
export function stageOptions(input={}){
    const s={...STAGE_DEFAULTS,...input};
    const num=(key,min,max)=>{const v=Number(s[key]);s[key]=Number.isFinite(v)?Math.max(min,Math.min(max,v)):STAGE_DEFAULTS[key];};
    for(const [k,min,max] of [['spacing',.25,2],['gridOpacity',0,100],['gridWidth',.5,3],['shadowOpacity',0,100],['shadowRadius',0,5],['lightAzimuth',0,360],['lightElevation',10,85],['lightIntensity',0,4],['ambient',0,4],['deadzone',.05,.5]])num(k,min,max);
    for(const k of ['backgroundColor','gridColor'])if(!/^#[0-9a-f]{6}$/i.test(s[k]))s[k]=STAGE_DEFAULTS[k];
    if(!['desktop','solid','image'].includes(s.background))s.background='desktop';
    if(!['none','blob','map'].includes(s.shadow))s.shadow='map';
    if(!LIGHT_MODES.includes(s.lightMode))s.lightMode='camera';
    if(![512,1024,2048].includes(Number(s.shadowSize)))s.shadowSize=1024;else s.shadowSize=Number(s.shadowSize);
    for(const k of ['grid','axes','major','follow','selfShadow'])s[k]=!!s[k];
    if(typeof s.image!=='string'||!s.image.startsWith('file:'))s.image='';
    return {...Object.fromEntries(Object.keys(STAGE_DEFAULTS).map(k=>[k,s[k]])),...strollOptions(s)};
}
export function createStage(scene,renderer,light,ambient){
    let options=stageOptions(),enabled=false,texture=null,textureURL='',textureRevision=0;
    const uniforms={spacing:{value:.5},lineColor:{value:new THREE.Color('#a0a0a0')},opacity:{value:.4},thickness:{value:1},axes:{value:1},major:{value:1}};
    const grid=new THREE.Mesh(new THREE.PlaneGeometry(1000,1000),new THREE.ShaderMaterial({uniforms,transparent:true,depthWrite:false,side:THREE.DoubleSide,
        vertexShader:`varying vec3 world; void main(){vec4 p=modelMatrix*vec4(position,1.);world=p.xyz;gl_Position=projectionMatrix*viewMatrix*p;}`,
        fragmentShader:`varying vec3 world;uniform float spacing,opacity,thickness,axes,major;uniform vec3 lineColor;
        float lines(vec2 p,float w){vec2 d=abs(fract(p-.5)-.5)/max(fwidth(p),vec2(.00001));return 1.-smoothstep(w*.5,w*.5+1.,min(d.x,d.y));}
        void main(){vec2 p=world.xz;float a=lines(p/spacing,thickness);if(major>.5)a=max(a,.85*lines(p/(spacing*10.),thickness*1.8));vec3 c=lineColor;
        if(axes>.5){vec2 d=abs(p)/max(fwidth(p),vec2(.00001));float x=1.-smoothstep(1.,2.,d.y);float z=1.-smoothstep(1.,2.,d.x);c=mix(c,vec3(.8,.15,.15),x);c=mix(c,vec3(.15,.45,.9),z);a=max(a,max(x,z));}
        float fade=1.-smoothstep(15.,65.,distance(world,cameraPosition));gl_FragColor=vec4(c,a*opacity*fade);}` }));
    grid.rotation.x=-Math.PI/2;grid.position.y=.003;grid.visible=false;grid.renderOrder=1;scene.add(grid);
    const shadow=new THREE.Mesh(new THREE.PlaneGeometry(16,16),new THREE.ShadowMaterial({opacity:.35,depthWrite:false}));shadow.rotation.x=-Math.PI/2;shadow.position.y=.001;shadow.receiveShadow=true;shadow.visible=false;scene.add(shadow);
    const blobCanvas=document.createElement('canvas');blobCanvas.width=blobCanvas.height=64;const ctx=blobCanvas.getContext('2d'),gradient=ctx.createRadialGradient(32,32,4,32,32,32);gradient.addColorStop(0,'#000');gradient.addColorStop(1,'rgba(0,0,0,0)');ctx.fillStyle=gradient;ctx.fillRect(0,0,64,64);
    const blob=new THREE.Mesh(new THREE.PlaneGeometry(1.25,.8),new THREE.MeshBasicMaterial({map:new THREE.CanvasTexture(blobCanvas),transparent:true,depthWrite:false,opacity:.35}));blob.rotation.x=-Math.PI/2;blob.position.y=.002;blob.visible=false;scene.add(blob);
    light.shadow.camera.left=-4;light.shadow.camera.right=4;light.shadow.camera.top=4;light.shadow.camera.bottom=-4;light.shadow.camera.near=.1;light.shadow.camera.far=25;light.shadow.camera.updateProjectionMatrix();light.shadow.bias=-.0003;light.shadow.normalBias=.015;light.shadow.radius=2;scene.add(light.target);renderer.shadowMap.type=THREE.PCFShadowMap;
    function applyModel(vrm){vrm?.scene.traverse(o=>{if(o.isMesh){o.castShadow=options.shadow==='map';o.receiveShadow=options.shadow==='map'&&options.selfShadow;}});}
    function background(){scene.background=enabled?(options.background==='solid'?new THREE.Color(options.backgroundColor):options.background==='image'?(texture??new THREE.Color(options.backgroundColor)):null):null;}
    function configure(input,on,vrm){options=stageOptions(input);enabled=on;
        grid.visible=enabled&&options.grid;uniforms.spacing.value=options.spacing;uniforms.lineColor.value.set(options.gridColor);uniforms.opacity.value=options.gridOpacity/100;uniforms.thickness.value=options.gridWidth;uniforms.axes.value=+options.axes;uniforms.major.value=+options.major;
        shadow.visible=options.shadow==='map';blob.visible=options.shadow==='blob';shadow.material.opacity=blob.material.opacity=options.shadowOpacity/100;light.shadow.radius=options.shadowRadius;
        renderer.shadowMap.enabled=light.castShadow=shadow.visible;ambient.intensity=options.ambient;light.intensity=options.lightIntensity;
        if(light.shadow.mapSize.x!==options.shadowSize){light.shadow.mapSize.set(options.shadowSize,options.shadowSize);light.shadow.map?.dispose();light.shadow.map=null;}
        applyModel(vrm);
        if(textureURL!==options.image){textureURL=options.image;const rev=++textureRevision;texture?.dispose();texture=null;if(textureURL)new THREE.TextureLoader().load(textureURL,t=>{if(rev!==textureRevision){t.dispose();return;}texture=t;t.colorSpace=THREE.SRGBColorSpace;background();},undefined,e=>console.warn('stage background:',e));}
        background();
    }
    const viewDirection=new THREE.Vector3(),viewRight=new THREE.Vector3();
    function update(position,camera=null){
        const above=!camera||camera.position.y>=0;
        grid.visible=enabled&&options.grid&&above;shadow.visible=options.shadow==='map'&&above;blob.visible=options.shadow==='blob'&&above;
        for(const o of [shadow,blob]){o.position.x=position.x;o.position.z=position.z;}
        let view=null,right=null;
        if(camera&&options.lightMode==='camera'){
            view=camera.getWorldDirection(viewDirection);
            right=viewRight.setFromMatrixColumn(camera.matrixWorld,0);
        }
        const d=lightDirection(options.lightMode,options.lightAzimuth,options.lightElevation,view,right);
        light.target.position.set(position.x,.8,position.z);
        light.position.set(position.x+8*d.x,.8+8*d.y,position.z+8*d.z);
        light.target.updateMatrixWorld();
    }
    function maskRender(fn){const b=scene.background,g=grid.visible,s=shadow.visible,l=blob.visible,m=renderer.shadowMap.autoUpdate;scene.background=null;grid.visible=shadow.visible=blob.visible=false;renderer.shadowMap.autoUpdate=false;try{return fn();}finally{scene.background=b;grid.visible=g;shadow.visible=s;blob.visible=l;renderer.shadowMap.autoUpdate=m;}}
    function photoBackground(){return options.background==='image'&&texture?texture:new THREE.Color(options.backgroundColor);}
    return {configure,update,maskRender,applyModel,photoBackground,get options(){return options;}};
}
export function createStageBar(callback){
    const bar=document.createElement('div');bar.id='stage-toolbar';bar.hidden=true;document.body.append(bar);
    const style=document.createElement('style');style.textContent=`#stage-toolbar{position:absolute;z-index:40;top:8px;left:50%;transform:translateX(-50%);display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:5px;max-width:calc(100vw - 20px);width:max-content;padding:7px;background:rgba(25,29,35,.94);border:1px solid #65717c;border-radius:9px;color:#f2f4f7;font:13px sans-serif;box-shadow:0 3px 12px #0006;user-select:none}#stage-toolbar[hidden],#stage-toolbar section[hidden]{display:none}#stage-toolbar button,#stage-toolbar select{background:#424a55;color:white;border:1px solid #65717c;border-radius:5px;padding:5px 8px;font:inherit;cursor:pointer}#stage-toolbar button:hover{background:#536578}#stage-toolbar button.exit{background:#783d40}#stage-toolbar section{flex-basis:100%;display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:6px;padding:6px;border-top:1px solid #65717c;max-width:calc(100vw - 40px)}#stage-toolbar label{display:flex;gap:6px;align-items:center;justify-content:space-between;white-space:nowrap}#stage-toolbar input[type=range]{width:80px}#stage-toolbar input[type=color]{width:30px;height:24px}#stage-toolbar small{color:#bfcad5}`;document.head.append(style);
    const controls={},panels={};let opts=stageOptions();
    const button=(name,fn,where=bar)=>{const b=document.createElement('button');b.type='button';b.textContent=name;b.onclick=fn;where.append(b);return b;};
    const panel=(key,name)=>{const p=document.createElement('section');p.hidden=true;panels[key]=p;button(name,()=>{const open=p.hidden;Object.values(panels).forEach(s=>s.hidden=true);p.hidden=!open;callback('mask');});return p;};
    const field=(p,key,name,type,values)=>{const label=document.createElement('label');label.textContent=name;const el=document.createElement(type==='select'?'select':'input');if(type==='select'){for(const [v,t] of values){const o=document.createElement('option');o.value=v;o.textContent=t;el.append(o);}}else{el.type=type;if(type==='range')Object.assign(el,{min:values[0],max:values[1],step:values[2]});}const val=document.createElement('small');label.append(el);if(type==='range')label.append(val);p.append(label);controls[key]={el,type,val};el.oninput=()=>{const v=type==='checkbox'?el.checked:type==='range'?Number(el.value):el.value;opts=stageOptions({...opts,[key]:v});val.textContent=el.value;syncLightFields();callback('options',opts);};};
    function syncLightFields(){if(controls.lightAzimuth)controls.lightAzimuth.el.disabled=opts.lightMode!=='fixed';if(controls.lightElevation)controls.lightElevation.el.disabled=opts.lightMode==='overhead';}
    button('呼び戻す',()=>callback('home'));button('カメラリセット',()=>callback('camera','front'));
    const view=document.createElement('select');for(const [v,t] of [['free','自由視点'],['front','正面'],['back','背後'],['right','右側面'],['left','左側面'],['top','真上'],['bottom','真下'],['high','斜め上']]){const o=document.createElement('option');o.value=v;o.textContent=t;view.append(o);}view.onchange=()=>callback('camera',view.value);bar.append(view);
    const follow=document.createElement('button');follow.type='button';follow.onclick=()=>{opts={...opts,follow:!opts.follow};callback('options',opts);};bar.append(follow);
    const bg=panel('bg','背景');const gr=panel('grid','グリッド');const li=panel('light','照明・影');const gp=panel('pad','操作');const stroll=panel('stroll','散歩');
    button('Board',()=>callback('board'));button('チャット',()=>callback('chat'));button('撮影',()=>callback('capture'));button('フォルダ',()=>callback('folder'));button('設定',()=>callback('settings'));button('終了 (Esc)',()=>callback('exit')).className='exit';
    field(bg,'background','背景','select',[['desktop','デスクトップ透過'],['solid','単色'],['image','画像']]);field(bg,'backgroundColor','背景色','color');button('画像を選択…',()=>callback('image'),bg);
    field(gr,'grid','表示','checkbox');field(gr,'spacing','間隔 (m)','select',[[.25,'0.25'],[.5,'0.5'],[1,'1'],[2,'2']]);field(gr,'gridColor','色','color');field(gr,'gridOpacity','濃さ','range',[0,100,5]);field(gr,'gridWidth','太さ','range',[.5,3,.5]);field(gr,'axes','座標軸','checkbox');field(gr,'major','補助線（10間隔）','checkbox');
    field(li,'lightMode','照明方式','select',[['camera','カメラ水平追従'],['fixed','固定照明'],['overhead','真上照明']]);field(li,'shadow','影','select',[['none','なし'],['blob','簡易影'],['map','シャドウマップ']]);field(li,'shadowOpacity','影の濃さ','range',[0,100,5]);field(li,'shadowRadius','影の柔らかさ','range',[0,5,.5]);field(li,'shadowSize','解像度','select',[[512,'512'],[1024,'1024'],[2048,'2048']]);field(li,'lightAzimuth','光源方位','range',[0,360,5]);field(li,'lightElevation','光源仰角','range',[10,85,5]);field(li,'lightIntensity','光源強度','range',[0,4,.1]);field(li,'ambient','環境光','range',[0,4,.1]);field(li,'selfShadow','セルフシャドウ','checkbox');
    field(stroll,'stroll','自由散歩','checkbox');field(stroll,'strollSpeed','速度 (m/s)','range',[.3,1.2,.1]);field(stroll,'strollRadius','半径 (m)','range',[.5,8,.5]);field(stroll,'strollRestMin','最短休憩 (秒)','range',[1,60,1]);field(stroll,'strollRestMax','最長休憩 (秒)','range',[1,60,1]);field(stroll,'strollLook','周囲を見回す','checkbox');const strollStatus=document.createElement('small');stroll.append(strollStatus);
    const help=document.createElement('small');help.textContent='WASD：移動・旋回 / Shift：走行 / F：注視 / 1–4：視点 / 中・右ドラッグ：回転 / Shift+中ドラッグ：カメラ移動 / ホイール：ズーム / Esc：終了。左スティック：歩行・旋回，B＋左：走行，右：回転，十字：平行移動，LT/RT：ズーム，LB/RB：視点，A：マイク，X：呼び戻す，Y：撮影，L3：構図，R3：追従，START：モード切替。';gp.append(help);field(gp,'deadzone','スティック遊び','range',[.05,.5,.01]);const pad=document.createElement('small');gp.append(pad);
    for(const p of Object.values(panels))bar.append(p);
    bar.addEventListener('pointerdown',e=>e.stopPropagation());bar.addEventListener('wheel',e=>e.stopPropagation());
    return {bar,show(on){bar.hidden=!on;if(!on)Object.values(panels).forEach(p=>p.hidden=true);},sync(o){opts=stageOptions(o);follow.textContent='追従 '+(opts.follow?'ON':'OFF');for(const [k,{el,type,val}] of Object.entries(controls)){if(type==='checkbox')el.checked=opts[k];else el.value=opts[k];val.textContent=el.value;}syncLightFields();},view(v){view.value=v;},stroll(t){if(strollStatus.textContent!==t)strollStatus.textContent=t;},pad(t){if(pad.textContent!==t)pad.textContent=t;},position(x,y,width){bar.style.left=x+'px';bar.style.top=y+'px';bar.style.maxWidth=Math.max(200,width-20)+'px';}};
}
