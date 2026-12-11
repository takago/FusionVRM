// Pure helpers shared with tests. All distances are in world metres.
export const GRID_SIZE=10;
export function inFloor(x,z,size=GRID_SIZE){return Number.isFinite(x)&&Number.isFinite(z)&&Math.abs(x)<=size/2&&Math.abs(z)<=size/2;}
