import {test} from 'node:test';
import assert from 'node:assert/strict';
import {FacialAnimation} from '../renderer/facial_animation.js';
function frame(f,t,dt=.05,auto=false,animated=()=>false){const values={};f.update(t,dt,auto,animated,(n,v)=>{values[n]=v});return values;}
test('independent facial state and explicit expression',()=>{const a=new FacialAnimation(),b=new FacialAnimation();a.setExpression('happy',.3);assert.equal(frame(a,0).happy,.3);assert.equal(frame(b,0).happy,undefined);assert.equal(frame(a,0,.05,false,n=>n==='happy').happy,undefined);});
test('emotion fade, hold, decay and reset',()=>{const f=new FacialAnimation();f.changeEmotion('happy',1,1,1,1,0);assert.equal(frame(f,.5).happy,.5);assert.equal(frame(f,2).happy,1);assert.equal(frame(f,2.5).happy,.5);assert.equal(frame(f,3).happy,0);assert.equal(f.active,false);f.setExpression('happy',.4);f.resetExpressions();assert.equal(frame(f,4).happy,undefined);});
test('mouth smoothing, timeout and model reset preserve legacy audio state',()=>{const f=new FacialAnimation();f.setMouth(1,0);assert.equal(frame(f,.05,.05).aa,.9);f.resetExpressions();assert.equal(f.mouthTarget,1);assert.ok(frame(f,.2,.05).aa<.1);assert.equal(f.mouthTarget,0);});
test('explicit blink and mouth remain lower bounds',()=>{const f=new FacialAnimation();f.setExpression('blink',.5);f.setExpression('aa',.4);const v=frame(f,0,.05,true);assert.equal(v.blink,.5);assert.equal(v.aa,.4);});
