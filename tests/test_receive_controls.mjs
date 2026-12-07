import assert from 'node:assert/strict';
import {buttonMaskRect} from '../renderer/receive_controls.js';
assert.deepEqual(buttonMaskRect({left:100,top:200,right:126,bottom:226},400,600,100,150),[25,50,7,7]);
assert.deepEqual(buttonMaskRect({left:-5,top:590,right:15,bottom:620},400,600,100,150),[0,147,4,3]);
assert.equal(buttonMaskRect({left:401,top:200,right:426,bottom:226},400,600,100,150),null);
assert.equal(buttonMaskRect(null,400,600,100,150),null);
console.log('receive controls OK');
