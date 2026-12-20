// One simulation clock shared by the normal timer and a Qt-assisted pulse.
// No catch-up burst: a delayed callback advances only a bounded real delta.
export class SimulationClock {
    constructor(update, now=performance.now()) {
        this.update=update;this.last=now;this.running=false;
    }
    step(now, assisted=false) {
        const elapsed=now-this.last;
        // Qt only assists when normal updates are late; neither source can
        // advance the clock twice for the same time interval.
        if(this.running||!Number.isFinite(elapsed)||elapsed<(assisted?20:8))return false;
        this.last=now;this.running=true;
        try{this.update(now,Math.min(elapsed/1000,.05));}
        finally{this.running=false;}
        return true;
    }
}
