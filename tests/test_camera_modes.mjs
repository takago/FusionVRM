import test from 'node:test';
import assert from 'node:assert/strict';
import {Object3D, PerspectiveCamera, SkinnedMesh, Vector3} from 'three';
import {CameraDirector} from '../renderer/camera_modes.js';

function rig(eyes=true) {
    const scene = new Object3D(), head = new Object3D(), bones = {head};
    scene.add(head);
    const mesh = new SkinnedMesh();
    head.position.y = 1.5;
    if (eyes) for(const [name,x] of [['leftEye',.03],['rightEye',-.03]]) {
        const eye = bones[name] = new Object3D();
        head.add(eye);
        eye.position.set(x,.05,.06);
    }
    const director = new CameraDirector(), camera = new PerspectiveCamera();
    let count = 0;
    director.bind({scene,humanoid:{getRawBoneNode:name=>bones[name]},
        firstPerson:{setup(){count++;scene.add(mesh)},firstPersonOnlyLayer:9,thirdPersonOnlyLayer:10}},1.7);
    return {director,camera,head,mesh,count:()=>count};
}

test('eye center, asymmetric viewport, visibility and repeated selection',()=>{
    const {director:d,camera:c,mesh,count} = rig();
    assert.equal(mesh.frustumCulled,true);
    d.select('fps',c);
    assert.equal(mesh.frustumCulled,false);
    d.firstPerson(c,.016,2000,1000,{x:1000,y:0,width:1000,height:1000});
    assert.ok(c.layers.isEnabled(9) && !c.layers.isEnabled(10));
    assert.ok(Math.abs(c.position.y-1.55)<1e-6);
    assert.ok(Math.abs(new Vector3(0,1.55,2).project(c).x-.5)<1e-6);
    d.select('free',c);
    assert.ok(c.layers.isEnabled(10) && !c.layers.isEnabled(9));
    d.select('fps',c);
    assert.equal(count(),1);
});

test('fallback eye, limits and horizon during inversion',()=>{
    const {director:d,camera:c,head} = rig(false);
    d.select('fps',c);
    d.look(0,0,500);
    d.firstPerson(c,.016,800,600);
    assert.ok(c.position.y>1.5 && Math.abs(c.fov-45)<1e-6);
    head.rotation.set(0,1,Math.PI);
    d.firstPerson(c,.1,800,600);
    assert.ok(c.getWorldDirection(new Vector3()).z>.999);
    assert.ok(c.layers.isEnabled(0));
});

test('rear, quarter orbit and live shots around displaced pivot',()=>{
    const {director:d,camera:c} = rig();
    const pivot = new Vector3(3,1,5);
    for(const [mode,dt,x,z] of [['tps',1,3,3],['orbit',15,5,5],['live',32,3,7]]) {
        c.position.set(3,1,7);
        c.lookAt(pivot);
        d.select(mode,c);
        d.external(c,dt,pivot,0);
        assert.ok(c.position.distanceTo(new Vector3(x,1,z))<1e-6);
    }
});
