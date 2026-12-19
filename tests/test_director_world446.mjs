import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const code=readFileSync(new URL('../renderer/director_layer.js',import.meta.url),'utf8');
const update=runInNewContext('('+code.slice(code.indexOf('    update(position,camera,effectsFollow=true){')).trim().replace(/\n}$/,'').replace('update(position,camera,effectsFollow=true)','function(position,camera,effectsFollow=true)')+')',{T:{MathUtils:{degToRad:x=>x*Math.PI/180}},Math,Set,TAU:2*Math.PI});
function harness(){
 const color={set(){}};const pos=()=>({xyz:[],set(...args){this.xyz=args;},copy(){},distanceToSquared(){return 1;}});
 const floor={position:pos(),material:{uniforms:Object.fromEntries(['time','colorA','colorB','opacity','glow','shimmer','scale','rms'].map(k=>[k,{value:k.startsWith('color')?color:0}]))}};
 const sprite={position:pos(),quaternion:{copy(){}},rotateZ(){},scale:{set(){}},updateMatrix(){this.matrix=this.position.xyz.slice();}};
 const mesh={material:{color},instanceMatrix:{},setMatrixAt(_i,m){this.matrix=m;}};
 const state={floor:{enabled:true},lighting:{azimuth:0,elevation:45},background:{mode:'solid'},particles:[{id:'a',count:1,span:8,speed:1,sway:0,spin:0,size:1,audio:0}]};
 const light={position:pos(),color};const d={sample:()=>state,root:{},floor,sky:{position:pos(),material:{uniforms:{top:{value:color},bottom:{value:color}}}},scene:{},light,ambient:{color},under:{...light,target:{position:pos(),updateMatrixWorld(){}}},batches:new Map(),batch:(()=>{const batch={mesh,seeds:[[.2,.3,.4,.5,.6]]};return ()=>batch;})(),sprite,elapsed:1,rms:0};
 const camera={position:{x:10,y:2,z:12},quaternion:{}};return {d,state,floor,mesh,camera};}
test('world anchors stay fixed as avatar walks',()=>{
 const {d,state,floor,mesh,camera}=harness();state.floor.anchor='world';state.particles[0].anchor='world';
 update.call(d,{x:1,z:2},camera);const a=mesh.matrix.slice();assert.deepEqual(floor.position.xyz,[1,.006,2]);
 update.call(d,{x:4,z:5},camera);assert.deepEqual(floor.position.xyz,[1,.006,2]);assert.deepEqual(mesh.matrix,a);assert.equal(d.light.position.xyz[0],4);
});

test('floor follows avatar; emitted particle stays until next wrap',()=>{
 const {d,floor,mesh,camera}=harness();update.call(d,{x:1,z:2},camera);const a=mesh.matrix.slice();
 update.call(d,{x:2,z:3},camera);assert.deepEqual(floor.position.xyz,[2,.006,3]);assert.deepEqual(mesh.matrix,a);
 d.elapsed=4;update.call(d,{x:2,z:3},camera);assert.equal(mesh.matrix[0],a[0]+1);
});
test('fast movement replenishes particles; user override fixes all anchors',()=>{
 const {d,floor,mesh,camera}=harness();update.call(d,{x:1,z:2},camera);const a=mesh.matrix.slice();
 update.call(d,{x:21,z:22},camera);assert.equal(mesh.matrix[0],a[0]+20);
 update.call(d,{x:21,z:22},camera,false);assert.deepEqual(floor.position.xyz,[1,.006,2]);assert.deepEqual(mesh.matrix,a);
});
test('camera anchor follows horizontal camera, stationary particles follow directly',()=>{
 const {d,state,floor,mesh,camera}=harness();state.floor.anchor='camera';state.particles[0].anchor='camera';state.particles[0].speed=0;
 update.call(d,{x:1,z:2},camera);const a=mesh.matrix.slice();assert.deepEqual(floor.position.xyz,[10,.006,12]);
 camera.position.x=11;update.call(d,{x:1,z:2},camera);assert.equal(mesh.matrix[0],a[0]+1);assert.deepEqual(floor.position.xyz,[11,.006,12]);
});
