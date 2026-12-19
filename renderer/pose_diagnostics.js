// Passive counters. Never drive simulation or send a synthetic pose.
export class PoseDiagnostics {
    constructor(now) {
        this.start=now;this.lastTick=null;this.lastSample=null;this.tickCount=0;this.drawCount=0;this.sampleCount=0;this.wireCount=0;this.phase="waiting";this.reset();
    }
    reset(){this.ticks=0;this.draws=0;this.samples=0;this.attempts=0;this.sampleErrors=0;this.reportErrors=0;this.tickGap=0;this.sampleGap=0;this.lastError=null;}
    tick(now){if(this.lastTick!==null)this.tickGap=Math.max(this.tickGap,now-this.lastTick);this.lastTick=now;this.ticks++;this.tickCount++;}
    draw(){this.draws++;this.drawCount++;}
    attempt(){this.attempts++;}
    sample(now){if(this.lastSample!==null)this.sampleGap=Math.max(this.sampleGap,now-this.lastSample);this.lastSample=now;this.samples++;this.sampleCount++;}
    wire(){this.wireCount++;}
    probe(now,context){const age=t=>t===null?null:Math.round(Math.max(0,now-t));return {tick_count:this.tickCount,draw_count:this.drawCount,sample_count:this.sampleCount,wire_count:this.wireCount,last_tick_age_ms:age(this.lastTick),last_sample_age_ms:age(this.lastSample),phase:this.phase,...context};}
    error(phase,error){if(phase==='sample')this.sampleErrors++;else this.reportErrors++;this.lastError=phase+':'+(error?.name||'Error');}
    report(now,context){const seconds=(now-this.start)/1000;if(seconds<1)return null;const rate=n=>Math.round(n/seconds*10)/10;
        const result={seconds:Math.round(seconds*1000)/1000,tick_fps:rate(this.ticks),draw_fps:rate(this.draws),sample_fps:rate(this.samples),sample_attempts:this.attempts,sample_errors:this.sampleErrors,report_errors:this.reportErrors,tick_gap_ms:Math.round(this.tickGap),sample_gap_ms:Math.round(this.sampleGap),last_error:this.lastError,...context};
        this.start=now;this.reset();return result;}
}
