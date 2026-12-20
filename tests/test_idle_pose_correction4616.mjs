import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../renderer/avatar.js',import.meta.url),'utf8');
test('automatic corrective pose command has been removed',()=>{
    assert.ok(!source.includes("case 'correct_idle_pose'"));
    assert.ok(source.includes("case 'director_stand'")); // explicit scene end remains
});
