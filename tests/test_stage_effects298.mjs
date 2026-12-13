import test from 'node:test';
import assert from 'node:assert/strict';
import {MovementTrail,FootContact} from '../renderer/stage_effects.js';
test('trail records only meaningful horizontal displacement',()=>{
    const t=new MovementTrail(3);
    assert.equal(t.sample(0,0),false);assert.equal(t.sample(.01,0),false);
    assert.equal(t.sample(.1,0),true);assert.equal(t.count,1);
    assert.ok(Math.abs(t.positions[3]-.1)<1e-6);
    assert.equal(t.sample(.1,0),false);
});
test('trail has bounded memory and does not join teleport or invalid positions',()=>{
    const t=new MovementTrail(2),buf=t.positions;
    for(let i=0;i<10;i++)t.sample(i*.1,0);
    assert.equal(t.count,2);assert.equal(t.positions,buf);assert.equal(buf.length,12);
    assert.equal(t.sample(10,0),false);assert.equal(t.sample(NaN,0),false);
    assert.equal(t.sample(12,0),false);assert.equal(t.sample(12.1,0),true);
    t.clear();assert.equal(t.count,0);assert.equal(t.sample(1,2),false);
});
test('one footstep per lift and descent, none at rest',()=>{
    const f=new FootContact(.10);
    const heights=[.10,.103,.14,.17,.15,.13,.115,.10,.10,.11,.10];
    assert.equal(heights.filter(y=>f.sample(y,.04)).length,1);
    assert.equal([.14,.17,.14,.11,.1].filter(y=>f.sample(y,.05)).length,1);
});
test('foot contact is independent per foot and ignores minor jitter',()=>{
    const l=new FootContact(.1),r=new FootContact(.1);
    for(const h of [.1,.11,.099,.116,.10])assert.equal(l.sample(h,.03),false);
    assert.equal(l.sample(.16,.03),false);assert.equal(l.sample(.11,.03),true);
    assert.equal(r.sample(.1,.03),false);assert.equal(r.sample(.16,.03),false);assert.equal(r.sample(.11,.03),true);
});
