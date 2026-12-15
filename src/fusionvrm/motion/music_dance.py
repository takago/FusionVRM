"""Select a dance instruction per music clip without changing the incoming pose."""
import math
import random

MUSIC_PROMPT = 'A person dances energetically in place to the music.'
MOVES = {
    'rhythm': 'Bounce to the beat, pumping both arms and shifting weight between the feet.',
    'step': 'Take two lively steps to the left and two back to the right, swinging both arms.',
    'wave': 'Step in place and sweep both arms in wide waves from side to side overhead.',
    'reach': 'Reach high with alternating arms while lifting the opposite heel to the beat.',
    'swing': 'Swing the hips from side to side and sweep the arms in the opposite direction.',
    'clap': 'Step side to side and clap rhythmically, alternating chest level and overhead.',
    'turn': 'Twist the torso left and right with broad arm swings, then face forward again.',
    'cheer': 'March in place and throw both hands high in the air several times to cheer.',
}
RECOVERY = {
    'rise': 'A dancer smoothly stands tall, straightens both legs and sweeps both arms up, then keeps stepping lightly in place.',
    'stretch': 'A dancer rises to full height, extends both legs and opens both arms wide, then sways upright to the beat.',
}


def posture(pose):
    """Canonical VRMA offsets and knee bend excluding local Y twist."""
    def knee(side):
        x, _, z, _ = pose.get('rotations', {}).get(side+'LowerLeg', (0, 0, 0, 1))
        return round(math.degrees(math.acos(max(-1., min(1., 1-2*(x*x+z*z))))), 2)
    return dict(hip_delta_cm=round(100*pose.get('hipsOffset', (0, 0, 0))[1], 2),
                left_knee_deg=knee('left'), right_knee_deg=knee('right'))


class Dance:
    def __init__(self):
        self.remaining = []
        self.last = None

    def choose(self, pose):
        p = posture(pose)
        low = p['hip_delta_cm'] <= -5
        bent = min(p['left_knee_deg'], p['right_knee_deg']) >= 40
        if low or bent:
            move = 'stretch' if self.last == 'rise' else 'rise'
            prompt = RECOVERY[move]
        else:
            if not self.remaining:
                self.remaining = list(MOVES)
            move = random.choice([m for m in self.remaining if m != self.last])
            self.remaining.remove(move)
            prompt = f'{MUSIC_PROMPT} {MOVES[move]} Finish standing tall.'
        self.last = move
        return prompt, dict(move=move, low=low, bent=bent, **p)
