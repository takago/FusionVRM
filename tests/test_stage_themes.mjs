import test from 'node:test';
import assert from 'node:assert/strict';
import {Scene, PerspectiveCamera} from 'three';
import {StageThemes, THEMES} from '../renderer/stage_themes.js';
import {stageOptions} from '../renderer/stage.js';

test('theme options are safe on legacy settings and independent of the floor',()=>{
    assert.equal(stageOptions().theme,'none');
    const cfg=stageOptions({theme:'rain',background:'image',image:'file:///tmp/sample.png',
        themeStrength:200,themeSpeed:-1,grid:false,checker:false});
    assert.equal(cfg.theme,'rain');
    assert.equal(cfg.background,'image');
    assert.equal(cfg.themeStrength,100);
    assert.equal(cfg.themeSpeed,10);
    assert.ok(!cfg.grid&&!cfg.checker);
    assert.equal(stageOptions({theme:'unknown'}).theme,'none');
});

test('switching, reconfiguration, movement and cleanup of each theme',()=>{
    const gradient={addColorStop(){}};
    const ctx=new Proxy({}, {get:()=>()=>gradient});
    const doc=globalThis.document;
    globalThis.document={createElement:()=>({getContext:()=>ctx})};
    try{
        const fx=new StageThemes(new Scene(),()=>.4);
        const camera=new PerspectiveCamera();
        camera.position.set(22,1.7,-30);
        for(const [theme] of THEMES.slice(1)){
            const settings=stageOptions({theme,themeStrength:50,themeSpeed:200});
            fx.configure(settings,true);
            const mesh=fx.main;
            fx.configure(settings,true);
            assert.equal(fx.main,mesh);
            fx.tick(camera,.1);
            assert.equal(fx.time,.2);
            assert.ok(mesh.count>0 && mesh.count<=mesh.instanceMatrix.count/2);
            assert.ok(mesh.instanceMatrix.array.every(Number.isFinite));
            if(theme==='stars'){
                fx.next=0;fx.tick(camera,.1);
                assert.equal(fx.extra.count,1);
            }
            let disposed=false;
            mesh.addEventListener('dispose',()=>{disposed=true;});
            fx.configure(settings,false);
            assert.ok(disposed);
            assert.equal(fx.root.children.length,0);
            assert.equal(fx.background,null);
            assert.equal(fx.root.visible,false);
        }
    }finally{globalThis.document=doc;}
});
