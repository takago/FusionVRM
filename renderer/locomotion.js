import {createProceduralHuman} from 'three-procedural-locomotion';
import {createVrmRig} from './walk-rig.js';
import {createWalkFrame} from './walk-frame.js';

// Initialize the engine in its rest coordinate system, exactly as in
// VRM-Walk-Test. Never seed its model with an already rotated avatar root.
export function createWalker(vrm, root, scene, floor) {
    const frame=createWalkFrame(root.position,root.quaternion);
    const rig=createVrmRig(vrm,root);
    scene.add(rig.proxy);
    rig.proxy.updateMatrixWorld(true);
    let human;
    try {
        human=createProceduralHuman({model:rig.proxy,mapping:rig.mapping,ground:[floor],forward:rig.forward,config:{turnSpeed:120}});
    } catch(e) {scene.remove(rig.proxy);throw e;}
    let arrived=false;
    human.on('arrive',()=>{arrived=true;});
    return {
        moveTo(point){arrived=false;human.moveTo(frame.toLocal(point),{run:false,avoid:false});},
        update(dt){
            human.update(dt);
            root.position.copy(frame.toWorld(rig.proxy.position));
            root.quaternion.copy(frame.toWorldRotation(rig.proxy.quaternion));
            for(const {source,clone} of rig.pairs){source.position.copy(clone.position);source.quaternion.copy(clone.quaternion);}
            root.updateMatrixWorld(true);
            return arrived;
        },
        dispose(){try{human.stop();human.dispose();}finally{scene.remove(rig.proxy);}}
    };
}
