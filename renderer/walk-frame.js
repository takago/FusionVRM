// The locomotion frame is fixed for a walking session. Its origin is the
// avatar's starting position and its axes follow the starting rotation.
// The avatar root only undergoes horizontal translation and yaw during walking;
// the unbounded flat floor is shared by these two coordinate frames.
export function createWalkFrame(position,rotation){
    const origin=position.clone(), orientation=rotation.clone().normalize();
    const inverse=orientation.clone().invert();
    return {
        toLocal(point){return point.clone().sub(origin).applyQuaternion(inverse);},
        toLocalDirection(direction){return direction.applyQuaternion(inverse);},
        toWorld(point){return point.clone().applyQuaternion(orientation).add(origin);},
        toWorldRotation(q){return orientation.clone().multiply(q).normalize();}
    };
}
