#!/usr/bin/env python3
"""Compare ARDY get-up generation with and without a target pose."""
import argparse, base64, json, math
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

BONES = ('hips spine chest upperChest neck head leftShoulder leftUpperArm leftLowerArm leftHand rightShoulder rightUpperArm rightLowerArm rightHand leftUpperLeg leftLowerLeg leftFoot rightUpperLeg rightLowerLeg rightFoot').split()

def quat(x=0,y=0,z=0):
    a,b,c=[math.radians(v)/2 for v in (x,y,z)]
    u,v,w=math.cos(a),math.cos(b),math.cos(c)
    p,q,r=math.sin(a),math.sin(b),math.sin(c)
    return [p*v*w+u*q*r,u*q*w-p*v*r,u*v*r+p*q*w,u*v*w-p*q*r]

def pose(tilt=0):
    r={b:quat() for b in BONES}
    r['leftUpperArm']=quat(z=-80); r['rightUpperArm']=quat(z=80)
    r['hips']=quat(x=tilt)
    return {'rotations':r,'hipsOffset':[0,-0.72 if tilt else 0,0]}

def request(url,body,args):
    headers={'Content-Type':'application/json'}
    if args.token: headers['Authorization']='Bearer '+args.token
    try:
        with urlopen(Request(url,data=json.dumps(body).encode(),headers=headers),timeout=args.timeout) as f: return f.read()
    except HTTPError as e:
        raise RuntimeError(f'HTTP {e.code}: {e.read().decode(errors="replace")}') from e

def decode_stream(raw):
    spec = {'tracks': {}, 'hips': []}
    for line in raw.splitlines():
        if not line.startswith(b'data:'):
            continue
        if line[5:].strip() == b'[DONE]':
            break
        event = json.loads(line[5:])
        if event['type'] == 'meta':
            spec['poseConstraints'] = event['poseConstraints']
            spec['fps'] = event['fps']
        elif event['type'] == 'chunk':
            spec['hips'].extend(event['hips'])
            for bone, keys in event['tracks'].items():
                spec['tracks'].setdefault(bone, []).extend(keys)
        elif event['type'] == 'final':
            return spec, base64.b64decode(event['vrma_base64'], validate=True)
        elif event['type'] == 'error':
            raise RuntimeError(event['error'])
    raise RuntimeError('Missing final VRMA')


def verify(spec,p,index):
    errors=[]
    for bone in BONES:
        q=quat(*spec['tracks'][bone][index]['r'])
        dot=abs(sum(a*b for a,b in zip(q,p['rotations'][bone])))
        errors.append(math.degrees(2*math.acos(min(1,dot))))
    d=math.dist(spec['hips'][index]['p'],p['hipsOffset'])
    print(f'  endpoint {index}: max angular error {max(errors):.4f} deg, hip error {d:.6f} m',flush=True)
    return max(errors)<=.1 and d<=.001

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--url',default='http://127.0.0.1:28003/v1')
    ap.add_argument('--token'); ap.add_argument('--duration',type=float,default=6)
    ap.add_argument('--timeout',type=float,default=300)
    ap.add_argument('--case',choices=['A','B','C','all'],default='all')
    ap.add_argument('--output-dir',type=Path,default=Path('getup-tests'))
    args=ap.parse_args(); args.output_dir.mkdir(parents=True,exist_ok=True)
    cases=[('A',-90,False,'Lying flat on the back, roll or sit up, plant the feet, and naturally stand upright with arms relaxed at the sides.'),('B',-90,True,'Lying flat on the back, roll or sit up, plant the feet, and naturally stand upright with arms relaxed at the sides.'),('C',90,True,'Lying face down, push up with the hands, bring the knees and feet underneath the body, and naturally stand upright with arms relaxed at the sides.')]
    failed=False
    for name,tilt,target,prompt in cases:
        if args.case not in ('all',name): continue
        print(f'Case {name}',flush=True)
        initial=pose(tilt); final=pose()
        body={'model':'ardy','stream':True,'response_format':'vrma','input':prompt,'duration':args.duration,'initialPose':initial}
        if target: body['targetPose']=final
        base=args.output_dir/name
        base.with_suffix('.request.json').write_text(json.dumps(body,indent=2))
        try:
            spec,data=decode_stream(request(args.url.rstrip('/')+'/motions/generations',body,args))
            base.with_suffix('.json').write_text(json.dumps(spec,indent=2))
            print('  constraints:',spec.get('poseConstraints'),flush=True)
            if spec.get('poseConstraints') != {'initial':True, 'target':target, 'method':'ardy-fullbody'}: raise RuntimeError('pose-conditioned engine response missing')
            ok=verify(spec,initial,0)
            if target: ok=verify(spec,final,-1) and ok
            else:
                print('  final hips:',spec['hips'][-1]['p'],'rotation:',spec['tracks']['hips'][-1]['r'],flush=True)
            if data[:4]!=b'glTF': raise RuntimeError('invalid VRMA')
            base.with_suffix('.vrma').write_bytes(data)
            print('  saved:',base.with_suffix('.vrma'),flush=True)
            if not ok: failed=True
        except Exception as e:
            print('  ERROR:',e,flush=True); failed=True
    return int(failed)

if __name__=='__main__': raise SystemExit(main())
