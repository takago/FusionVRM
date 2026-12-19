import test from 'node:test';
import assert from 'node:assert/strict';
import {DirectorFade} from '../renderer/director_fade.js';
function fixture(){
    let now=0,serial=0;const jobs=new Map(),events=[];
    const advance=ms=>{const end=now+ms;while(true){const entry=[...jobs].sort((a,b)=>a[1].at-b[1].at)[0];if(!entry||entry[1].at>end)break;const [id,job]=entry;jobs.delete(id);now=job.at;job.fn();}now=end;};
    const fade=new DirectorFade({opacity:(...v)=>events.push(['opacity',...v]),apply:v=>events.push(['scene',v]),clock:v=>events.push(['clock',v]),schedule:(fn,ms)=>{const id=++serial;jobs.set(id,{at:now+ms,fn});return id;},cancel:id=>jobs.delete(id)});
    return {fade,advance,events,jobs};
}
test('scene swaps at darkness, clock is buffered, and fade ends at 1s',()=>{
    const {fade,advance,events,jobs}=fixture();fade.setScene('song',true);fade.setClock({seconds:0});fade.setClock({seconds:.1});advance(499);
    assert.deepEqual(events,[['opacity',1]]);advance(1);assert.deepEqual(events,[['opacity',1],['scene','song'],['clock',{seconds:.1}],['opacity',0]]);advance(500);assert.equal(fade.phase,'idle');assert.equal(jobs.size,0);
});
test('end clears the scene at darkness; regular edits do not fade',()=>{
    const {fade,advance,events}=fixture();fade.setScene('edit');assert.deepEqual(events,[['scene','edit']]);fade.setScene(null,true);advance(500);assert.deepEqual(events.slice(1),[['opacity',1],['scene',null],['opacity',0]]);
});
test('superseded requests never install an old scene',()=>{
    const {fade,advance,events,jobs}=fixture();fade.setScene('first',true);advance(100);fade.setScene('second',true);fade.setClock({seconds:2});advance(400);assert.deepEqual(events,[['opacity',1],['scene','second'],['clock',{seconds:2}],['opacity',0]]);fade.setScene(null,true);advance(1000);assert.equal(jobs.size,0);assert.deepEqual(events.filter(e=>e[0]==='scene'),[['scene','second'],['scene',null]]);
});
test('leaving Studio cancels timers and immediately removes darkness',()=>{
    const {fade,advance,events,jobs}=fixture();fade.setScene('next',true);fade.setClock({seconds:1});fade.reset();advance(2000);assert.deepEqual(events,[['opacity',1],['scene','next'],['clock',{seconds:1}],['opacity',0,true]]);assert.equal(jobs.size,0);
});
test('failure while switching still clears darkness',()=>{
    const {fade,advance,events}=fixture();fade.apply=()=>{throw Error('scene error')};fade.setScene('bad',true);assert.throws(()=>advance(500));assert.deepEqual(events,[['opacity',1],['opacity',0]]);advance(500);assert.equal(fade.phase,'idle');
});
