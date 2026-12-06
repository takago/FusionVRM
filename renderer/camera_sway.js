// Visual-only orbit offset; never modify the saved/manual camera direction.
export const SWAY_DEGREES = 6;
export function swayTarget(time, enabled) {
    return enabled ? SWAY_DEGREES * (.8 * Math.sin(time * 2 * Math.PI / 10) + .2 * Math.sin(time * 2 * Math.PI / 13.7)) : 0;
}
export function advanceSway(current, time, dt, enabled) {
    return current + (swayTarget(time, enabled) - current) * (1 - Math.exp(-Math.max(0, dt) * 4));
}
