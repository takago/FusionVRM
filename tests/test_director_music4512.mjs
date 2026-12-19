import {test} from 'node:test';
import assert from 'node:assert/strict';
import {audioLevels} from '../renderer/director_timeline.js';

test('music bands are independent and bounded',()=>{
    const spectrum=[...Array(10).fill(.2),...Array(12).fill(.5),...Array(10).fill(.9)];
    const a=audioLevels(.3,spectrum);
    assert.equal(a.rms,.3);
    assert.ok(Math.abs(a.low-.2)<1e-12);
    assert.equal(a.mid,.5);
    assert.ok(Math.abs(a.high-.9)<1e-12);
    assert.deepEqual(audioLevels(2,Array(32).fill(-1)),{rms:1,low:0,mid:0,high:0});
});
test('audio analysis unavailable or stopped uses the existing RMS fallback',()=>{
    assert.deepEqual(audioLevels(.2,[]),{rms:.2,low:.2,mid:.2,high:.2});
    assert.deepEqual(audioLevels(0,undefined),{rms:0,low:0,mid:0,high:0});
});
