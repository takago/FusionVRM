// The offset affects the rendered eye and target only, never the saved yaw.
export const SWAY_DEGREES = 6;
export const SWAY_DEFAULTS = Object.freeze({enabled:true,stage:false,degrees:SWAY_DEGREES,period:10});

export function swayAllowed(options, stage, busy, sinceInputMs) {
    return options.enabled && (!stage || options.stage) && !busy && sinceInputMs >= 2000;
}

export function swayTarget(time, enabled, options=SWAY_DEFAULTS) {
    const phase = time * 2 * Math.PI / options.period;
    return enabled ? options.degrees * (.8 * Math.sin(phase) + .2 * Math.sin(phase / 1.37)) : 0;
}
export function advanceSway(current, time, dt, enabled, options=SWAY_DEFAULTS) {
    return current + (swayTarget(time, enabled, options) - current) * (1 - Math.exp(-Math.max(0, dt) * 4));
}
