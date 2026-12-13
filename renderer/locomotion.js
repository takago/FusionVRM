import {createProceduralHuman} from 'three-procedural-locomotion';
import {createVrmRig} from './walk-rig.js';
import {walkingSpeed} from './stage_input.js';
import {createWalkFrame} from './walk-frame.js';

// Initialize the engine in its rest coordinate system, exactly as in
// VRM-Walk-Test. Never seed its model with an already rotated avatar root.
export function createWalker(vrm, root, scene, floor, options={}) {
    const frame=createWalkFrame(root.position,root.quaternion);
    const rig=createVrmRig(vrm,root);
    scene.add(rig.proxy);
    rig.proxy.updateMatrixWorld(true);
    let human;
    try {
        human=createProceduralHuman({model:rig.proxy,mapping:rig.mapping,ground:[floor],forward:rig.forward,config:{turnSpeed:120,...(options.walkSpeed?{walkSpeed:options.walkSpeed}:{})}});
    } catch(e) {scene.remove(rig.proxy);throw e;}
    let arrived=false,manual=false,heading=0,back=false,braking=false,brakeTime=0;
    human.on('arrive',()=>{arrived=true;});
    return {
        moveTo(point){manual=false;braking=false;arrived=false;human.moveTo(frame.toLocal(point),{run:false,avoid:false});},
        drive(turn,forward,run,dt){
            braking=false;brakeTime=0;
            if(!manual){heading=human.heading;back=false;manual=true;arrived=false;}
            // The engine takes a nonnegative speed: reverse by turning around once.
            if(forward && (forward<0)!==back){heading+=Math.PI;back=forward<0;}
            heading-=turn*2.1*dt;
            human.targetHeading=heading;human.targetSpeed=walkingSpeed(turn,forward,run);
        },
        brake(){if(manual&&!braking){braking=true;brakeTime=0;human.targetSpeed=0;human.targetHeading=human.heading;}},
        update(dt){
            human.update(dt);
            root.position.copy(frame.toWorld(rig.proxy.position));
            root.quaternion.copy(frame.toWorldRotation(rig.proxy.quaternion));
            for(const {source,clone} of rig.pairs){source.position.copy(clone.position);source.quaternion.copy(clone.quaternion);}
            root.updateMatrixWorld(true);
            if(braking){brakeTime+=dt;if(brakeTime>.25&&human.speed<.035)return true;}
            return !manual&&arrived;
        },
        dispose(){try{human.stop();human.dispose();}finally{scene.remove(rig.proxy);}}
    };
}
