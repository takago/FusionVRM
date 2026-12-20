import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {InputMaskRender} from '../renderer/input_mask_render.js';

const src=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
const extract=(a,b)=>src.slice(src.indexOf(a),src.indexOf(b));
const code=extract('function renderAvatar(){','function simulationTick(');
function setup(){
    const draws=[],scene={},camera={},destination={visible:true};
    let activeTarget=null,scissor=false,bodyOnly=false;
    class Target{
        constructor(w,h){this.width=w;this.height=h;this.scissorTest=false;this.scissor={set(){}};}
        setSize(w,h){this.width=w;this.height=h;}
    }
    const renderer={setScissorTest(v){scissor=v;},setScissor(){},clear(){},
        setRenderTarget(t){activeTarget=t;scissor=t?.scissorTest??false;},
        render(s,c){assert.equal(s,scene);assert.equal(c,camera);draws.push({target:activeTarget,scissor,bodyOnly,marker:destination.visible});},
        readRenderTargetPixels(t,x,y,w,h,pixels){assert.equal(t,activeTarget);pixels.fill(255);}};
    const context={renderer,scene,camera,destination,THREE:{WebGLRenderTarget:Target},stage:{maskRender(fn){bodyOnly=true;try{return fn();}finally{bodyOnly=false;}}},desktopStage:true,walkMode:false,framing:'upper',innerHeight:960,innerWidth:1536,anchorY:360,avatarHeight:680};
    runInNewContext(code,context);
    context.inputMaskRender=new InputMaskRender(renderer,scene,camera,context.stage,destination,Target);
    return {context,draws,active:()=>activeTarget,scissor:()=>scissor};
}
for(const framing of ['full','upper','bust','face'])test(`full canvas and input mask across mode switches: ${framing}`,()=>{
    const {context:c,draws,active,scissor}=setup();c.framing=framing;
    for(const mode of [false,true,false,true,false]){
        c.walkMode=mode;
        c.renderAvatar();
        assert.equal(draws.at(-1).target,null);assert.equal(draws.at(-1).scissor,false);
        const result=c.inputMaskRender.read(128,80);
        assert.equal(result.length,128*80*4);
        const d=draws.at(-1);assert.equal(d.scissor,false);assert.ok(d.target);assert.equal(d.bodyOnly,true);assert.equal(d.marker,false);
        assert.equal(c.destination.visible,true);assert.equal(active(),null);assert.equal(scissor(),false);
    }
});
test('compact rendering still draws the full available canvas',()=>{
    const {context:c,draws}=setup();c.desktopStage=false;c.renderAvatar();assert.equal(draws[0].scissor,false);
});

test('input mask reuses resources and restores state on readback error',()=>{
    const {context:c,active,scissor}=setup();
    const a=c.inputMaskRender.read(128,80),target=c.inputMaskRender.target;
    assert.equal(c.inputMaskRender.read(128,80),a);
    assert.equal(c.inputMaskRender.target,target);
    assert.equal(c.inputMaskRender.read(64,40).length,64*40*4);
    assert.equal(c.inputMaskRender.target,target);
    c.renderer.readRenderTargetPixels=()=>{throw Error('readback failed');};
    assert.throws(()=>c.inputMaskRender.read(64,40),/readback failed/);
    assert.equal(c.destination.visible,true);assert.equal(active(),null);assert.equal(scissor(),false);
    let disposed=false;target.dispose=()=>{disposed=true;};c.inputMaskRender.dispose();
    assert.equal(disposed,true);assert.equal(c.inputMaskRender.target,null);
});
