import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRealtimeStatus} from '../renderer/realtime_status.js';

test('head-up display retains the full label during fade-out and remains visible during a long turn',()=>{
  class Element {
    constructor(){this.children=[];this.style={};this.dataset={};this.textContent='';this.offsetWidth=160;this.offsetHeight=40;
      const values=new Set();this.classList={add:k=>values.add(k),remove:k=>values.delete(k),contains:k=>values.has(k)};}
    append(...children){this.children.push(...children);} setAttribute(){}
  }
  globalThis.document={createElement:()=>new Element(),body:new Element()};
  globalThis.innerWidth=800;globalThis.innerHeight=600;
  const view=createRealtimeStatus(), hud=document.body.children[0], label=hud.children[0].children[0];
  assert.equal(hud.children.length,1); // no elapsed-time element
  view.pose('右腕を上げている');view.update({x:400,y:200},.016);
  assert.equal(label.textContent,'右腕を上げている');
  view.set('listen');view.update({x:400,y:200},.016);
  assert.equal(label.textContent,'聴いています');
  view.set('');view.update({x:400,y:200},.016);
  assert.equal(label.textContent,'右腕を上げている');
  view.update(null,.016);assert.ok(!hud.classList.contains('visible'));
  view.pose('');
  view.set('board',2);view.update({x:400,y:200},.016);
  assert.equal(label.textContent,'ボードの内容を作成中');assert.ok(hud.classList.contains('visible'));
  view.set('board',300);view.update({x:400,y:200},.016);assert.ok(hud.classList.contains('visible'));
  view.set('');assert.ok(!hud.classList.contains('visible'));assert.equal(label.textContent,'ボードの内容を作成中');
  view.update({x:400,y:200},.016);assert.equal(label.textContent,'ボードの内容を作成中');
  view.set('think',0);view.update({x:400,y:200},.016);assert.ok(!hud.classList.contains('visible'));
});

test('thinking phrases stay stable, avoid consecutive repeats, and preserve specific status labels',()=>{
  const view=createRealtimeStatus(()=>0),hud=document.body.children.at(-1),label=hud.children[0].children[0];
  view.set('think',2);assert.equal(label.textContent,'うーん');
  view.set('think',30);assert.equal(label.textContent,'うーん');
  view.set('');assert.equal(label.textContent,'うーん');
  view.set('think',2);assert.equal(label.textContent,'えーと');
  view.set('board_read',3);assert.equal(label.textContent,'ボードの内容を確認中');
  view.set('motion',4);assert.equal(label.textContent,'モーションを生成中');
  view.set('answer',5);assert.equal(label.textContent,'回答を準備中');
  view.set('retry',0);assert.equal(label.textContent,'やり直しています');
  view.set('error');assert.equal(label.textContent,'応答エラー');
});

test('status font scales gently and remains readable',async()=>{
  const {statusFontSize}=await import('../renderer/realtime_status.js');
  assert.equal(statusFontSize(60),18);
  assert.equal(statusFontSize(1),11);
  assert.equal(statusFontSize(1000),28);
  assert.ok(statusFontSize(30)<statusFontSize(60));
  assert.ok(statusFontSize(120)>statusFontSize(60));
});

test('comic message is plain text, survives status clear, expires, and recognition appears immediately',()=>{
  let now=1000;
  const view=createRealtimeStatus(()=>0,()=>now),hud=document.body.children.at(-1),label=hud.children[0].children[0];
  const anchor={x:400,y:200,headPixels:60};
  view.set('listen',0);view.update(anchor,.016);assert.ok(hud.classList.contains('visible'));assert.equal(label.textContent,'聴いています');
  view.set('recognize',0);view.update(anchor,.016);assert.ok(hud.classList.contains('visible'));assert.equal(label.textContent,'音声を認識中');
  view.set('think',2);view.message('ガーン！',5,'comic');view.update(anchor,.016);
  assert.equal(label.textContent,'ガーン！');assert.equal(hud.dataset.phase,'comic');assert.ok(hud.classList.contains('visible'));
  view.set('');view.update(anchor,.016);assert.ok(hud.classList.contains('visible'));
  now+=5000;view.update(anchor,.016);assert.ok(!hud.classList.contains('visible'));
  view.message('<b>文字</b>',2,'summary');view.update(anchor,.016);assert.equal(label.textContent,'<b>文字</b>');
  view.set('error');view.update(anchor,.016);assert.equal(hud.dataset.phase,'error');
  assert.throws(()=>view.message('x'.repeat(41),5,'normal'));
});

test('hover counts and proactive notices preserve listening and error priority',()=>{
  const view=createRealtimeStatus(()=>0),hud=document.body.children.at(-1),label=hud.children[0].children[0],anchor={x:400,y:200,headPixels:60};
  view.set('think',4);view.hover('受信中：128 文字');view.update(anchor,.016);assert.equal(label.textContent,'受信中：128 文字');
  view.notice('通知を保留中（2件）');view.update(anchor,.016);assert.equal(label.textContent,'通知を保留中（2件）');
  view.set('listen');view.update(anchor,.016);assert.equal(label.textContent,'聴いています');assert.equal(hud.children[0].children[2].textContent,'通知を保留中（2件）');
  view.set('error');view.update(anchor,.016);assert.equal(label.textContent,'応答エラー');
  view.set('think',4);view.notice('');view.hover('');view.update(anchor,.016);assert.equal(label.textContent,'えーと');
});

test('camera activity is text, and does not displace listening or errors',()=>{
  const view=createRealtimeStatus(()=>0),hud=document.body.children.at(-1),label=hud.children[0].children[0],anchor={x:400,y:200,headPixels:60};
  view.set('think',4);view.activity('撮影中');view.update(anchor,.016);assert.equal(label.textContent,'撮影中');
  view.set('listen');view.update(anchor,.016);assert.equal(label.textContent,'聴いています');assert.equal(hud.children[0].children[2].textContent,'撮影中');
  view.set('error');view.update(anchor,.016);assert.equal(label.textContent,'応答エラー');
  view.activity('');view.set('think',4);view.update(anchor,.016);assert.equal(label.textContent,'えーと');
});

test('rest remarks expire and yield to conversation, notifications and movement',()=>{
    let now=0;
    const v=createRealtimeStatus(()=>0,()=>now),hud=document.body.children.at(-1),label=hud.children[0].children[0];
    const draw=(rest=true)=>v.update({x:400,y:200,headPixels:60},.016,rest);
    assert.ok(v.showRemark('ちょっと休憩'));draw();assert.equal(label.textContent,'ちょっと休憩');
    now=2500;draw();assert.ok(!hud.classList.contains('visible'));
    v.showRemark('休憩');draw(false);draw();assert.ok(!hud.classList.contains('visible'));
    v.showRemark('休憩');v.set('listen');draw();assert.equal(label.textContent,'聴いています');
    v.set('');draw();assert.ok(!hud.classList.contains('visible'));
    v.notice('通知');assert.equal(v.showRemark('休憩'),false);draw();assert.equal(label.textContent,'通知');
    v.notice('');v.message('優先');assert.equal(v.showRemark('休憩'),false);draw();assert.equal(label.textContent,'優先');
});
