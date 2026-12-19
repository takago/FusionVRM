// Pure declarative timeline. Numeric and colour fields interpolate; structure
// changes at key boundaries. Cumulative partial keys are compiled only once.
const clone = v => JSON.parse(JSON.stringify(v));
export function compileTimeline(scene){
    let current=clone(scene.base);const keys=[{at:0,state:current}];
    for(const key of scene.timeline){
        current={...current};
        for(const [name,value] of Object.entries(key.set))current[name]=name==='particles'?clone(value):{...current[name],...value};
        keys.push({at:key.at,state:current});
    }
    return keys;
}
export function sceneTime(scene,t){t=Math.max(0,t);return scene.loop?t%scene.duration:Math.min(t,scene.duration);}
function interpolate(a,b,f){
    if(typeof a==='number'&&typeof b==='number')return a+(b-a)*f;
    if(typeof a==='string'&&typeof b==='string'&&/^#[0-9a-f]{6}$/i.test(a)&&/^#[0-9a-f]{6}$/i.test(b)){
        return '#'+[1,3,5].map(i=>Math.round(parseInt(a.slice(i,i+2),16)*(1-f)+parseInt(b.slice(i,i+2),16)*f).toString(16).padStart(2,'0')).join('');
    }
    return a;
}
export function sampleTimeline(keys,t){
    let i=0;while(i+1<keys.length&&keys[i+1].at<=t)i++;
    const a=keys[i],b=keys[i+1];if(!b)return a.state;
    const f=(t-a.at)/(b.at-a.at);const out={};
    for(const [name,value] of Object.entries(a.state)){
        if(name==='particles'){
            const next=new Map(b.state.particles.map(p=>[p.id,p]));
            out.particles=value.map(p=>{const q=next.get(p.id);if(!q||q.svg!==p.svg)return p;return Object.fromEntries(Object.entries(p).map(([k,v])=>[k,k==='count'?Math.round(interpolate(v,q[k],f)):interpolate(v,q[k],f)]));});
        }else if(name==='motion')out[name]=value;
        else out[name]=Object.fromEntries(Object.entries(value).map(([k,v])=>[k,interpolate(v,b.state[name][k],f)]));
    }return out;
}

// The existing player produces 32 logarithmic spectrum bands. Aggregate them
// once per clock message, with a neutral fallback when analysis is unavailable.
export function audioLevels(rms,spectrum){
    const clamp=v=>Number.isFinite(v)?Math.max(0,Math.min(1,v)):0;
    const overall=clamp(rms);
    if(!Array.isArray(spectrum)||spectrum.length!==32)return {rms:overall,low:overall,mid:overall,high:overall};
    const mean=(a,b)=>spectrum.slice(a,b).reduce((sum,v)=>sum+clamp(v),0)/(b-a);
    return {rms:overall,low:mean(0,10),mid:mean(10,22),high:mean(22,32)};
}
