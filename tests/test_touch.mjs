import test from 'node:test';
import assert from 'node:assert/strict';
import {pickRegion,TouchDwell,contactCursor} from '../renderer/touch.js';
test('touch selects the nearest body segment, not empty space',()=>{
 const segments=[{region:'arm',a:{x:0,y:0,z:0},b:{x:10,y:0,z:0},radius:4},{region:'hand',a:{x:10,y:0,z:0},b:{x:10,y:0,z:0},radius:3,bias:-.08}];
 assert.equal(pickRegion(5,1,segments),'arm');assert.equal(pickRegion(10,0,segments),'hand');assert.equal(pickRegion(5,20,segments),null);
});
test('dwell, cooldown, and persistent contact',()=>{
 const d=new TouchDwell();assert.equal(d.update('head',0),null);assert.equal(d.update('head',499),null);assert.equal(d.update('head',500),'head');
 assert.equal(d.update('head',600,false),null);assert.equal(d.update('head',4000,true),null);assert.equal(d.update('head',5000),null);
 d.reset();assert.equal(d.update('hand',5100),null);assert.equal(d.update('hand',5600),'hand');
 d.update('face',5700);assert.equal(d.update('face',6200),null);assert.equal(d.update('face',8600),'face');
});
test('configured timing and busy state',()=>{
 const d=new TouchDwell(200,0);d.update('head',0,false);d.update('head',500,true);assert.equal(d.update('head',699),null);assert.equal(d.update('head',700),'head');
 d.configure(100,0);d.update('hand',701);assert.equal(d.update('hand',801),'hand');
});
test('cursor follows body, drag and floor independently of speech',()=>{
 assert.equal(contactCursor(true,false,true),'grab');assert.equal(contactCursor(false,true,false),'grabbing');assert.equal(contactCursor(false,false,true),'crosshair');assert.equal(contactCursor(false,false,false),'default');
});
