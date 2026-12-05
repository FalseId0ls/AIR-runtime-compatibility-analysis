#!/usr/bin/env python3
"""ArenaGuard unified patcher: smooth girder, A/D, 0, O/Q, P v3 and Guardian visibility.

Single-file, Python 3 standard-library only. No intermediate SWFs or patcher
scripts required. The private-namespace resolution is class-scoped to avoid
ActionScript ReferenceError #1069 for DesktopGirderCrosshair.rotationAngle.
Supports two verified stock source layouts:
  - recovered ArenaGuard mobile SWF (48,575 AVM2 method bodies)
  - desktop Arena Guard v3 base (48,631 AVM2 method bodies)

Usage:
  python3 arena_patch_all_fixed.py arena-mobile.swf combined.swf
  python3 arena_patch_all_fixed.py --compatible-variant custom.swf combined.swf
  python3 arena_patch_all_fixed.py --login-bin message_1.bin arena-mobile.swf combined.swf
  python3 arena_patch_all_fixed.py --upgrade-existing old-combined.swf combined.swf
  python3 arena_patch_all_fixed.py --guardian-only input.swf output.swf

The optional --login-bin embeds full captured authentication material. Output
with this option is CREDENTIAL-BEARING; keep it private. Never publish it.

Static SWF/AVM2 validation is performed. AIR runtime and multiplayer behavior
have NOT been tested for the 48,575-method recovered-original variant.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
import types
import tempfile
import struct
import zlib
from pathlib import Path

# Fully self-contained original patch engines. Each runs in an isolated module
# namespace to avoid ABC parser, assembler and function-name collisions.

_V5_SOURCE = r'''
#!/usr/bin/env python3
"""AVM2 binary surgery for a locally-owned ArenaGuard SWF.

Adds smooth, held-arrow rotation to DesktopGirderCrosshair only; Shift is a
precision modifier. No changes to Action, ShotParams, physics, or serializers.
A real game runtime is still required to validate behavior.
"""
from __future__ import annotations
import argparse, hashlib, struct, zlib
from pathlib import Path

class Reader:
    def __init__(self,b,p=0): self.b=b;self.p=p
    def u8(self): v=self.b[self.p];self.p+=1;return v
    def u16(self): v=int.from_bytes(self.b[self.p:self.p+2],'little');self.p+=2;return v
    def u30(self):
        x=0
        for i in range(5):
            c=self.u8();x |= (c&0x7f) << (7*i)
            if not c&0x80: return x
        raise ValueError('too-long u30')
    def sl(self,n): x=self.b[self.p:self.p+n];assert len(x)==n;self.p+=n;return x

def u30(x):
    assert 0<=x<1<<30
    o=bytearray()
    while True:
        c=x&127;x>>=7;o.append(c | (0x80 if x else 0))
        if not x:return bytes(o)

def tag_entries(raw):
    p=8+(5+4*(raw[8]>>3)+7)//8+4
    while p<len(raw):
        start=p;h=struct.unpack_from('<H',raw,p)[0];p+=2;num=h>>6;n=h&63
        if n==63:n=struct.unpack_from('<I',raw,p)[0];p+=4
        end=p+n;assert end<=len(raw)
        yield start,p,end,num
        p=end

class Pool:
    def __init__(self,r):
        self.start=r.p
        self.seg=[]
        for kind in ['int','uint','double','string','namespace','nsset','multiname']:
            start=r.p;n=r.u30();values=[None]
            if kind in ('int','uint'):
                for _ in range(1,n):r.u30()
            elif kind=='double':
                for _ in range(1,n):r.sl(8)
            elif kind=='string':
                for _ in range(1,n):values.append(r.sl(r.u30()).decode('utf8'))
            elif kind=='namespace':
                for _ in range(1,n):values.append((r.u8(),r.u30()))
            elif kind=='nsset':
                for _ in range(1,n):values.append([r.u30() for j in range(r.u30())])
            elif kind=='multiname':
                for _ in range(1,n):
                    mk=r.u8()
                    if mk in (7,13):v=(mk,r.u30(),r.u30())
                    elif mk in (15,16):v=(mk,r.u30())
                    elif mk in (17,18):v=(mk,)
                    elif mk in (9,14):v=(mk,r.u30(),r.u30())
                    elif mk in (27,28):v=(mk,r.u30())
                    elif mk==29:v=(mk,r.u30(),[r.u30() for j in range(r.u30())])
                    else:raise ValueError('bad multiname kind '+str(mk))
                    values.append(v)
            self.seg.append((kind,start,r.p,n,values))
        self.end=r.p
        self.strings=self.seg[3][4];self.namespaces=self.seg[4][4];self.multinames=self.seg[6][4]
        self.str_added=[];self.mn_added=[]
    def stridx(self,name):
        if name in self.strings:return self.strings.index(name)
        if name in self.str_added:return len(self.strings)+self.str_added.index(name)
        self.str_added.append(name);return len(self.strings)+len(self.str_added)-1
    def mnidx(self,nsname,name,ns_type=None):
        # Find QName by namespace label and local name, preserve package/private namespace.
        for i,e in enumerate(self.multinames):
            if e and e[0] in (7,13) and self.strings[e[2]]==name:
                nk,nm=self.namespaces[e[1]]
                if self.strings[nm]==nsname and (ns_type is None or nk==ns_type):return i
        for j,e in enumerate(self.mn_added):
            ns=self.namespaces[e[1]][1]
            if self.strings[ns]==nsname and (self.strings[e[2]] if e[2]<len(self.strings) else self.str_added[e[2]-len(self.strings)])==name:return len(self.multinames)+j
        raise LookupError('QName not found: {!r} {!r}'.format(nsname,name))
    def new_mn(self,nsidx,localname):
        nameidx=self.stridx(localname)
        e=(7,nsidx,nameidx)
        if e in self.multinames:return self.multinames.index(e)
        if e in self.mn_added:return len(self.multinames)+self.mn_added.index(e)
        self.mn_added.append(e)
        return len(self.multinames)+len(self.mn_added)-1
    def name(self,idx):
        try:
            e=self.multinames[idx]
            if e and e[0] in(7,13):
                ns=self.namespaces[e[1]]
                return self.strings[ns[1]],self.strings[e[2]],e[1]
            return 'kind'+str(e[0]),str(e),0
        except Exception:return 'badindex',str(idx),0
    def output(self,r):
        b=bytearray()
        for kind,start,end,count,values in self.seg:
            adds=self.str_added if kind=='string' else self.mn_added if kind=='multiname' else []
            if not adds:b+=r.b[start:end];continue
            q=Reader(r.b,start);q.u30()
            b+=u30(count+len(adds));b+=r.b[q.p:end]
            if kind=='string':
                for s in adds:
                    t=s.encode('utf8');b+=u30(len(t))+t
            else:
                for mk,ns,name in adds:b+=bytes([mk])+u30(ns)+u30(name)
        return bytes(b)

class ABC:
    def __init__(self,b):
        self.b=b; r=Reader(b,4);self.r=r;self.pool=Pool(r)
        self.cps_end=r.p
        # methods
        count=r.u30()
        for j in range(count):
            n=r.u30();r.u30()
            for i in range(n):r.u30()
            r.u30();flags=r.u8()
            if flags&8:
                for i in range(r.u30()):r.u30();r.u8()
            if flags&0x80:
                for i in range(n):r.u30()
        metadata_count=r.u30()
        for j in range(metadata_count):
            r.u30();n=r.u30()
            for i in range(n*2):r.u30()
        self.instances_start=r.p
        n_classes=r.u30();self.n_classes=n_classes;self.instances={};self.instances_order=[]
        for ci in range(n_classes):
            start=r.p
            nameidx=r.u30();r.u30();flags=r.u8()
            if flags&8:r.u30()
            for i in range(r.u30()):r.u30()
            r.u30() # initializer
            traits_count_pos=r.p;traits=r.u30();traits_start=r.p
            by_trait={}
            for t in range(traits):
                info=self.read_trait(r)
                if info['meth'] is not None:
                    by_trait[self.pool.name(info['name'])[1]]=info['meth']
            end=r.p
            nm=self.pool.name(nameidx)
            self.instances[nm[:2]]={'idx':ci,'start':start,'end':end,'trait_count_pos':traits_count_pos,'traits_start':traits_start,'trait_count':traits,'traits':by_trait}
            self.instances_order.append((nm[:2],start,end))
        self.instances_end=r.p
        # class_infos
        for ci in range(n_classes):
            r.u30()
            for i in range(r.u30()):self.read_trait(r)
        # script_infos
        for si in range(r.u30()):
            r.u30()
            for i in range(r.u30()):self.read_trait(r)
        self.bodies_start=r.p
        body_count=r.u30(); self.bodies={};self.bodies_order=[]
        for j in range(body_count):
            start=r.p;method=r.u30();maxstack=r.u30();locals=r.u30();scope0=r.u30();scope1=r.u30();code_len=r.u30();code=r.sl(code_len)
            for i in range(r.u30()):
                for j2 in range(5):r.u30()
            for i in range(r.u30()):self.read_trait(r)
            end=r.p
            self.bodies[method]={'start':start,'end':end,'method':method,'maxstack':maxstack,'locals':locals,'scope0':scope0,'scope1':scope1,'code':code}
            self.bodies_order.append((method,start,end))
        assert r.p==len(b),(r.p,len(b))
        self.replace_bodies={}
        self.add_instance_trait={}
    @staticmethod
    def read_trait(r):
        nm=r.u30();kind=r.u8();typ=kind&15;meth=None
        if typ in(0,6):
            r.u30();r.u30();idx=r.u30()
            if idx:r.u8()
        elif typ in(1,2,3):r.u30();meth=r.u30()
        elif typ==4:r.u30();r.u30()
        elif typ==5:r.u30();r.u30()
        else:raise ValueError('Trait type unsupported '+str(typ))
        if kind&0x40:
            for j in range(r.u30()):r.u30()
        return {'name':nm,'meth':meth}
    def find_private_trait(self, cls, name):
        # Resolve by this class's declared trait, not by a global QName search:
        # multiple unrelated classes have private rotationAngle / _-dO names.
        ci=self.instances[cls]
        r=Reader(self.b,ci['traits_start'])
        matches=[]
        for _ in range(ci['trait_count']):
            start=r.p
            index=r.u30()
            r.p=start
            self.read_trait(r)
            ns_label,local_name,nsidx=self.pool.name(index)
            if local_name==name and self.pool.namespaces[nsidx][0]==5:
                matches.append(index)
        if len(matches)!=1:
            raise ValueError('Expected one private trait {} in {}, found {}'.format(name,cls,len(matches)))
        return matches[0]
    def body(self,cls,name):
        i=self.instances[cls];return self.bodies[i['traits'][name]]
    def setbody(self,cls,name,newcode,locals,maxstack):
        i=self.instances[cls];m=i['traits'][name]
        assert m not in self.replace_bodies
        self.replace_bodies[m]=(newcode,locals,maxstack)
    def add_slot(self,cls,name):
        # Append new var slot with default value = zero, using same private ns as existing slot girderBase
        ci=self.instances[cls]
        ns_id=self.pool.name(self.pool.mnidx('ru.pragmatix.wormix.crosshair','DesktopGirderCrosshair'))[2]
        # Use this class's actual private trait (not a similarly named trait elsewhere).
        private_idx=self.find_private_trait(cls,'rotationAngle')
        priv_ns=self.pool.name(private_idx)[2]
        q=self.pool.new_mn(priv_ns,name)
        # Typed int slot defaults to 0; untyped slot would default to undefined (NaN delta).
        q_int=self.pool.mnidx('','int')
        trait=u30(q)+bytes([0])+u30(0)+u30(q_int)+u30(0)
        self.add_instance_trait[cls]=trait
        return q
    def output(self):
        old=self.r.b;out=bytearray(old[:4]);out+=self.pool.output(Reader(old))
        out+=old[self.cps_end:self.instances_start]
        r=Reader(old,self.instances_start);n=r.u30();out+=u30(n)
        for cls, start,end in self.instances_order:
            item=self.instances[cls]
            if cls not in self.add_instance_trait:out+=old[start:end]
            else:
                cp=item['trait_count_pos'];p=Reader(old,cp);p.u30()
                out+=old[start:cp]+u30(item['trait_count']+1)+old[p.p:end]+self.add_instance_trait[cls]
        out+=old[self.instances_end:self.bodies_start]
        r=Reader(old,self.bodies_start);count=r.u30();out+=u30(count)
        for method,start,end in self.bodies_order:
            if method not in self.replace_bodies:out+=old[start:end];continue
            orig=self.bodies[method];newcode,locals,maxstack=self.replace_bodies[method]
            # derive the original tail (exceptions+body traits) by advancing past original code
            p=Reader(old,start)
            for i in range(5):p.u30() # method, stack, locals, scope0, scope1
            n=p.u30();p.sl(n)
            suffix=old[p.p:end]
            out+=u30(method)+u30(maxstack)+u30(locals)+u30(orig['scope0'])+u30(orig['scope1'])+u30(len(newcode))+newcode+suffix
        return bytes(out)

class Asm:
    def __init__(self):self.b=bytearray();self.labels={};self.branches=[]
    def op(self,name,*vals):
        ops={
            'getlocal0':0xd0,'getlocal1':0xd1,'getlocal2':0xd2,'getlocal3':0xd3,
            'setlocal1':0xd5,'setlocal2':0xd6,'setlocal3':0xd7,
            'pushscope':0x30,'getlex':0x60,'getproperty':0x66,'setproperty':0x61,
            'findpropstrict':0x5d,'callproperty':0x46,'callpropvoid':0x4f,
            'pushbyte':0x24,'pushshort':0x25,'returnvoid':0x47,'istype':0xb2,
            'subtract':0xa1,'multiply':0xa2,'divide':0xa3,'negate':0x90,
            'iftrue':0x11,'iffalse':0x12,'ifgt':0x17,'ifle':0x16,'jump':0x10,
        }
        self.b.append(ops[name]);
        if name=='pushbyte':self.b.append(vals[0]&0xff)
        elif name in ('iftrue','iffalse','ifgt','ifle','jump'):
            assert len(vals)==1;self.branches.append((len(self.b),vals[0]));self.b+=b'\0\0\0'
        else:
            for v in vals:self.b+=u30(v)
    def label(self,name):assert name not in self.labels;self.labels[name]=len(self.b)
    def bytes(self):
        for p,target in self.branches:
            diff=self.labels[target]-(p+3)
            assert -(1<<23)<=diff<(1<<23)
            self.b[p:p+3]=(diff&0xffffff).to_bytes(3,'little')
        return bytes(self.b)

def build(input_path:Path,output_path:Path,compatible_variant:bool=False):
    data=input_path.read_bytes()
    expected_source = 'a67997789dcfbb915a290b1fdedebcee194a44ec9c102454bac517d852fdf5fb'
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_source and not compatible_variant:
        raise ValueError('Unexpected source SWF hash. Expected Arena Guard v3 (sha256={}); got {}. To try a structurally compatible SWF with unrelated patches, explicitly pass --compatible-variant.'.format(expected_source,digest))
    if input_path.resolve() == output_path.resolve():
        raise ValueError('Input and output must be different files; source is never overwritten.')
    assert data[:3] in (b'FWS',b'CWS')
    raw=data if data[:3]==b'FWS' else b'FWS'+data[3:8]+zlib.decompress(data[8:])
    assert len(raw)==struct.unpack_from('<I',raw,4)[0]
    matches=[(a,b,c) for a,b,c,t in tag_entries(raw) if t==82];assert len(matches)==1
    tag_start,abc_tag_start,abc_tag_end=matches[0];tag=raw[abc_tag_start:abc_tag_end]
    abc_start=tag.index(b'\0',4)+1
    abc=ABC(tag[abc_start:]);pool=abc.pool
    girder=('ru.pragmatix.wormix.crosshair','DesktopGirderCrosshair')
    setcls=('ru.pragmatix.wormix.controls.sets','_-lb')
    # Target code fingerprints are the three unmodified control methods from
    # Arena Guard v3. Other methods/tags may differ in --compatible-variant mode.
    target_fingerprints = {
        (girder,'moveLeft'): 'f0c1dc7641f015b3ea09ef8a4921cefad75e2d35ec3c07b2c5767e422e7d3337',
        (girder,'moveRight'): '0b19b1964717bff496c683b8c5e78e2824e20a1e9c712f4d60de2330a7dc2fdb',
        (setcls,'onFrame'): 'f6c1d1d78b55858db618e133f76efb2b3a0d998b7f2c8775b3e20904bbb09aa1',
    }
    for (cls,method), expected_fingerprint in target_fingerprints.items():
        actual = hashlib.sha256(abc.body(cls,method)['code']).hexdigest()
        if actual != expected_fingerprint:
            raise ValueError('Incompatible {}.{} method: another patch has changed this control method. Refusing to overwrite it.'.format(cls[1],method))
    if '__continuousGirderLastTick' in pool.strings:
        raise ValueError('Input already contains the girder patch state slot; refusing a duplicate patch.')
    print('Found classes and methods:',abc.instances[girder]['traits'].keys(),abc.instances[setcls]['traits'].keys())
    q_tick=abc.add_slot(girder,'__continuousGirderLastTick')
    q_girder=pool.mnidx(*girder)
    q_gettimer=pool.mnidx('flash.utils','getTimer')
    q_ctrlsys=pool.mnidx('ru.pragmatix.wormix.controls.system','ControlSystems')
    q_instance=pool.mnidx('','instance')
    q_command=pool.mnidx('ru.pragmatix.wormix.controls','Command')
    q_shift=pool.mnidx('','Shift')
    q_altshift=pool.mnidx('','Alt_Shift')
    q_pressed=pool.mnidx('','_-5k')
    q_rotate=abc.find_private_trait(girder,'_-dO')
    q_h1z=pool.mnidx('ru.pragmatix.wormix.controls.sets:_-Kl','_-H1z')
    q_left=pool.mnidx('','Left');q_right=pool.mnidx('','Right')
    q_move_left=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','moveLeft')
    q_move_right=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','moveRight')
    q_active=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','isActive')
    # Substitute method only, not original physics/action serialization.
    for name,sign in [('moveLeft',-1),('moveRight',1)]:
        a=Asm()
        a.op('getlocal0');a.op('pushscope')
        a.op('findpropstrict',q_gettimer);a.op('callproperty',q_gettimer,0);a.op('setlocal1')
        a.op('getlocal1');a.op('getlocal0');a.op('getproperty',q_tick);a.op('subtract');a.op('setlocal2')
        a.op('getlocal0');a.op('getlocal1');a.op('setproperty',q_tick)
        # Handle paused app / first press; >=65ms acts like 16ms.
        a.op('getlocal2');a.op('pushbyte',64);a.op('ifgt','reset_ms')
        a.op('getlocal2');a.op('pushbyte',0);a.op('ifle','end')
        a.op('jump','check_shift')
        a.label('reset_ms');a.op('pushbyte',16);a.op('setlocal2')
        a.label('check_shift')
        a.op('getlex',q_ctrlsys);a.op('getproperty',q_instance)
        a.op('getlex',q_command);a.op('getproperty',q_shift)
        a.op('callproperty',q_pressed,1)
        a.op('iftrue','precise')
        a.op('getlex',q_ctrlsys);a.op('getproperty',q_instance)
        a.op('getlex',q_command);a.op('getproperty',q_altshift)
        a.op('callproperty',q_pressed,1)
        a.op('iftrue','precise')
        # 207 / 2 = 103.5 degrees per second (15% faster than v4's 90).
        a.op('pushshort',207);a.op('pushbyte',2);a.op('divide')
        a.op('setlocal3');a.op('jump','do_rotate')
        a.label('precise');a.op('pushbyte',18);a.op('setlocal3')
        a.label('do_rotate')
        a.op('getlocal0');a.op('getlocal3');a.op('getlocal2');a.op('multiply')
        a.op('pushshort',1000);a.op('divide')
        if sign<0:a.op('negate')
        a.op('callpropvoid',q_rotate,1)
        a.label('end');a.op('returnvoid')
        orig=abc.body(girder,name)
        abc.setbody(girder,name,a.bytes(),4,5)
        print(name,'changed',len(orig['code']),'->',len(a.bytes()),'bytes')
    # Append a continuous frame update after super.onFrame call. This is only
    # executed for active DesktopGirderCrosshair; other weapons are unaffected.
    b=abc.body(setcls,'onFrame');orig=b['code'];assert orig.endswith(bytes([0x47]))
    a=Asm()
    a.op('getlocal3');a.op('istype',q_girder);a.op('iffalse','end')
    a.op('getlocal3');a.op('callproperty',q_active,0);a.op('iffalse','end')
    # Treat both arrows held together as neutral, rather than biasing left
    # because both method calls would happen in the same millisecond.
    a.op('getlocal0');a.op('getlex',q_command);a.op('getproperty',q_left)
    a.op('callproperty',q_h1z,1);a.op('iffalse','do_arrows')
    a.op('getlocal0');a.op('getlex',q_command);a.op('getproperty',q_right)
    a.op('callproperty',q_h1z,1);a.op('iftrue','end')
    a.label('do_arrows')
    a.op('getlocal0');a.op('getlex',q_command);a.op('getproperty',q_left)
    a.op('callproperty',q_h1z,1);a.op('iffalse','right')
    a.op('getlocal3');a.op('callpropvoid',q_move_left,0)
    a.label('right')
    a.op('getlocal0');a.op('getlex',q_command);a.op('getproperty',q_right)
    a.op('callproperty',q_h1z,1);a.op('iffalse','end')
    a.op('getlocal3');a.op('callpropvoid',q_move_right,0)
    a.label('end');a.op('returnvoid')
    # Existing branches reaching final return now enter our repeated hold logic.
    abc.setbody(setcls,'onFrame',orig[:-1]+a.bytes(),max(b['locals'],6),max(b['maxstack'],5))
    print('onFrame',len(orig),'->',len(orig)-1+len(a.bytes()))
    tag2=tag[:abc_start]+abc.output()
    h=struct.pack('<HI',(82<<6)|63,len(tag2))
    newraw=raw[:tag_start]+h+tag2+raw[abc_tag_end:]
    newraw=newraw[:4]+struct.pack('<I',len(newraw))+newraw[8:]
    newdata=b'CWS'+newraw[3:8]+zlib.compress(newraw[8:],9)
    assert b'FWS'+newdata[3:8]+zlib.decompress(newdata[8:])==newraw
    # The historical canonical output hash belongs to the buggy namespace
    # patch. A corrected binary must have a different hash, so rely on the
    # structural and untouched-method invariants checked below instead.
    if digest != expected_source:
        assert compatible_variant
    # Validate binary preservation of every other method before writing.
    # Since only the DoABC tag is rebuilt, all other SWF tags are copied byte-for-byte.
    if raw[:4] != newraw[:4] or raw[8:tag_start] != newraw[8:tag_start] or raw[abc_tag_end:] != newraw[tag_start + 6 + len(tag2):]:
        raise AssertionError('Unrelated SWF tags were modified')

    # Reparse to verify method indices, class traits, contents & structure.
    new_abc=ABC(tag2[abc_start:]);assert new_abc.body(girder,'moveLeft')['code']!=abc.body(girder,'moveLeft')['code']
    assert len(new_abc.bodies)==len(abc.bodies)
    changed = {abc.instances[cls]['traits'][method] for cls,method in target_fingerprints}
    for mi, body in abc.bodies.items():
        if mi not in changed:
            assert new_abc.bodies[mi]['code'] == body['code'], 'Unexpected change to method {}'.format(mi)
    output_path.write_bytes(newdata)
    print('Output:',output_path,'bytes',len(newdata),'sha256',hashlib.sha256(newdata).hexdigest())
    print('Validated ABC',len(abc.bodies),'method bodies; only the three target methods changed')
    if digest != expected_source:
        print('Compatible variant accepted: other source modifications preserved structurally (runtime behavior not guaranteed)')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--compatible-variant', action='store_true', help='Accept a different SWF only when the original girder and onFrame method fingerprints match Arena Guard v3. Does not support already patched v4 SWFs.')
    ns=p.parse_args();build(ns.input,ns.output,ns.compatible_variant)
'''

_V7_SOURCE = r'''
#!/usr/bin/env python3
"""AVM2 binary surgery for a locally-owned ArenaGuard SWF.

Adds corrected A/D original fixed-step rotation to the smooth-girder v5 SWF;
arrows remain continuous, Shift remains precise. Does not edit serializers.
Actual AIR runtime testing is required to validate behavior.
"""
from __future__ import annotations
import argparse, hashlib, struct, zlib
from pathlib import Path

class Reader:
    def __init__(self,b,p=0): self.b=b;self.p=p
    def u8(self): v=self.b[self.p];self.p+=1;return v
    def u16(self): v=int.from_bytes(self.b[self.p:self.p+2],'little');self.p+=2;return v
    def u30(self):
        x=0
        for i in range(5):
            c=self.u8();x |= (c&0x7f) << (7*i)
            if not c&0x80: return x
        raise ValueError('too-long u30')
    def sl(self,n): x=self.b[self.p:self.p+n];assert len(x)==n;self.p+=n;return x

def u30(x):
    assert 0<=x<1<<30
    o=bytearray()
    while True:
        c=x&127;x>>=7;o.append(c | (0x80 if x else 0))
        if not x:return bytes(o)

def tag_entries(raw):
    p=8+(5+4*(raw[8]>>3)+7)//8+4
    while p<len(raw):
        start=p;h=struct.unpack_from('<H',raw,p)[0];p+=2;num=h>>6;n=h&63
        if n==63:n=struct.unpack_from('<I',raw,p)[0];p+=4
        end=p+n;assert end<=len(raw)
        yield start,p,end,num
        p=end

class Pool:
    def __init__(self,r):
        self.start=r.p
        self.seg=[]
        for kind in ['int','uint','double','string','namespace','nsset','multiname']:
            start=r.p;n=r.u30();values=[None]
            if kind in ('int','uint'):
                for _ in range(1,n):r.u30()
            elif kind=='double':
                for _ in range(1,n):r.sl(8)
            elif kind=='string':
                for _ in range(1,n):values.append(r.sl(r.u30()).decode('utf8'))
            elif kind=='namespace':
                for _ in range(1,n):values.append((r.u8(),r.u30()))
            elif kind=='nsset':
                for _ in range(1,n):values.append([r.u30() for j in range(r.u30())])
            elif kind=='multiname':
                for _ in range(1,n):
                    mk=r.u8()
                    if mk in (7,13):v=(mk,r.u30(),r.u30())
                    elif mk in (15,16):v=(mk,r.u30())
                    elif mk in (17,18):v=(mk,)
                    elif mk in (9,14):v=(mk,r.u30(),r.u30())
                    elif mk in (27,28):v=(mk,r.u30())
                    elif mk==29:v=(mk,r.u30(),[r.u30() for j in range(r.u30())])
                    else:raise ValueError('bad multiname kind '+str(mk))
                    values.append(v)
            self.seg.append((kind,start,r.p,n,values))
        self.end=r.p
        self.strings=self.seg[3][4];self.namespaces=self.seg[4][4];self.multinames=self.seg[6][4]
        self.str_added=[];self.mn_added=[]
    def stridx(self,name):
        if name in self.strings:return self.strings.index(name)
        if name in self.str_added:return len(self.strings)+self.str_added.index(name)
        self.str_added.append(name);return len(self.strings)+len(self.str_added)-1
    def mnidx(self,nsname,name,ns_type=None):
        # Find QName by namespace label and local name, preserve package/private namespace.
        for i,e in enumerate(self.multinames):
            if e and e[0] in (7,13) and self.strings[e[2]]==name:
                nk,nm=self.namespaces[e[1]]
                if self.strings[nm]==nsname and (ns_type is None or nk==ns_type):return i
        for j,e in enumerate(self.mn_added):
            ns=self.namespaces[e[1]][1]
            if self.strings[ns]==nsname and (self.strings[e[2]] if e[2]<len(self.strings) else self.str_added[e[2]-len(self.strings)])==name:return len(self.multinames)+j
        raise LookupError('QName not found: {!r} {!r}'.format(nsname,name))
    def new_mn(self,nsidx,localname):
        nameidx=self.stridx(localname)
        e=(7,nsidx,nameidx)
        if e in self.multinames:return self.multinames.index(e)
        if e in self.mn_added:return len(self.multinames)+self.mn_added.index(e)
        self.mn_added.append(e)
        return len(self.multinames)+len(self.mn_added)-1
    def name(self,idx):
        try:
            e=self.multinames[idx]
            if e and e[0] in(7,13):
                ns=self.namespaces[e[1]]
                return self.strings[ns[1]],self.strings[e[2]],e[1]
            return 'kind'+str(e[0]),str(e),0
        except Exception:return 'badindex',str(idx),0
    def output(self,r):
        b=bytearray()
        for kind,start,end,count,values in self.seg:
            adds=self.str_added if kind=='string' else self.mn_added if kind=='multiname' else []
            if not adds:b+=r.b[start:end];continue
            q=Reader(r.b,start);q.u30()
            b+=u30(count+len(adds));b+=r.b[q.p:end]
            if kind=='string':
                for s in adds:
                    t=s.encode('utf8');b+=u30(len(t))+t
            else:
                for mk,ns,name in adds:b+=bytes([mk])+u30(ns)+u30(name)
        return bytes(b)

class ABC:
    def __init__(self,b):
        self.b=b; r=Reader(b,4);self.r=r;self.pool=Pool(r)
        self.cps_end=r.p
        # methods
        count=r.u30()
        for j in range(count):
            n=r.u30();r.u30()
            for i in range(n):r.u30()
            r.u30();flags=r.u8()
            if flags&8:
                for i in range(r.u30()):r.u30();r.u8()
            if flags&0x80:
                for i in range(n):r.u30()
        metadata_count=r.u30()
        for j in range(metadata_count):
            r.u30();n=r.u30()
            for i in range(n*2):r.u30()
        self.instances_start=r.p
        n_classes=r.u30();self.n_classes=n_classes;self.instances={};self.instances_order=[]
        for ci in range(n_classes):
            start=r.p
            nameidx=r.u30();r.u30();flags=r.u8()
            if flags&8:r.u30()
            for i in range(r.u30()):r.u30()
            r.u30() # initializer
            traits_count_pos=r.p;traits=r.u30();traits_start=r.p
            by_trait={}
            for t in range(traits):
                info=self.read_trait(r)
                if info['meth'] is not None:
                    by_trait[self.pool.name(info['name'])[1]]=info['meth']
            end=r.p
            nm=self.pool.name(nameidx)
            self.instances[nm[:2]]={'idx':ci,'start':start,'end':end,'trait_count_pos':traits_count_pos,'traits_start':traits_start,'trait_count':traits,'traits':by_trait}
            self.instances_order.append((nm[:2],start,end))
        self.instances_end=r.p
        # class_infos
        for ci in range(n_classes):
            r.u30()
            for i in range(r.u30()):self.read_trait(r)
        # script_infos
        for si in range(r.u30()):
            r.u30()
            for i in range(r.u30()):self.read_trait(r)
        self.bodies_start=r.p
        body_count=r.u30(); self.bodies={};self.bodies_order=[]
        for j in range(body_count):
            start=r.p;method=r.u30();maxstack=r.u30();locals=r.u30();scope0=r.u30();scope1=r.u30();code_len=r.u30();code=r.sl(code_len)
            for i in range(r.u30()):
                for j2 in range(5):r.u30()
            for i in range(r.u30()):self.read_trait(r)
            end=r.p
            self.bodies[method]={'start':start,'end':end,'method':method,'maxstack':maxstack,'locals':locals,'scope0':scope0,'scope1':scope1,'code':code}
            self.bodies_order.append((method,start,end))
        assert r.p==len(b),(r.p,len(b))
        self.replace_bodies={}
        self.add_instance_trait={}
    @staticmethod
    def read_trait(r):
        nm=r.u30();kind=r.u8();typ=kind&15;meth=None
        if typ in(0,6):
            r.u30();r.u30();idx=r.u30()
            if idx:r.u8()
        elif typ in(1,2,3):r.u30();meth=r.u30()
        elif typ==4:r.u30();r.u30()
        elif typ==5:r.u30();r.u30()
        else:raise ValueError('Trait type unsupported '+str(typ))
        if kind&0x40:
            for j in range(r.u30()):r.u30()
        return {'name':nm,'meth':meth}
    def find_private_trait(self, cls, name):
        # Resolve by this class's declared trait, not by a global QName search:
        # multiple unrelated classes have private rotationAngle / _-dO names.
        ci=self.instances[cls]
        r=Reader(self.b,ci['traits_start'])
        matches=[]
        for _ in range(ci['trait_count']):
            start=r.p
            index=r.u30()
            r.p=start
            self.read_trait(r)
            ns_label,local_name,nsidx=self.pool.name(index)
            if local_name==name and self.pool.namespaces[nsidx][0]==5:
                matches.append(index)
        if len(matches)!=1:
            raise ValueError('Expected one private trait {} in {}, found {}'.format(name,cls,len(matches)))
        return matches[0]
    def body(self,cls,name):
        i=self.instances[cls];return self.bodies[i['traits'][name]]
    def setbody(self,cls,name,newcode,locals,maxstack):
        i=self.instances[cls];m=i['traits'][name]
        assert m not in self.replace_bodies
        self.replace_bodies[m]=(newcode,locals,maxstack)
    def add_slot(self,cls,name):
        # Append new var slot with default value = zero, using same private ns as existing slot girderBase
        ci=self.instances[cls]
        ns_id=self.pool.name(self.pool.mnidx('ru.pragmatix.wormix.crosshair','DesktopGirderCrosshair'))[2]
        # Use this class's actual private trait (not a similarly named trait elsewhere).
        private_idx=self.find_private_trait(cls,'rotationAngle')
        priv_ns=self.pool.name(private_idx)[2]
        q=self.pool.new_mn(priv_ns,name)
        # Typed int slot defaults to 0; untyped slot would default to undefined (NaN delta).
        q_int=self.pool.mnidx('','int')
        trait=u30(q)+bytes([0])+u30(0)+u30(q_int)+u30(0)
        self.add_instance_trait[cls]=trait
        return q
    def output(self):
        old=self.r.b;out=bytearray(old[:4]);out+=self.pool.output(Reader(old))
        out+=old[self.cps_end:self.instances_start]
        r=Reader(old,self.instances_start);n=r.u30();out+=u30(n)
        for cls, start,end in self.instances_order:
            item=self.instances[cls]
            if cls not in self.add_instance_trait:out+=old[start:end]
            else:
                cp=item['trait_count_pos'];p=Reader(old,cp);p.u30()
                out+=old[start:cp]+u30(item['trait_count']+1)+old[p.p:end]+self.add_instance_trait[cls]
        out+=old[self.instances_end:self.bodies_start]
        r=Reader(old,self.bodies_start);count=r.u30();out+=u30(count)
        for method,start,end in self.bodies_order:
            if method not in self.replace_bodies:out+=old[start:end];continue
            orig=self.bodies[method];newcode,locals,maxstack=self.replace_bodies[method]
            # derive the original tail (exceptions+body traits) by advancing past original code
            p=Reader(old,start)
            for i in range(5):p.u30() # method, stack, locals, scope0, scope1
            n=p.u30();p.sl(n)
            suffix=old[p.p:end]
            out+=u30(method)+u30(maxstack)+u30(locals)+u30(orig['scope0'])+u30(orig['scope1'])+u30(len(newcode))+newcode+suffix
        return bytes(out)

class Asm:
    def __init__(self):self.b=bytearray();self.labels={};self.branches=[]
    def op(self,name,*vals):
        ops={
            'getlocal0':0xd0,'getlocal1':0xd1,'getlocal2':0xd2,'getlocal3':0xd3,
            'setlocal1':0xd5,'setlocal2':0xd6,'setlocal3':0xd7,
            'pushscope':0x30,'getlex':0x60,'getproperty':0x66,'setproperty':0x61,
            'findpropstrict':0x5d,'callproperty':0x46,'callpropvoid':0x4f,
            'pushbyte':0x24,'pushshort':0x25,'returnvoid':0x47,'istype':0xb2,
            'subtract':0xa1,'multiply':0xa2,'divide':0xa3,'negate':0x90,
            'iftrue':0x11,'iffalse':0x12,'ifgt':0x17,'ifle':0x16,'jump':0x10,
        }
        self.b.append(ops[name]);
        if name=='pushbyte':self.b.append(vals[0]&0xff)
        elif name in ('iftrue','iffalse','ifgt','ifle','jump'):
            assert len(vals)==1;self.branches.append((len(self.b),vals[0]));self.b+=b'\0\0\0'
        else:
            for v in vals:self.b+=u30(v)
    def label(self,name):assert name not in self.labels;self.labels[name]=len(self.b)
    def bytes(self):
        for p,target in self.branches:
            diff=self.labels[target]-(p+3)
            assert -(1<<23)<=diff<(1<<23)
            self.b[p:p+3]=(diff&0xffffff).to_bytes(3,'little')
        return bytes(self.b)

# The helpers above are the v5 SWF parser / ABC pool encoder, kept here so the
# v6 patcher is standalone. The v6 code below accepts a v5-derived SWF.

def extend_asm():
    def op(self,name,*vals):
        ops={
            'getlocal0':0xd0,'getlocal1':0xd1,'getlocal2':0xd2,'getlocal3':0xd3,
            'getlocal':0x62,'setlocal':0x63,
            'getlex':0x60,'getproperty':0x66,'setproperty':0x61,
            'callproperty':0x46,'callpropvoid':0x4f,
            'pushtrue':0x26,'pushfalse':0x27,'pushbyte':0x24,
            'istype':0xb2,'negate':0x90,'returnvoid':0x47,
            'ifeq':0x13,'ifne':0x14,'iftrue':0x11,'iffalse':0x12,'jump':0x10,
        }
        if name not in ops: raise ValueError('bad v6 instruction '+name)
        self.b.append(ops[name])
        if name=='pushbyte': self.b.append(vals[0]&0xff)
        elif name in ('ifeq','ifne','iftrue','iffalse','jump'):
            assert len(vals)==1;self.branches.append((len(self.b),vals[0]));self.b+=b'\0\0\0'
        else:
            for v in vals:self.b+=u30(v)
    Asm.op=op


def extend_abc():
    # The v5 reader preserves the ABC pool and method indices, but expects at
    # most one new slot. Allow several slots per existing instance/class.
    original_output=ABC.output
    def output(self):
        old=self.r.b;out=bytearray(old[:4]);out+=self.pool.output(Reader(old))
        out+=old[self.cps_end:self.instances_start]
        r=Reader(old,self.instances_start);n=r.u30();out+=u30(n)
        for cls,start,end in self.instances_order:
            item=self.instances[cls]
            traits=self.add_instance_trait.get(cls,[])
            if not traits:out+=old[start:end]
            else:
                cp=item['trait_count_pos'];p=Reader(old,cp);p.u30()
                out+=old[start:cp]+u30(item['trait_count']+len(traits))+old[p.p:end]+b''.join(traits)
        out+=old[self.instances_end:self.bodies_start]
        r=Reader(old,self.bodies_start);count=r.u30();out+=u30(count)
        for method,start,end in self.bodies_order:
            if method not in self.replace_bodies:out+=old[start:end];continue
            orig=self.bodies[method];newcode,locals,maxstack=self.replace_bodies[method]
            p=Reader(old,start)
            for _ in range(5):p.u30()
            n=p.u30();p.sl(n)
            suffix=old[p.p:end]
            out+=u30(method)+u30(maxstack)+u30(locals)+u30(orig['scope0'])+u30(orig['scope1'])+u30(len(newcode))+newcode+suffix
        return bytes(out)
    ABC.output=output


def add_boolean_slot(abc,cls,name,namespace_index):
    pool=abc.pool
    assert name not in pool.strings,'Existing slot name collision: '+name
    q=pool.new_mn(namespace_index,name)
    qbool=pool.mnidx('','Boolean')
    # kind 0 = slot, 0 = auto-assigned slot id, vindex=0 => Boolean false
    trait=u30(q)+bytes([0])+u30(0)+u30(qbool)+u30(0)
    abc.add_instance_trait.setdefault(cls,[]).append(trait)
    return q


def check_fingerprints(abc,fp):
    for (cls,method),fingerprint in fp.items():
        got=hashlib.sha256(abc.body(cls,method)['code']).hexdigest()
        if got!=fingerprint:
            raise ValueError('Incompatible {}.{}; another patch has modified an input handler. Refusing to overwrite.'.format(cls[1],method))


def build_v7(input_path:Path,output_path:Path,compatible_variant:bool=False):
    extend_abc();extend_asm()
    expected_source='1ba099dd40cee21b11ea5df192a079bf17006cfa6b7071ed1e6efad4a4831080'
    data=input_path.read_bytes();digest=hashlib.sha256(data).hexdigest()
    if digest!=expected_source and not compatible_variant:
        raise ValueError('Expected smooth-girder v5 SHA-256: {}; got {}. For a compatible v5-derived SWF with unrelated changes pass --compatible-variant.'.format(expected_source,digest))
    if input_path.resolve()==output_path.resolve():raise ValueError('Input and output must be distinct')
    if data[:3] not in (b'FWS',b'CWS'):raise ValueError('Not a SWF')
    raw=data if data[:3]==b'FWS' else b'FWS'+data[3:8]+zlib.decompress(data[8:])
    assert len(raw)==struct.unpack_from('<I',raw,4)[0]
    hits=[(a,b,c) for a,b,c,t in tag_entries(raw) if t==82]
    if len(hits)!=1:raise ValueError('Expected exactly one DoABC tag')
    tag_start,abc_tag_start,abc_tag_end=hits[0];tag=raw[abc_tag_start:abc_tag_end]
    abc_start=tag.index(b'\x00',4)+1
    abc=ABC(tag[abc_start:]);pool=abc.pool
    girder=('ru.pragmatix.wormix.crosshair','DesktopGirderCrosshair')
    keyboard=('ru.pragmatix.wormix.controls.system','KeyboardControlSystem')
    frame=('ru.pragmatix.wormix.controls.sets','_-lb')
    fingerprints={
        (girder,'moveLeft'):'f14e22e5a5793f939e91d9da9da851ae181063e48ec825fac93c6ae584ee15cf',
        (girder,'moveRight'):'e639eb776dc50361e5f6a3c75fa1dfa7d40ba9c54e7df7f828b28d5794370e2c',
        (keyboard,'keyDownHandler'):'25b476531b65b842447052a72fdba9fc944c63fffaf87c941157488be8679e39',
        (keyboard,'keyUpHandler'):'dc6aac673943d590c2680f80692a3bbd42c54d8a24edd7fbff0b2b652e7f66cd',
        (keyboard,'activate'):'68dff04023fdcf10011ddaa45b72ba9bbf8e3d946d1baaeabc53bcee8f8e7a39',
        (keyboard,'deactivate'):'25e037b71f755424610f23fc1c60b0c8dfd0c665a19773c8ffa2ef7ba30ff214',
        (frame,'onFrame'):'57446521aa5b8db42ff67d7b03ee364738d217e57bc4fbdd0353936c8f927dcd',
    }
    check_fingerprints(abc,fingerprints)
    if any('__girderDiscrete' in (s or '') for s in pool.strings):
        raise ValueError('Discrete girder modifications already present')
    # One exposed Boolean dispatch guard on girder; two private per-key flags
    # on the keyboard control system to suppress OS auto-repeat.
    public_ns=1
    q_mode=add_boolean_slot(abc,girder,'__girderDiscreteStepMode',public_ns)
    # There are several obfuscated private '_-YK' fields across classes;
    # identify the QName actually referenced by KeyboardControlSystem.
    keyboard_code=abc.body(keyboard,'keyDownHandler')['code']
    keyboard_candidates=[(i,e[1]) for i,e in enumerate(pool.multinames)
        if e and e[0] in (7,13) and pool.strings[e[2]]=='_-YK'
        and (bytes([0x66])+u30(i)) in keyboard_code]
    if len(keyboard_candidates)!=1:raise ValueError('Cannot uniquely identify KeyboardControlSystem private field namespace')
    private_keyboard_ns=keyboard_candidates[0][1]
    q_aheld=add_boolean_slot(abc,keyboard,'__girderDiscreteAHeld',private_keyboard_ns)
    q_dheld=add_boolean_slot(abc,keyboard,'__girderDiscreteDHeld',private_keyboard_ns)
    q_rotate=abc.find_private_trait(girder,'_-dO')
    rotate_ns=pool.multinames[q_rotate][1]
    # Resolve against the class's own declared private trait, not global pool order.
    q_angle=abc.find_private_trait(girder,'rotationAngle')
    if pool.name(q_angle)[2] != rotate_ns:
        raise ValueError('Girder rotationAngle and _-dO use different private namespaces')
    q_moveleft=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','moveLeft')
    q_moveright=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','moveRight')
    q_key=pool.mnidx('','keyCode')
    q_singletons=pool.mnidx('ru.pragmatix.wormix.controller','Singletons')
    q_services=pool.mnidx('','_-t')
    q_master=pool.mnidx('','gameMaster')
    q_localturn=pool.mnidx('ru.pragmatix.wormix.game:IGameMaster','localTurn')
    q_unit=pool.mnidx('ru.pragmatix.wormix.game:IGameMaster','activeUnit')
    q_weapon=pool.mnidx('ru.pragmatix.wormix.objects:IUnit','weapon')
    q_crosshair=pool.mnidx('','getCurrentCrosshair')
    q_girder=pool.mnidx(*girder)
    q_active=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','isActive')

    # Keep the original v5 smooth logic *unchanged* on the ordinary path.
    # When physical A/D sets the guard, use rotationAngle (30 or 22.5 degrees).
    for name,neg in [('moveLeft',True),('moveRight',False)]:
        a=Asm();a.op('getlocal0');a.op('getproperty',q_mode);a.op('iffalse','original')
        a.op('getlocal0');a.op('getlocal0');a.op('getproperty',q_angle)
        if neg:a.op('negate')
        a.op('callpropvoid',q_rotate,1);a.op('returnvoid')
        a.label('original')
        old=abc.body(girder,name)
        abc.setbody(girder,name,a.bytes()+old['code'],old['locals'],max(old['maxstack'],5))
        print('girder',name,'+ fixed-step guarded branch')

    # A/D normally map to Command.Left/Right, the SAME commands as arrows.
    # Intercept raw key codes in the existing keyboard event handler only
    # when an active desktop girder is selected, suppressing normal command
    # dispatch. Otherwise, the original key handler executes byte-for-byte.
    kd=Asm()
    kd.op('getlocal1');kd.op('getproperty',q_key);kd.op('setlocal',4)
    kd.op('getlocal',4);kd.op('pushbyte',65);kd.op('ifne','check_d')
    # If this physical key was previously consumed, suppress repeated DOWN
    # events even if the player switches weapons before releasing it.
    kd.op('getlocal0');kd.op('getproperty',q_aheld);kd.op('iftrue','consumed')
    kd.op('jump','lookup')
    kd.label('check_d')
    kd.op('getlocal',4);kd.op('pushbyte',68);kd.op('ifne','original')
    kd.op('getlocal0');kd.op('getproperty',q_dheld);kd.op('iftrue','consumed')
    kd.label('lookup')
    kd.op('getlex',q_singletons);kd.op('getproperty',q_services);kd.op('setlocal',5)
    kd.op('getlocal',5);kd.op('iffalse','original')
    kd.op('getlocal',5);kd.op('getproperty',q_master);kd.op('setlocal',5)
    kd.op('getlocal',5);kd.op('iffalse','original')
    kd.op('getlocal',5);kd.op('callproperty',q_localturn,0);kd.op('iffalse','original')
    kd.op('getlocal',5);kd.op('getproperty',q_unit);kd.op('setlocal',5)
    kd.op('getlocal',5);kd.op('iffalse','original')
    kd.op('getlocal',5);kd.op('getproperty',q_weapon);kd.op('setlocal',5)
    kd.op('getlocal',5);kd.op('iffalse','original')
    kd.op('getlocal',5);kd.op('callproperty',q_crosshair,0);kd.op('setlocal',5)
    kd.op('getlocal',5);kd.op('istype',q_girder);kd.op('iffalse','original')
    kd.op('getlocal',5);kd.op('callproperty',q_active,0);kd.op('iffalse','original')
    kd.op('getlocal',4);kd.op('pushbyte',65);kd.op('ifeq','left')
    kd.label('right')
    kd.op('getlocal0');kd.op('getproperty',q_dheld);kd.op('iftrue','consumed')
    kd.op('getlocal0');kd.op('pushtrue');kd.op('setproperty',q_dheld)
    kd.op('getlocal',5);kd.op('pushtrue');kd.op('setproperty',q_mode)
    # Call the real crosshair handler synchronously while the fixed-step
    # guard is enabled; Action.fire may only enqueue work for later.
    # The normal girder placement action still transmits the final angle.
    kd.op('getlocal',5);kd.op('callpropvoid',q_moveright,0)
    kd.op('getlocal',5);kd.op('pushfalse');kd.op('setproperty',q_mode)
    kd.op('jump','consumed')
    kd.label('left')
    kd.op('getlocal0');kd.op('getproperty',q_aheld);kd.op('iftrue','consumed')
    kd.op('getlocal0');kd.op('pushtrue');kd.op('setproperty',q_aheld)
    kd.op('getlocal',5);kd.op('pushtrue');kd.op('setproperty',q_mode)
    kd.op('getlocal',5);kd.op('callpropvoid',q_moveleft,0)
    kd.op('getlocal',5);kd.op('pushfalse');kd.op('setproperty',q_mode)
    kd.label('consumed');kd.op('returnvoid')
    kd.label('original')
    old=abc.body(keyboard,'keyDownHandler')
    abc.setbody(keyboard,'keyDownHandler',kd.bytes()+old['code'],6,max(8,old['maxstack']))
    print('keyboard keyDownHandler: A/D use synchronous original girder step')

    # Release swallowed A/D presses (even if crosshair changes meanwhile),
    # and let all unrelated releases go through the original handler.
    ku=Asm()
    ku.op('getlocal1');ku.op('getproperty',q_key);ku.op('pushbyte',65);ku.op('ifne','check_d')
    ku.op('getlocal0');ku.op('getproperty',q_aheld);ku.op('iffalse','original')
    ku.op('getlocal0');ku.op('pushfalse');ku.op('setproperty',q_aheld)
    ku.op('returnvoid')
    ku.label('check_d')
    ku.op('getlocal1');ku.op('getproperty',q_key);ku.op('pushbyte',68);ku.op('ifne','original')
    ku.op('getlocal0');ku.op('getproperty',q_dheld);ku.op('iffalse','original')
    ku.op('getlocal0');ku.op('pushfalse');ku.op('setproperty',q_dheld)
    ku.op('returnvoid')
    ku.label('original')
    old=abc.body(keyboard,'keyUpHandler')
    abc.setbody(keyboard,'keyUpHandler',ku.bytes()+old['code'],old['locals'],max(5,old['maxstack']))

    # Clear physical-key latch states when the keyboard system reactivates
    # or deactivates, e.g. when the AIR window loses focus mid-keypress.
    for method in ['activate','deactivate']:
        x=Asm()
        for held in [q_aheld,q_dheld]:
            x.op('getlocal0');x.op('pushfalse');x.op('setproperty',held)
        old=abc.body(keyboard,method)
        abc.setbody(keyboard,method,x.bytes()+old['code'],old['locals'],max(4,old['maxstack']))

    tag2=tag[:abc_start]+abc.output()
    header=struct.pack('<HI',(82<<6)|63,len(tag2))
    newraw=raw[:tag_start]+header+tag2+raw[abc_tag_end:]
    newraw=newraw[:4]+struct.pack('<I',len(newraw))+newraw[8:]
    result=b'CWS'+newraw[3:8]+zlib.compress(newraw[8:],9)
    assert b'FWS'+result[3:8]+zlib.decompress(result[8:])==newraw
    if raw[8:tag_start]!=newraw[8:tag_start] or raw[abc_tag_end:]!=newraw[tag_start+6+len(tag2):]:
        raise AssertionError('Unrelated SWF tags have changed')
    patched=ABC(tag2[abc_start:])
    assert len(patched.bodies)==len(abc.bodies)==48631
    changed={abc.instances[cls]['traits'][method] for cls,method in fingerprints if not (cls==frame and method=='onFrame')}
    assert len(changed)==6
    for method,before in abc.bodies.items():
        after=patched.bodies[method]
        if method in changed:assert before['code']!=after['code'],method
        else:assert before['code']==after['code'],'Unrelated body changed: {}'.format(method)
    assert patched.body(frame,'onFrame')['code']==abc.body(frame,'onFrame')['code']
    assert patched.instances[girder]['trait_count']==abc.instances[girder]['trait_count']+1
    assert patched.instances[keyboard]['trait_count']==abc.instances[keyboard]['trait_count']+2
    assert len(patched.pool.strings)==len(abc.pool.strings)+3
    assert len(patched.pool.multinames)==len(abc.pool.multinames)+3
    output_path.write_bytes(result)
    print('v7:',output_path,'size:',len(result),'SHA-256:',hashlib.sha256(result).hexdigest())
    print('PASS: {} method bodies; six input methods changed; frame update & serializers unchanged'.format(len(abc.bodies)))
    if digest!=expected_source:print('PASS: compatible v5-derived source; other changes preserved structurally')


if __name__=='__main__':
    p=argparse.ArgumentParser(description='ArenaGuard smooth arrows + corrected discrete A/D patch (from v5)')
    p.add_argument('input',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--compatible-variant',action='store_true',help='Allow a v5-derived SWF with unrelated changes, after verifying input-handler method fingerprints.')
    args=p.parse_args()
    build_v7(args.input,args.output,args.compatible_variant)
'''

_V8_SOURCE = r'''
#!/usr/bin/env python3
"""AVM2 binary surgery for a locally-owned ArenaGuard SWF.

Adds corrected A/D original fixed-step rotation to the smooth-girder v5 SWF;
arrows remain continuous, Shift remains precise. Does not edit serializers.
Actual AIR runtime testing is required to validate behavior.
"""
from __future__ import annotations
import argparse, hashlib, struct, zlib
from pathlib import Path

class Reader:
    def __init__(self,b,p=0): self.b=b;self.p=p
    def u8(self): v=self.b[self.p];self.p+=1;return v
    def u16(self): v=int.from_bytes(self.b[self.p:self.p+2],'little');self.p+=2;return v
    def u30(self):
        x=0
        for i in range(5):
            c=self.u8();x |= (c&0x7f) << (7*i)
            if not c&0x80: return x
        raise ValueError('too-long u30')
    def sl(self,n): x=self.b[self.p:self.p+n];assert len(x)==n;self.p+=n;return x

def u30(x):
    assert 0<=x<1<<30
    o=bytearray()
    while True:
        c=x&127;x>>=7;o.append(c | (0x80 if x else 0))
        if not x:return bytes(o)

def tag_entries(raw):
    p=8+(5+4*(raw[8]>>3)+7)//8+4
    while p<len(raw):
        start=p;h=struct.unpack_from('<H',raw,p)[0];p+=2;num=h>>6;n=h&63
        if n==63:n=struct.unpack_from('<I',raw,p)[0];p+=4
        end=p+n;assert end<=len(raw)
        yield start,p,end,num
        p=end

class Pool:
    def __init__(self,r):
        self.start=r.p
        self.seg=[]
        for kind in ['int','uint','double','string','namespace','nsset','multiname']:
            start=r.p;n=r.u30();values=[None]
            if kind in ('int','uint'):
                for _ in range(1,n):r.u30()
            elif kind=='double':
                for _ in range(1,n):r.sl(8)
            elif kind=='string':
                for _ in range(1,n):values.append(r.sl(r.u30()).decode('utf8'))
            elif kind=='namespace':
                for _ in range(1,n):values.append((r.u8(),r.u30()))
            elif kind=='nsset':
                for _ in range(1,n):values.append([r.u30() for j in range(r.u30())])
            elif kind=='multiname':
                for _ in range(1,n):
                    mk=r.u8()
                    if mk in (7,13):v=(mk,r.u30(),r.u30())
                    elif mk in (15,16):v=(mk,r.u30())
                    elif mk in (17,18):v=(mk,)
                    elif mk in (9,14):v=(mk,r.u30(),r.u30())
                    elif mk in (27,28):v=(mk,r.u30())
                    elif mk==29:v=(mk,r.u30(),[r.u30() for j in range(r.u30())])
                    else:raise ValueError('bad multiname kind '+str(mk))
                    values.append(v)
            self.seg.append((kind,start,r.p,n,values))
        self.end=r.p
        self.strings=self.seg[3][4];self.namespaces=self.seg[4][4];self.multinames=self.seg[6][4]
        self.str_added=[];self.mn_added=[]
    def stridx(self,name):
        if name in self.strings:return self.strings.index(name)
        if name in self.str_added:return len(self.strings)+self.str_added.index(name)
        self.str_added.append(name);return len(self.strings)+len(self.str_added)-1
    def mnidx(self,nsname,name,ns_type=None):
        # Find QName by namespace label and local name, preserve package/private namespace.
        for i,e in enumerate(self.multinames):
            if e and e[0] in (7,13) and self.strings[e[2]]==name:
                nk,nm=self.namespaces[e[1]]
                if self.strings[nm]==nsname and (ns_type is None or nk==ns_type):return i
        for j,e in enumerate(self.mn_added):
            ns=self.namespaces[e[1]][1]
            if self.strings[ns]==nsname and (self.strings[e[2]] if e[2]<len(self.strings) else self.str_added[e[2]-len(self.strings)])==name:return len(self.multinames)+j
        raise LookupError('QName not found: {!r} {!r}'.format(nsname,name))
    def new_mn(self,nsidx,localname):
        nameidx=self.stridx(localname)
        e=(7,nsidx,nameidx)
        if e in self.multinames:return self.multinames.index(e)
        if e in self.mn_added:return len(self.multinames)+self.mn_added.index(e)
        self.mn_added.append(e)
        return len(self.multinames)+len(self.mn_added)-1
    def name(self,idx):
        try:
            e=self.multinames[idx]
            if e and e[0] in(7,13):
                ns=self.namespaces[e[1]]
                return self.strings[ns[1]],self.strings[e[2]],e[1]
            return 'kind'+str(e[0]),str(e),0
        except Exception:return 'badindex',str(idx),0
    def output(self,r):
        b=bytearray()
        for kind,start,end,count,values in self.seg:
            adds=self.str_added if kind=='string' else self.mn_added if kind=='multiname' else []
            if not adds:b+=r.b[start:end];continue
            q=Reader(r.b,start);q.u30()
            b+=u30(count+len(adds));b+=r.b[q.p:end]
            if kind=='string':
                for s in adds:
                    t=s.encode('utf8');b+=u30(len(t))+t
            else:
                for mk,ns,name in adds:b+=bytes([mk])+u30(ns)+u30(name)
        return bytes(b)

class ABC:
    def __init__(self,b):
        self.b=b; r=Reader(b,4);self.r=r;self.pool=Pool(r)
        self.cps_end=r.p
        # methods
        count=r.u30()
        for j in range(count):
            n=r.u30();r.u30()
            for i in range(n):r.u30()
            r.u30();flags=r.u8()
            if flags&8:
                for i in range(r.u30()):r.u30();r.u8()
            if flags&0x80:
                for i in range(n):r.u30()
        metadata_count=r.u30()
        for j in range(metadata_count):
            r.u30();n=r.u30()
            for i in range(n*2):r.u30()
        self.instances_start=r.p
        n_classes=r.u30();self.n_classes=n_classes;self.instances={};self.instances_order=[]
        for ci in range(n_classes):
            start=r.p
            nameidx=r.u30();r.u30();flags=r.u8()
            if flags&8:r.u30()
            for i in range(r.u30()):r.u30()
            r.u30() # initializer
            traits_count_pos=r.p;traits=r.u30();traits_start=r.p
            by_trait={}
            for t in range(traits):
                info=self.read_trait(r)
                if info['meth'] is not None:
                    by_trait[self.pool.name(info['name'])[1]]=info['meth']
            end=r.p
            nm=self.pool.name(nameidx)
            self.instances[nm[:2]]={'idx':ci,'start':start,'end':end,'trait_count_pos':traits_count_pos,'traits_start':traits_start,'trait_count':traits,'traits':by_trait}
            self.instances_order.append((nm[:2],start,end))
        self.instances_end=r.p
        # class_infos
        for ci in range(n_classes):
            r.u30()
            for i in range(r.u30()):self.read_trait(r)
        # script_infos
        for si in range(r.u30()):
            r.u30()
            for i in range(r.u30()):self.read_trait(r)
        self.bodies_start=r.p
        body_count=r.u30(); self.bodies={};self.bodies_order=[]
        for j in range(body_count):
            start=r.p;method=r.u30();maxstack=r.u30();locals=r.u30();scope0=r.u30();scope1=r.u30();code_len=r.u30();code=r.sl(code_len)
            for i in range(r.u30()):
                for j2 in range(5):r.u30()
            for i in range(r.u30()):self.read_trait(r)
            end=r.p
            self.bodies[method]={'start':start,'end':end,'method':method,'maxstack':maxstack,'locals':locals,'scope0':scope0,'scope1':scope1,'code':code}
            self.bodies_order.append((method,start,end))
        assert r.p==len(b),(r.p,len(b))
        self.replace_bodies={}
        self.add_instance_trait={}
    @staticmethod
    def read_trait(r):
        nm=r.u30();kind=r.u8();typ=kind&15;meth=None
        if typ in(0,6):
            r.u30();r.u30();idx=r.u30()
            if idx:r.u8()
        elif typ in(1,2,3):r.u30();meth=r.u30()
        elif typ==4:r.u30();r.u30()
        elif typ==5:r.u30();r.u30()
        else:raise ValueError('Trait type unsupported '+str(typ))
        if kind&0x40:
            for j in range(r.u30()):r.u30()
        return {'name':nm,'meth':meth}
    def find_private_trait(self, cls, name):
        # Resolve by this class's declared trait, not by a global QName search:
        # multiple unrelated classes have private rotationAngle / _-dO names.
        ci=self.instances[cls]
        r=Reader(self.b,ci['traits_start'])
        matches=[]
        for _ in range(ci['trait_count']):
            start=r.p
            index=r.u30()
            r.p=start
            self.read_trait(r)
            ns_label,local_name,nsidx=self.pool.name(index)
            if local_name==name and self.pool.namespaces[nsidx][0]==5:
                matches.append(index)
        if len(matches)!=1:
            raise ValueError('Expected one private trait {} in {}, found {}'.format(name,cls,len(matches)))
        return matches[0]
    def body(self,cls,name):
        i=self.instances[cls];return self.bodies[i['traits'][name]]
    def setbody(self,cls,name,newcode,locals,maxstack):
        i=self.instances[cls];m=i['traits'][name]
        assert m not in self.replace_bodies
        self.replace_bodies[m]=(newcode,locals,maxstack)
    def add_slot(self,cls,name):
        # Append new var slot with default value = zero, using same private ns as existing slot girderBase
        ci=self.instances[cls]
        ns_id=self.pool.name(self.pool.mnidx('ru.pragmatix.wormix.crosshair','DesktopGirderCrosshair'))[2]
        # Use this class's actual private trait (not a similarly named trait elsewhere).
        private_idx=self.find_private_trait(cls,'rotationAngle')
        priv_ns=self.pool.name(private_idx)[2]
        q=self.pool.new_mn(priv_ns,name)
        # Typed int slot defaults to 0; untyped slot would default to undefined (NaN delta).
        q_int=self.pool.mnidx('','int')
        trait=u30(q)+bytes([0])+u30(0)+u30(q_int)+u30(0)
        self.add_instance_trait[cls]=trait
        return q
    def output(self):
        old=self.r.b;out=bytearray(old[:4]);out+=self.pool.output(Reader(old))
        out+=old[self.cps_end:self.instances_start]
        r=Reader(old,self.instances_start);n=r.u30();out+=u30(n)
        for cls, start,end in self.instances_order:
            item=self.instances[cls]
            if cls not in self.add_instance_trait:out+=old[start:end]
            else:
                cp=item['trait_count_pos'];p=Reader(old,cp);p.u30()
                out+=old[start:cp]+u30(item['trait_count']+1)+old[p.p:end]+self.add_instance_trait[cls]
        out+=old[self.instances_end:self.bodies_start]
        r=Reader(old,self.bodies_start);count=r.u30();out+=u30(count)
        for method,start,end in self.bodies_order:
            if method not in self.replace_bodies:out+=old[start:end];continue
            orig=self.bodies[method];newcode,locals,maxstack=self.replace_bodies[method]
            # derive the original tail (exceptions+body traits) by advancing past original code
            p=Reader(old,start)
            for i in range(5):p.u30() # method, stack, locals, scope0, scope1
            n=p.u30();p.sl(n)
            suffix=old[p.p:end]
            out+=u30(method)+u30(maxstack)+u30(locals)+u30(orig['scope0'])+u30(orig['scope1'])+u30(len(newcode))+newcode+suffix
        return bytes(out)

class Asm:
    def __init__(self):self.b=bytearray();self.labels={};self.branches=[]
    def op(self,name,*vals):
        ops={
            'getlocal0':0xd0,'getlocal1':0xd1,'getlocal2':0xd2,'getlocal3':0xd3,
            'setlocal1':0xd5,'setlocal2':0xd6,'setlocal3':0xd7,
            'pushscope':0x30,'getlex':0x60,'getproperty':0x66,'setproperty':0x61,
            'findpropstrict':0x5d,'callproperty':0x46,'callpropvoid':0x4f,
            'pushbyte':0x24,'pushshort':0x25,'returnvoid':0x47,'istype':0xb2,
            'subtract':0xa1,'multiply':0xa2,'divide':0xa3,'negate':0x90,
            'iftrue':0x11,'iffalse':0x12,'ifgt':0x17,'ifle':0x16,'jump':0x10,
        }
        self.b.append(ops[name]);
        if name=='pushbyte':self.b.append(vals[0]&0xff)
        elif name in ('iftrue','iffalse','ifgt','ifle','jump'):
            assert len(vals)==1;self.branches.append((len(self.b),vals[0]));self.b+=b'\0\0\0'
        else:
            for v in vals:self.b+=u30(v)
    def label(self,name):assert name not in self.labels;self.labels[name]=len(self.b)
    def bytes(self):
        for p,target in self.branches:
            diff=self.labels[target]-(p+3)
            assert -(1<<23)<=diff<(1<<23)
            self.b[p:p+3]=(diff&0xffffff).to_bytes(3,'little')
        return bytes(self.b)

# The helpers above are the v5 SWF parser / ABC pool encoder, kept here so the
# v6 patcher is standalone. The v6 code below accepts a v5-derived SWF.

def extend_asm():
    def op(self,name,*vals):
        ops={
            'getlocal0':0xd0,'getlocal1':0xd1,'getlocal2':0xd2,'getlocal3':0xd3,
            'getlocal':0x62,'setlocal':0x63,
            'getlex':0x60,'getproperty':0x66,'setproperty':0x61,
            'callproperty':0x46,'callpropvoid':0x4f,
            'pushtrue':0x26,'pushfalse':0x27,'pushbyte':0x24,
            'istype':0xb2,'negate':0x90,'returnvoid':0x47,
            'ifeq':0x13,'ifne':0x14,'iftrue':0x11,'iffalse':0x12,'jump':0x10,
        }
        if name not in ops: raise ValueError('bad v6 instruction '+name)
        self.b.append(ops[name])
        if name=='pushbyte': self.b.append(vals[0]&0xff)
        elif name in ('ifeq','ifne','iftrue','iffalse','jump'):
            assert len(vals)==1;self.branches.append((len(self.b),vals[0]));self.b+=b'\0\0\0'
        else:
            for v in vals:self.b+=u30(v)
    Asm.op=op


def extend_abc():
    # The v5 reader preserves the ABC pool and method indices, but expects at
    # most one new slot. Allow several slots per existing instance/class.
    original_output=ABC.output
    def output(self):
        old=self.r.b;out=bytearray(old[:4]);out+=self.pool.output(Reader(old))
        out+=old[self.cps_end:self.instances_start]
        r=Reader(old,self.instances_start);n=r.u30();out+=u30(n)
        for cls,start,end in self.instances_order:
            item=self.instances[cls]
            traits=self.add_instance_trait.get(cls,[])
            if not traits:out+=old[start:end]
            else:
                cp=item['trait_count_pos'];p=Reader(old,cp);p.u30()
                out+=old[start:cp]+u30(item['trait_count']+len(traits))+old[p.p:end]+b''.join(traits)
        out+=old[self.instances_end:self.bodies_start]
        r=Reader(old,self.bodies_start);count=r.u30();out+=u30(count)
        for method,start,end in self.bodies_order:
            if method not in self.replace_bodies:out+=old[start:end];continue
            orig=self.bodies[method];newcode,locals,maxstack=self.replace_bodies[method]
            p=Reader(old,start)
            for _ in range(5):p.u30()
            n=p.u30();p.sl(n)
            suffix=old[p.p:end]
            out+=u30(method)+u30(maxstack)+u30(locals)+u30(orig['scope0'])+u30(orig['scope1'])+u30(len(newcode))+newcode+suffix
        return bytes(out)
    ABC.output=output


def add_boolean_slot(abc,cls,name,namespace_index):
    pool=abc.pool
    assert name not in pool.strings,'Existing slot name collision: '+name
    q=pool.new_mn(namespace_index,name)
    qbool=pool.mnidx('','Boolean')
    # kind 0 = slot, 0 = auto-assigned slot id, vindex=0 => Boolean false
    trait=u30(q)+bytes([0])+u30(0)+u30(qbool)+u30(0)
    abc.add_instance_trait.setdefault(cls,[]).append(trait)
    return q


def check_fingerprints(abc,fp):
    for (cls,method),fingerprint in fp.items():
        got=hashlib.sha256(abc.body(cls,method)['code']).hexdigest()
        if got!=fingerprint:
            raise ValueError('Incompatible {}.{}; another patch has modified an input handler. Refusing to overwrite.'.format(cls[1],method))


def build_v8(input_path:Path,output_path:Path,compatible_variant:bool=False):
    """Add physical top-row 0 key as an immediate charge/release tap to smooth-girder v7."""
    extend_abc();extend_asm()
    expected_source='3b599182a9245b7e60689f3c79040348e1e8d5a3c11d58b588db1f9e841b657c'
    data=input_path.read_bytes();digest=hashlib.sha256(data).hexdigest()
    if digest!=expected_source and not compatible_variant:
        raise ValueError('Expected v7 SHA-256: {}; got {}. Use --compatible-variant for a compatible v7-derived SWF.'.format(expected_source,digest))
    if input_path.resolve()==output_path.resolve():raise ValueError('Input and output must be different')
    if data[:3] not in (b'FWS',b'CWS'):raise ValueError('Not an SWF')
    raw=data if data[:3]==b'FWS' else b'FWS'+data[3:8]+zlib.decompress(data[8:])
    if len(raw)!=struct.unpack_from('<I',raw,4)[0]:raise ValueError('SWF length is inconsistent')
    hits=[(a,b,c) for a,b,c,t in tag_entries(raw) if t==82]
    if len(hits)!=1:raise ValueError('Expected exactly one DoABC tag')
    tag_start,abc_tag_start,abc_tag_end=hits[0];tag=raw[abc_tag_start:abc_tag_end]
    abc_start=tag.index(b'\0',4)+1
    abc=ABC(tag[abc_start:]);pool=abc.pool
    keyboard=('ru.pragmatix.wormix.controls.system','KeyboardControlSystem')
    girder=('ru.pragmatix.wormix.crosshair','DesktopGirderCrosshair')
    frame=('ru.pragmatix.wormix.controls.sets','_-lb')
    fingerprints={
        (keyboard,'keyDownHandler'):'6905d8599e39a7cd7519e6f0e48dcabc474d706a3520b63b09523a93abd0d0f3',
        (keyboard,'keyUpHandler'):'efc6f671d7be4cfe3d239dc9b621b0f00992ef3fd1cad5ac361aa26f2b7b0be6',
        (keyboard,'activate'):'7f1464ce0477c6a42185f1eaca20b7831502e8193d30c6b997d01c431e799db3',
        (keyboard,'deactivate'):'b2018b57a44d819337d77f04df48bc9befd2ca5da914d0e0dcbabcb904292634',
        (girder,'moveLeft'):'3db2652ff7a76cd1edb0c192df89a33dcbf09a027b4a173d3cd923bff123826e',
        (girder,'moveRight'):'21e4c8e581e06299845be5311d4fea467cf22fddf2c904139aaa5732b1df7d1a',
        (frame,'onFrame'):'57446521aa5b8db42ff67d7b03ee364738d217e57bc4fbdd0353936c8f927dcd',
    }
    check_fingerprints(abc,fingerprints)
    if any('__instantShotZeroHeld' in (s or '') for s in pool.strings):
        raise ValueError('Instant-shot patch is already present')
    # Match the keyboard system's own private namespace by the field used in its original key handler.
    keyboard_code=abc.body(keyboard,'keyDownHandler')['code']
    candidates=[e[1] for i,e in enumerate(pool.multinames)
        if e and e[0] in (7,13) and pool.strings[e[2]]=='_-YK'
        and bytes([0x66])+u30(i) in keyboard_code]
    if len(candidates)!=1:raise ValueError('Could not find unique KeyboardControlSystem private namespace')
    q_held=add_boolean_slot(abc,keyboard,'__instantShotZeroHeld',candidates[0])

    q_key=pool.mnidx('','keyCode')
    q_singletons=pool.mnidx('ru.pragmatix.wormix.controller','Singletons')
    q_services=pool.mnidx('','_-t')
    q_master=pool.mnidx('','gameMaster')
    q_localturn=pool.mnidx('ru.pragmatix.wormix.game:IGameMaster','localTurn')
    q_unit=pool.mnidx('ru.pragmatix.wormix.game:IGameMaster','activeUnit')
    q_weapon=pool.mnidx('ru.pragmatix.wormix.objects:IUnit','weapon')
    q_crosshair=pool.mnidx('','getCurrentCrosshair')
    q_isactive=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','isActive')
    q_support=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','_-Xp')
    q_is_charging=pool.mnidx('ru.pragmatix.wormix.crosshair:ICrosshair','_-q1G')
    q_actions=pool.mnidx('ru.pragmatix.wormix.pvp.action','Actions')
    q_cs_charge=pool.mnidx('','CS_CHARGE')
    q_cs_release=pool.mnidx('','CS_RELEASE')
    q_fire=pool.mnidx('','fire')

    # Implement one tap synchronously on KEY_DOWN, NOT a held Command.Shoot:
    #   Actions.fire(CS_CHARGE); Actions.fire(CS_RELEASE)
    # This uses the game's action serialization; no power fields/network format are modified.
    # Both actions are emitted before any timer/frame has time to increase charge power.
    kd=Asm()
    kd.op('getlocal1');kd.op('getproperty',q_key);kd.op('pushbyte',48);kd.op('ifne','original')
    kd.op('getlocal0');kd.op('getproperty',q_held);kd.op('iftrue','consumed')
    kd.op('getlex',q_singletons);kd.op('getproperty',q_services);kd.op('setlocal',6)
    kd.op('getlocal',6);kd.op('iffalse','original')
    kd.op('getlocal',6);kd.op('getproperty',q_master);kd.op('setlocal',6)
    kd.op('getlocal',6);kd.op('iffalse','original')
    kd.op('getlocal',6);kd.op('callproperty',q_localturn,0);kd.op('iffalse','original')
    kd.op('getlocal',6);kd.op('getproperty',q_unit);kd.op('setlocal',6)
    kd.op('getlocal',6);kd.op('iffalse','original')
    kd.op('getlocal',6);kd.op('getproperty',q_weapon);kd.op('setlocal',6)
    kd.op('getlocal',6);kd.op('iffalse','original')
    kd.op('getlocal',6);kd.op('callproperty',q_crosshair,0);kd.op('setlocal',6)
    kd.op('getlocal',6);kd.op('iffalse','original')
    kd.op('getlocal',6);kd.op('callproperty',q_isactive,0);kd.op('iffalse','original')
    kd.op('getlocal',6);kd.op('getlex',q_actions);kd.op('getproperty',q_cs_charge)
    kd.op('callproperty',q_support,1);kd.op('iffalse','original')
    kd.op('getlocal',6);kd.op('callproperty',q_is_charging,0);kd.op('iftrue','original')
    # Suppress keyboard auto-repeat and prevent repeat shots while physically held.
    kd.op('getlocal0');kd.op('pushtrue');kd.op('setproperty',q_held)
    kd.op('getlex',q_actions);kd.op('getlex',q_actions);kd.op('getproperty',q_cs_charge)
    kd.op('callpropvoid',q_fire,1)
    # If charging remains possible/active, release at once. If an instant-fire
    # crosshair already deactivated on press, don't send a redundant release.
    kd.op('getlocal',6);kd.op('callproperty',q_isactive,0);kd.op('iffalse','consumed')
    kd.op('getlocal',6);kd.op('getlex',q_actions);kd.op('getproperty',q_cs_release)
    kd.op('callproperty',q_support,1);kd.op('iffalse','consumed')
    kd.op('getlex',q_actions);kd.op('getlex',q_actions);kd.op('getproperty',q_cs_release)
    kd.op('callpropvoid',q_fire,1)
    kd.label('consumed');kd.op('returnvoid')
    kd.label('original')
    old=abc.body(keyboard,'keyDownHandler')
    abc.setbody(keyboard,'keyDownHandler',kd.bytes()+old['code'],7,max(8,old['maxstack']))

    ku=Asm()
    ku.op('getlocal1');ku.op('getproperty',q_key);ku.op('pushbyte',48);ku.op('ifne','original')
    ku.op('getlocal0');ku.op('getproperty',q_held);ku.op('iffalse','original')
    ku.op('getlocal0');ku.op('pushfalse');ku.op('setproperty',q_held)
    ku.op('returnvoid')
    ku.label('original')
    old=abc.body(keyboard,'keyUpHandler')
    abc.setbody(keyboard,'keyUpHandler',ku.bytes()+old['code'],old['locals'],max(5,old['maxstack']))

    for method in ('activate','deactivate'):
        x=Asm();x.op('getlocal0');x.op('pushfalse');x.op('setproperty',q_held)
        old=abc.body(keyboard,method)
        abc.setbody(keyboard,method,x.bytes()+old['code'],old['locals'],max(4,old['maxstack']))

    tag2=tag[:abc_start]+abc.output()
    header=struct.pack('<HI',(82<<6)|63,len(tag2))
    newraw=raw[:tag_start]+header+tag2+raw[abc_tag_end:]
    newraw=newraw[:4]+struct.pack('<I',len(newraw))+newraw[8:]
    result=b'CWS'+newraw[3:8]+zlib.compress(newraw[8:],9)
    assert b'FWS'+result[3:8]+zlib.decompress(result[8:])==newraw
    if raw[8:tag_start]!=newraw[8:tag_start] or raw[abc_tag_end:]!=newraw[tag_start+6+len(tag2):]:
        raise AssertionError('An unrelated SWF tag changed')
    patched=ABC(tag2[abc_start:])
    assert len(patched.bodies)==len(abc.bodies)==48631
    changed={abc.instances[keyboard]['traits'][n] for n in ('keyDownHandler','keyUpHandler','activate','deactivate')}
    assert len(changed)==4
    for method,before in abc.bodies.items():
        after=patched.bodies[method]
        if method in changed:assert before['code']!=after['code'],method
        else:assert before['code']==after['code'],'Other method changed: {}'.format(method)
    assert patched.instances[keyboard]['trait_count']==abc.instances[keyboard]['trait_count']+1
    for (cls,name),fingerprint in fingerprints.items():
        if cls!=keyboard: assert hashlib.sha256(patched.body(cls,name)['code']).hexdigest()==fingerprint
    assert len(patched.pool.strings)==len(abc.pool.strings)+1
    assert len(patched.pool.multinames)==len(abc.pool.multinames)+1
    output_path.write_bytes(result)
    print('v8:',output_path,'bytes:',len(result),'SHA256:',hashlib.sha256(result).hexdigest())
    print('PASS: {} methods; only four KeyboardControlSystem handlers changed. All other game code and serializers identical.'.format(len(abc.bodies)))
    if digest!=expected_source:print('PASS: compatible SWF with unrelated patches structurally preserved')

if __name__=='__main__':
    p=argparse.ArgumentParser(description='ArenaGuard zero key instant one-tap fire patch (from v7)')
    p.add_argument('input',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--compatible-variant',action='store_true',help='Allow v7-derived SWF with unrelated modifications, after verifying four keyboard and three girder/frame method fingerprints')
    args=p.parse_args()
    build_v8(args.input,args.output,args.compatible_variant)
'''

_OPPONENT_SOURCE = r'''

#!/usr/bin/env python3
"""ArenaGuard opponent arsenal v8: safe native graphic Q-menu read-only opponent view.

Usage:
    python3 arena_opponent_arsenal_patcher.py game.swf game-arsenal.swf [--login-bin login.bin]

Requires only Python 3 standard library. Supports CWS and FWS SWFs; preserves
all unrelated tags and ActionScript methods, class traits and resources.
Runs with or without optional login patch; upgrades existing v5/v6/v7 builds.
Refuses unknown game hook layouts or unknown installed overlay variants.

Security: the optional login BIN includes authentication material. Patched SWFs
must be treated as credential-bearing, not posted to public repositories.
"""
from __future__ import annotations
from pathlib import Path
import struct,zlib,hashlib,json,argparse,sys
from collections import Counter

class R:
 def __init__(self,b,pos=0):self.b=b;self.p=pos
 def x(self,n): a=self.b[self.p:self.p+n];assert len(a)==n,(self.p,n);self.p+=n;return a
 def b1(self):return self.x(1)[0]
 def u16(self):return int.from_bytes(self.x(2),'little')
 def u32(self):return int.from_bytes(self.x(4),'little')
 def u30(self):
  result=0
  for shift in range(0,35,7):
   x=self.b1();result|=(x&0x7f)<<shift
   if x<128:return result
  raise ValueError('varint')
 def s24(self): return int.from_bytes(self.x(3),'little',signed=True)

def vu(n):
 assert 0 <=n<=0xffffffff,n
 a=bytearray()
 while n>=128:a.append((n&127)|128);n>>=7
 a.append(n)
 return bytes(a)

def trait(r):
 idx=r.u30(); kindattrs=r.b1();kind=kindattrs&15;attr=kindattrs>>4
 dat=[]
 if kind in (0,6):
  slot_id=r.u30(); type_name=r.u30();vindex=r.u30()
  if vindex:r.b1()
 elif kind in (1,2,3):dat=[r.u30(),r.u30()]
 elif kind==4:r.u30();r.u30()
 elif kind==5:r.u30();r.u30()
 else:raise Exception(f'trait kind {kind} at position {r.p} name {idx} kindattrs {kindattrs:02x}')
 if attr&4:
  for _ in range(r.u30()):r.u30()
 return idx,kind,dat

def traits(r):return [trait(r) for _ in range(r.u30())]

class ABC:
 def __init__(self,b):
  self.b=b;r=R(b);self.r=r
  self.minor=r.u16();self.major=r.u16()
  ni=r.u30();self.ints=[0]+[r.u30() for _ in range(ni-1)]
  ni=r.u30();self.uints=[0]+[r.u30() for _ in range(ni-1)]
  ni=r.u30();self.doubles=[0.]+[struct.unpack('<d',r.x(8))[0] for _ in range(ni-1)]
  self.string_start=r.p
  ns=r.u30();self.string_count=ns
  self.strings=['']
  for _ in range(ns-1):
   n=r.u30();self.strings.append(r.x(n).decode('utf8','replace'))
  self.string_end=r.p
  ns=r.u30();self.namespaces=[None]+[(r.b1(),r.u30()) for _ in range(ns-1)]
  ns=r.u30();self.nssets=[None]+[[r.u30() for _ in range(r.u30())] for _ in range(ns-1)]
  ns=r.u30();self.multinames=[None]
  for _ in range(ns-1):
   k=r.b1()
   if k in (0x07,0x0d):v=(r.u30(),r.u30())
   elif k in (0x0f,0x10):v=(r.u30(),)
   elif k in (0x11,0x12):v=()
   elif k in (0x09,0x0e):v=(r.u30(),r.u30())
   elif k in (0x1b,0x1c):v=(r.u30(),)
   elif k==0x1d: v=(r.u30(),[r.u30() for _ in range(r.u30())])
   else:raise ValueError(f'unknown multiname 0x{k:x} at {r.p}')
   self.multinames.append((k,v))
  self.method_count_start=r.p
  count=r.u30();self.methods=[]
  for _ in range(count):
   arg_count=r.u30();return_type=r.u30();args=[r.u30() for _ in range(arg_count)]; name=r.u30(); flags=r.b1()
   if flags&8:
    for _ in range(r.u30()):r.u30();r.b1()
   if flags&128:
    for _ in range(arg_count):r.u30()
   self.methods.append(dict(arg_count=arg_count,return_type=return_type,args=args,name=name,flags=flags))
  self.method_decl_end=r.p
  for _ in range(r.u30()):
   r.u30(); item_count=r.u30()
   for __ in range(item_count*2):r.u30()
  self.instances=[];count=r.u30()
  for _ in range(count):
   name=r.u30();supername=r.u30();flags=r.b1()
   if flags&8:r.u30()
   for __ in range(r.u30()):r.u30()
   iinit=r.u30();
   t=traits(r)
   self.instances.append(dict(name=name,supername=supername,iinit=iinit,traits=t))
  self.classes=[]
  for _ in range(count):self.classes.append(dict(cinit=r.u30(),traits=traits(r)))
  self.scripts=[]
  for _ in range(r.u30()): self.scripts.append(dict(init=r.u30(),traits=traits(r)))
  self.bodies={}
  self.body_count_start=r.p
  bodycount=r.u30()
  for _ in range(bodycount):
   start=r.p;method=r.u30();maxstack=r.u30();localcount=r.u30();idepth=r.u30();mdepth=r.u30()
   n=r.u30();code_start=r.p;code=r.x(n)
   for __ in range(r.u30()):
    r.u30();r.u30();r.u30();r.u30();r.u30()
   ex=traits(r);end=r.p
   self.bodies[method]=dict(start=start,end=end,code_start=code_start,code=code,maxstack=maxstack,localcount=localcount,idepth=idepth,mdepth=mdepth,exceptions=ex)
  assert r.p==len(b),(r.p,len(b))

 def mname(self,idx):
  if idx==0:return '(zero)'
  k,v=self.multinames[idx]
  if k in (7,13):
   ns,st=v;nstype, nsname=self.namespaces[ns];return f'{self.strings[nsname]}::{self.strings[st]}'
  if k in (9,14):return self.strings[v[0]]
  if k in (15,16):return self.strings[v[0]]
  return str((k,v))
 def find_multiname(self,name,namespace=None):
  l=[]
  for i,x in enumerate(self.multinames):
   if i==0:continue
   k,v=x
   if k not in (7,13):continue
   ns,nam=v
   if self.strings[nam]!=name:continue
   if namespace is None or self.strings[self.namespaces[ns][1]]==namespace:l.append(i)
  return l


# The code below operates on parsed SWF tags and ABC class/method structures,
# never on absolute offsets into a particular game build.
LOGIN_CLASS = 'ru.pragmatix.wormix.serialization.client::MobileLoginBinarySerializer'
PVP_CLASS = 'ru.pragmatix.wormix.controller.login::_-Zl'
CONFIG_CLASS = 'config::AppConfig'
ANDROID_ROUTE = 'wormix_android_2.80.1'
IOS_ROUTE = 'wormix_ios_2.80.1'


class PatchError(ValueError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def unpack_swf(swf: bytes) -> tuple[bytearray, bytes]:
    if len(swf) < 12 or swf[:3] not in (b'CWS', b'FWS'):
        raise PatchError('Only CWS and FWS SWF files are currently supported.')
    signature = swf[:3]
    try:
        uncompressed = zlib.decompress(swf[8:]) if signature == b'CWS' else swf[8:]
    except zlib.error as exc:
        raise PatchError(f'Could not decompress SWF: {exc}') from exc
    if len(uncompressed) + 8 != struct.unpack_from('<I', swf, 4)[0]:
        raise PatchError('Invalid SWF declared length')
    return bytearray(b'FWS' + swf[3:8] + uncompressed), signature


def swf_tag_records(fws: bytes):
    # RECT bit length from top five bits; then frame rate and frame count.
    off = 8
    nbits = fws[off] >> 3
    off += (5 + 4*nbits + 7)//8 + 4
    while off < len(fws):
        start = off
        if off + 2 > len(fws):
            raise PatchError('Truncated SWF tag header')
        header = int.from_bytes(fws[off:off+2], 'little')
        off += 2
        kind, length = header >> 6, header & 63
        if length == 63:
            if off + 4 > len(fws):
                raise PatchError('Truncated SWF long-tag length')
            length = int.from_bytes(fws[off:off+4], 'little')
            off += 4
        end = off + length
        if end > len(fws):
            raise PatchError('Truncated SWF tag')
        yield kind, start, off, end
        off = end


def doabc_parts(tagdata: bytes) -> tuple[bytes, bytes]:
    # DoABC (type 82) = 4 bytes flags, nul-terminated UTF-8 name, ABC body.
    if len(tagdata) < 6:
        raise PatchError('Truncated DoABC tag')
    nul = tagdata.find(b'\x00', 4)
    if nul == -1:
        raise PatchError('Invalid DoABC name (no terminator)')
    return tagdata[:nul+1], tagdata[nul+1:]


def swf_tag(kind: int, data: bytes) -> bytes:
    if len(data) >= 63:
        return ((kind << 6) | 63).to_bytes(2, 'little') + struct.pack('<I', len(data)) + data
    return ((kind << 6) | len(data)).to_bytes(2, 'little') + data


def method_in_class(a: ABC, class_name: str, trait_name: str, static: bool) -> int | None:
    matching = []
    for i, instance in enumerate(a.instances):
        if a.mname(instance['name']) != class_name:
            continue
        namespace_traits = a.classes[i]['traits'] if static else instance['traits']
        for name_index, kind, trait_values in namespace_traits:
            if kind in (1, 2, 3) and a.mname(name_index).split('::')[-1] == trait_name:
                matching.append(trait_values[1])
    if not matching:
        return None
    if len(matching) != 1:
        raise PatchError(f'Ambiguous {class_name}.{trait_name} ({len(matching)} matches)')
    method_id = matching[0]
    if method_id not in a.bodies:
        raise PatchError(f'Method {class_name}.{trait_name} lacks a bytecode body')
    return method_id


def pool_multiname(a: ABC, name: str, namespace: str) -> int:
    matches = a.find_multiname(name, namespace)
    if not matches:
        raise PatchError(f'No required ABC multiname {namespace}::{name}')
    # Duplicate, identical multiname definitions are functionally equivalent;
    # this avoids assuming a build has exactly one such entry.
    return matches[0]


def captured_auth_key(pkt: bytes) -> str:
    if len(pkt) < 19 or pkt[:3] != bytes.fromhex('57 80 01'):
        raise PatchError('Expected a framed command-1 MobileLogin .bin')
    packet_length = int.from_bytes(pkt[3:7], 'big') & 0x3fffffff
    if packet_length != len(pkt) - 7:
        raise PatchError('MobileLogin .bin packet length does not match header')
    off = 7 + 2 + 4
    dlen = int.from_bytes(pkt[off:off+2], 'big'); off += 2
    if off + dlen + 2 > len(pkt):
        raise PatchError('Device ID is truncated in .bin')
    off += dlen
    alen = int.from_bytes(pkt[off:off+2], 'big'); off += 2
    if off + alen > len(pkt):
        raise PatchError('Auth key is truncated in .bin')
    auth = pkt[off:off+alen].decode('utf8')
    if len(auth) != 32 or any(c not in '0123456789abcdefABCDEF' for c in auth):
        raise PatchError('Expected a 32-character hexadecimal MobileLogin auth key')
    return auth


class StringPoolEdits:
    """Reuse credential string indexes on re-patch, instead of leaving stale keys."""
    def __init__(self, a: ABC):
        self.a = a
        self.overrides: dict[int, str] = {}
        self.added: list[str] = []

    def ensure(self, value: str, existing_index: int | None) -> int:
        if existing_index is not None:
            if not 0 < existing_index < self.a.string_count:
                raise PatchError(f'Invalid already-patched string index {existing_index}')
            self.overrides[existing_index] = value
            return existing_index
        index = self.a.string_count + len(self.added)
        self.added.append(value)
        return index

    def update(self, index: int, value: str) -> None:
        if not 0 < index < self.a.string_count:
            raise PatchError('Cannot replace an invalid ABC string index')
        self.overrides[index] = value

    def encode(self) -> bytes:
        a = self.a
        r = R(a.b, a.string_start)
        original_count = r.u30()
        if original_count != a.string_count:
            raise PatchError('ABC string count shifted')
        output = bytearray(vu(original_count + len(self.added)))
        for i in range(1, original_count):
            start = r.p
            raw = r.x(r.u30())
            if i in self.overrides:
                replacement = self.overrides[i].encode('utf-8')
                output.extend(vu(len(replacement)) + replacement)
            else:
                output.extend(a.b[start:r.p])
        if r.p != a.string_end:
            raise PatchError('ABC string pool ended at unexpected position')
        for entry in self.added:
            raw = entry.encode('utf-8')
            output.extend(vu(len(raw)) + raw)
        return bytes(output)


def existing_login_constant(a: ABC, code: bytes) -> int | None:
    """Recognize our prior serializer injection (including the v2 buggy loop)."""
    r = R(code)
    try:
        if r.x(2) != b'\xd0\x30': return None
        if r.b1() != 0x5d: return None
        r.u30()
        if r.b1() != 0x4a: return None
        r.u30()
        if r.u30() != 0: return None
        if r.b1() != 0x80: return None
        r.u30()
        if r.b1() != 0xd7: return None
        if r.b1() != 0x2c: return None
        index = r.u30()
        if r.b1() != 0x63 or r.u30() != 4: return None
        if r.b1() != 0x24 or r.b1() != 0: return None
        if r.b1() != 0x63 or r.u30() != 5: return None
        if r.b1() != 0x10: return None
        r.s24()
        if r.b1() not in (0x09, 0xd3): return None  # with/without AVM2 label
        return index if index < a.string_count else None
    except (IndexError, ValueError, AssertionError):
        return None


def existing_pvp_constant(a: ABC, code: bytes) -> int | None:
    r = R(code)
    try:
        if r.x(3) != b'\xd0\x30\x2c': return None
        index = r.u30()
        if r.x(4) != b'\xd6\xd1\x76\x12': return None
        if not code.endswith(b'\xd2\x48'): return None
        return index if index < a.string_count else None
    except (IndexError, ValueError, AssertionError):
        return None


def validate_injected_branches(code: bytes) -> None:
    """Check AVM2 branch targets against instruction boundaries and OP_label."""
    one_u30 = {0x5d,0x80,0x2c,0x63,0x62,0xc2,0x25,0x60,0x66}
    two_u30 = {0x4a,0x46,0x4f}
    bare = {0xd0,0x30,0xd7,0x09,0xd3,0xd2,0x47,0xd6,
            0xd1,0x76,0xa0,0x85,0x48}
    jumps = {0x10,0x12,0x15}
    r = R(code)
    boundaries = set()
    branch_targets = []
    while r.p < len(code):
        start = r.p
        opcode = r.b1()
        boundaries.add(start)
        if opcode in one_u30:
            r.u30()
        elif opcode in two_u30:
            r.u30();r.u30()
        elif opcode == 0x24:  # pushbyte
            r.b1()
        elif opcode in jumps:
            relative = r.s24()
            branch_targets.append((start, r.p + relative))
        elif opcode in bare:
            pass
        else:
            raise PatchError(f'Unexpected injected AVM2 opcode 0x{opcode:02x}')
    for source,target in branch_targets:
        if not 0 <= target < len(code) or target not in boundaries:
            raise PatchError(f'Invalid AVM2 branch from {source} to {target}')
        if target < source and code[target] != 0x09:
            raise PatchError(f'AVM2 backward branch target {target} is not OP_label')


def mobile_login_code(a: ABC, string_index: int, packet_length: int) -> bytes:
    if packet_length >= (1 << 15):
        raise PatchError('MobileLogin .bin exceeds pushshort-supported packet length')
    BA = pool_multiname(a, 'ByteArray', 'flash.utils')
    write_byte = pool_multiname(a, 'writeByte', '')
    write_bytes = pool_multiname(a, 'writeBytes', 'flash.utils:IDataOutput')
    char_code_at = pool_multiname(a, 'charCodeAt', 'http://adobe.com/AS3/2006/builtin')
    c = bytearray()
    def op(code: int, *args: int):
        c.append(code)
        for arg in args: c.extend(vu(arg))
    op(0xd0);op(0x30)          # getlocal0; pushscope
    op(0x5d,BA)               # findpropstrict flash.utils::ByteArray
    op(0x4a,BA,0)             # constructprop ByteArray,0
    op(0x80,BA)               # coerce ByteArray
    op(0xd7)                  # setlocal_3 (ByteArray)
    op(0x2c,string_index)     # pushstring Latin-1 mapped packet octets
    op(0x63,4)                # setlocal 4
    op(0x24,0);op(0x63,5)     # local5 = zero
    initial_jump = len(c)
    op(0x10);c.extend(b'\x00\x00\x00')  # jump guard
    loop = len(c)
    op(0x09)                  # label: required by AVM2 for backward branches
    op(0xd3)                  # ByteArray
    op(0x62,4);op(0x62,5)     # packet string + index
    op(0x46,char_code_at,1)   # callproperty charCodeAt(i)
    op(0x4f,write_byte,1)     # callpropvoid ByteArray.writeByte(x)
    op(0xc2,5)                # inclocal_i index
    guard = len(c)
    op(0x62,5);op(0x25,packet_length)
    op(0x15);loop_branch = len(c);c.extend(b'\x00\x00\x00')
    c[initial_jump+1:initial_jump+4]=(guard-(initial_jump+4)).to_bytes(3,'little',signed=True)
    c[loop_branch:loop_branch+3]=(loop-(loop_branch+3)).to_bytes(3,'little',signed=True)
    op(0xd2);op(0xd3);op(0x4f,write_bytes,1);op(0x47)
    validate_injected_branches(bytes(c))
    return bytes(c)


def pvp_auth_code(a: ABC, string_index: int) -> bytes:
    main = pool_multiname(a,'MainConnection','ru.pragmatix.wormix.net')
    instance = pool_multiname(a,'INSTANCE','')
    get_session = pool_multiname(a,'getSessionId','')
    comma_candidates = [i for i,v in enumerate(a.strings) if v == ',']
    if not comma_candidates:
        raise PatchError('ABC missing the comma constant required by PvP session authentication')
    comma = comma_candidates[0]
    c = bytearray()
    def op(code: int, *args: int):
        c.append(code)
        for arg in args:c.extend(vu(arg))
    def branch(code: int):
        op(code);pos=len(c);c.extend(b'\x00\x00\x00');return pos
    op(0xd0);op(0x30)
    op(0x2c,string_index);op(0xd6)      # local2 = captured base auth key
    op(0xd1);op(0x76)
    early1=branch(0x12)                  # !withSession
    op(0x60,main);op(0x66,instance);op(0x46,get_session,0);op(0x76)
    early2=branch(0x12)                  # !activeSession
    op(0xd2);op(0x2c,comma)
    op(0x60,main);op(0x66,instance);op(0x46,get_session,0)
    op(0xa0);op(0xa0);op(0x85);op(0xd6) # base + ',' + live session
    done=len(c)
    for pos in (early1,early2):
        c[pos:pos+3] = (done-(pos+3)).to_bytes(3,'little',signed=True)
    op(0xd2);op(0x48)
    validate_injected_branches(bytes(c))
    return bytes(c)


def make_method_body(a: ABC, method_id: int, code: bytes,
                     stack: int, locals_count: int, exact_locals=False) -> bytes:
    body = a.bodies[method_id]
    if body['exceptions'] or a.b[body['end']-2:body['end']] != b'\x00\x00':
        raise PatchError(f'Method {method_id} has exceptions/body traits; refusing to overwrite it')
    return (vu(method_id) + vu(max(stack,body['maxstack'])) +
            vu(locals_count if exact_locals else max(locals_count,body['localcount'])) +
            vu(body['idepth']) + vu(body['mdepth']) + vu(len(code)) +
            code + b'\x00\x00')


def rebuild_abc(a: ABC, strings: StringPoolEdits,
                method_replacements: dict[int, bytes]) -> bytes:
    result = bytearray(a.b)
    # Rebuild from the end, preserving offsets of all earlier method bodies.
    for mid in sorted(method_replacements, key=lambda m:a.bodies[m]['start'], reverse=True):
        start,end = a.bodies[mid]['start'],a.bodies[mid]['end']
        result[start:end] = method_replacements[mid]
    result[a.string_start:a.string_end] = strings.encode()
    return bytes(result)


def patch_abc(a: ABC, login_pkt: bytes, auth: str) -> tuple[bytes, dict]:
    login_id = method_in_class(a,LOGIN_CLASS,'serializeCommand',static=False)
    pvp_id = method_in_class(a,PVP_CLASS,'getAuthKey',static=True)
    config_id = method_in_class(a,CONFIG_CLASS,'mainServer',static=True)
    if login_id is None and pvp_id is None and config_id is None:
        return a.b, {}
    strings = StringPoolEdits(a)
    methods = {}
    markers = {}
    if login_id is not None:
        method = a.methods[login_id]
        if method['arg_count'] != 2:
            raise PatchError('MobileLogin serializeCommand has unexpected signature')
        b = a.bodies[login_id]
        if not b['code'].startswith(b'\xd0\x30'):
            raise PatchError('MobileLogin method has unexpected entry instructions')
        already = existing_login_constant(a,b['code'])
        if already is None and any(v.startswith('\x57\x80\x01') and len(v)>30 for v in a.strings):
            raise PatchError('Existing login packet constant found but serializer injection is unrecognized; refusing to leave stale credentials')
        # Each packet byte is carried as a corresponding Latin-1 Unicode codepoint.
        stridx = strings.ensure(login_pkt.decode('latin-1'),already)
        body = mobile_login_code(a,stridx,len(login_pkt))
        methods[login_id] = make_method_body(a,login_id,body,stack=4,locals_count=6,exact_locals=True)
        markers['login']={'method_id':login_id, 'existing_patch_reused':already is not None}
    if pvp_id is not None:
        method = a.methods[pvp_id]
        if method['arg_count'] != 1:
            raise PatchError('getAuthKey method has unexpected signature')
        b = a.bodies[pvp_id]
        if not b['code'].startswith(b'\xd0\x30'):
            raise PatchError('getAuthKey method has unexpected entry instructions')
        already = existing_pvp_constant(a,b['code'])
        stridx = strings.ensure(auth,already)
        methods[pvp_id] = make_method_body(a,pvp_id,pvp_auth_code(a,stridx),stack=4,locals_count=3)
        markers['pvp']={'method_id':pvp_id,'existing_patch_reused':already is not None}
    if config_id is not None:
        code = a.bodies[config_id]['code']
        old_indices = [i for i,v in enumerate(a.strings) if v==ANDROID_ROUTE]
        new_indices = [i for i,v in enumerate(a.strings) if v==IOS_ROUTE]
        def getter_uses(index):
            return (b'\x2c'+vu(index)) in code
        old_used = [i for i in old_indices if getter_uses(i)]
        new_used = [i for i in new_indices if getter_uses(i)]
        if len(old_used)==1 and not new_used:
            strings.update(old_used[0],IOS_ROUTE)
            markers['endpoint']={'method_id':config_id,'old':ANDROID_ROUTE,'new':IOS_ROUTE}
        elif len(new_used)==1 and not old_used:
            markers['endpoint']={'method_id':config_id,'already_ios':True}
        else:
            raise PatchError('Could not uniquely identify AppConfig.mainServer Android/iOS path string')
    newbytes = rebuild_abc(a,strings,methods)
    changed = ABC(newbytes)
    if len(changed.methods) != len(a.methods) or changed.instances != a.instances or changed.classes != a.classes or changed.scripts != a.scripts:
        raise PatchError('ABC class/method structure changed unexpectedly')
    if len(changed.bodies) != len(a.bodies):
        raise PatchError('ABC method count changed unexpectedly')
    # All original method bodies except the explicitly targeted ones must be identical.
    for method_id,body in a.bodies.items():
        if method_id not in methods and changed.bodies[method_id]['code'] != body['code']:
            raise PatchError(f'Unrelated method #{method_id} changed!')
    for method_id in methods:
        # Compare full modified bodies (including limits) against what we encoded.
        start,end=changed.bodies[method_id]['start'],changed.bodies[method_id]['end']
        if newbytes[start:end] != methods[method_id]:
            raise PatchError(f'Patched bytecode round-trip failed for method #{method_id}')
    if login_id is not None:
        string_id = existing_login_constant(changed,changed.bodies[login_id]['code'])
        if string_id is None or changed.strings[string_id].encode('latin-1') != login_pkt:
            raise PatchError('Embedded login packet does not match .bin byte-for-byte')
    if pvp_id is not None:
        string_id = existing_pvp_constant(changed,changed.bodies[pvp_id]['code'])
        if string_id is None or changed.strings[string_id] != auth:
            raise PatchError('Embedded PvP base auth key differs from .bin')
    if config_id is not None:
        methodcode = changed.bodies[config_id]['code']
        ios_idxs = [i for i,x in enumerate(changed.strings) if x==IOS_ROUTE]
        if not any((b'\x2c'+vu(i)) in methodcode for i in ios_idxs):
            raise PatchError('iOS WebSocket constant did not reach AppConfig.mainServer')
    return newbytes, markers


def patch_swf(source: bytes, packet: bytes, compression='keep') -> tuple[bytes,dict]:
    auth = captured_auth_key(packet)
    fws, original_signature = unpack_swf(source)
    records = list(swf_tag_records(fws))
    changes = []
    tag_edits = []
    totals = Counter()
    for kind,start,data_start,end in records:
        if kind != 82:
            continue
        preamble,abc_bytes = doabc_parts(bytes(fws[data_start:end]))
        a = ABC(abc_bytes)
        changed,markers = patch_abc(a,packet,auth)
        totals.update(markers.keys())
        if markers:
            changes.append({'tag_start':start,'modified':markers,'method_count':len(a.methods)})
            tag_edits.append((start,end,swf_tag(82,preamble+changed)))
    for requirement in ('login','pvp','endpoint'):
        if totals[requirement] != 1:
            raise PatchError(f'Expected exactly one {requirement} implementation, found {totals[requirement]}; no SWF written')
    for start,end,replacement in reversed(tag_edits):
        fws[start:end] = replacement
    fws[4:8] = struct.pack('<I',len(fws))
    if compression == 'keep': compression = original_signature.decode().lower()
    if compression not in ('cws','fws'):
        raise PatchError('Unknown output compression; choose keep, cws or fws')
    if compression == 'cws':
        output = b'CWS' + fws[3:8] + zlib.compress(fws[8:],9)
    else:
        output = bytes(fws)
    # Re-read tags and ensure other bytes stayed untouched. Output is always
    # reparsed in memory before any write.
    result_fws,_ = unpack_swf(output)
    old_tags = list(swf_tag_records(bytes(unpack_swf(source)[0])))
    new_tags = list(swf_tag_records(result_fws))
    if len(old_tags) != len(new_tags):
        raise PatchError('SWF tag count changed unexpectedly')
    original_unpacked,_ = unpack_swf(source)
    for (k,s,d,e),(k2,s2,d2,e2) in zip(old_tags,new_tags):
        if k!=k2 or (k!=82 and original_unpacked[s:e]!=result_fws[s2:e2]):
            raise PatchError('An unrelated SWF tag changed')
    report = {
        'status':'pass',
        'input_sha256':sha256(source),
        'output_sha256':sha256(output),
        'login_bin_sha256':sha256(packet),
        'input_format':original_signature.decode(),
        'output_format':compression.upper(),
        'tag_count':len(new_tags),
        'modified_methods':['MobileLoginBinarySerializer.serializeCommand', '_-Zl.getAuthKey'],
        'main_websocket_path':IOS_ROUTE,
        'platform_name_modified':False,
        'target_abc_tags':changes,
        'verification':{
            'login_packet_exact':True,
            'pvp_base_key_from_login_bin':True,
            'dynamic_pvp_session_preserved':True,
            'untouched_method_bytecode_identical':True,
            'injected_avm2_branch_targets_valid':True,
            'unrelated_swf_tags_identical':True,
            'runtime_test_performed':False
        },
    }
    return output,report


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input_swf',type=Path,help='Any compatible ArenaGuard game SWF, including weapon/UI mods')
    ap.add_argument('login_bin',type=Path,help='Captured framed MobileLogin command (private)')
    ap.add_argument('output_swf',type=Path,help='Destination patched SWF')
    ap.add_argument('--compression',choices=['keep','cws','fws'],default='keep',
                    help='SWF output compression (default: preserve input)')
    ap.add_argument('--report',type=Path,help='Optional JSON report without raw authentication values')
    args=ap.parse_args(argv)
    if args.input_swf.resolve()==args.output_swf.resolve():
        ap.error('Input and output SWF must have different paths')
    try:
        result,report=patch_swf(args.input_swf.read_bytes(),args.login_bin.read_bytes(),args.compression)
        args.output_swf.parent.mkdir(parents=True,exist_ok=True)
        args.output_swf.write_bytes(result)
        if args.report:
            args.report.parent.mkdir(parents=True,exist_ok=True)
            args.report.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(f'PASS: wrote {args.output_swf} ({len(result):,} bytes)')
        print(f'WebSocket path: /{IOS_ROUTE}/wss/')
        print('Preserved all unrelated ABC methods and SWF tags.')
        print('Warning: output SWF contains authentication material from login.bin.')
    except (PatchError,ValueError,IndexError,AssertionError,UnicodeError,EOFError,OSError) as err:
        print(f'ERROR: {err}',file=sys.stderr)
        return 1
    return 0




# -------- Opponent arsenal overlay extension (self-contained) --------
MOD_CLASS='wormixmod::OpponentArsenal'
PVP_HOOK_CLASS='ru.pragmatix.wormix.pvp.controllers::PvpRequestController'
KEY_CLASS='ru.pragmatix.wormix.controls.system::KeyboardControlSystem'
MOD_TAG_NAME=b'OpponentArsenalMod\x00'

class Builder:
 def __init__(self):
  # ABC string index 0 means UNDEFINED, not the empty-string namespace.
  # Store the public/package empty name as a real string at index 1,
  # otherwise the Flash VM tries to resolve `undefined::Object` (#1014).
  self.strings=['', '']; self.namespaces=[None]; self.nssets=[None]; self.mnames=[None]
  self.uints=[0]; self.doubles=[0.0]
  self.names={}
 def s(self,x):
  if x=='':return 1  # index 0 is a sentinel; empty package name is index 1
  if x in self.strings:return self.strings.index(x)
  self.strings.append(x);return len(self.strings)-1
 def ns(self,name,kind=0x16):
  idx=self.s(name)
  a=(kind,idx)
  if a in self.namespaces:return self.namespaces.index(a)
  self.namespaces.append(a);return len(self.namespaces)-1
 def q(self,namespace,name):
  ns=self.ns(namespace);st=self.s(name);a=(0x07,(ns,st))
  if a in self.mnames:return self.mnames.index(a)
  self.mnames.append(a);return len(self.mnames)-1
 def runtime(self):
  # MultinameL consumes one runtime property-name operand; namespace is static.
  # RTQNameL (0x11) would consume TWO operands and fail AVM2 verification.
  public=self.ns('')
  nsset=[public]
  if nsset not in self.nssets:self.nssets.append(nsset)
  a=(0x1b,(self.nssets.index(nsset),))
  if a not in self.mnames:self.mnames.append(a)
  return self.mnames.index(a)
 def uint(self,n):
  if n not in self.uints:self.uints.append(n)
  return self.uints.index(n)
 def dbl(self,n):
  if n not in self.doubles:self.doubles.append(n)
  return self.doubles.index(n)
 def constants(self):
  o=bytearray(b'\x10\x00')  # 16.0 minor
  o.extend(b'\x2e\x00')   # 46.0 major
  o.extend(vu(1))        # no int values
  o.extend(vu(len(self.uints)))
  for n in self.uints[1:]:o.extend(vu(n))
  o.extend(vu(len(self.doubles)))
  for n in self.doubles[1:]:o.extend(struct.pack('<d',n))
  o.extend(vu(len(self.strings)))
  for s in self.strings[1:]:
   b=s.encode('utf8');o.extend(vu(len(b))+b)
  o.extend(vu(len(self.namespaces)))
  for kind,sid in self.namespaces[1:]:o.append(kind);o.extend(vu(sid))
  o.extend(vu(len(self.nssets)))
  for item in self.nssets[1:]:
   o.extend(vu(len(item)))
   for n in item:o.extend(vu(n))
  o.extend(vu(len(self.mnames)))
  for kind,args in self.mnames[1:]:
   o.append(kind)
   for arg in args:o.extend(vu(arg))
  return bytes(o)

class ASM:
 def __init__(self):self.b=bytearray();self.labels={};self.jumps=[]
 def op(self,opc,*args):
  self.b.append(opc)
  for x in args:self.b.extend(vu(x))
 def mark(self,name,back=False):
  if name in self.labels:raise ValueError('duplicate label '+name)
  self.labels[name]=len(self.b)
  if back:self.op(0x09) # AVM2 backward branches MUST land on OP_label
 def br(self,opc,target):
  self.b.append(opc);off=len(self.b);self.b.extend(b'\x00'*3);self.jumps.append((off,target))
 def out(self):
  for off,name in self.jumps:
   if name not in self.labels:raise ValueError('missing label '+name)
   delta=self.labels[name]-(off+3)
   self.b[off:off+3]=delta.to_bytes(3,'little',signed=True)
  return bytes(self.b)

# Some VM opcode helpers; AVM2 methods require getlocal0/pushscope prologue.
def loc(n):return ((0xd0+n,None) if n<4 else (0x62,n))
def setloc(n):return ((0xd4+n,None) if n<4 else (0x63,n))
def get(a,n):
 c,operand=loc(n);a.op(c,*(() if operand is None else (operand,)))
def put(a,n):
 c,operand=setloc(n);a.op(c,*(() if operand is None else (operand,)))

def build_mod_abc():
 """ArenaGuard-native read-only BagMenuViewDesktop backed by the battle profiles.

 Uses the SAME BagMenuCellInfo -> _-JH -> _-918 renderer as the player's Q
 menu. Profile vector is the converted UserProfile vector produced by
 PvpRequestController.updateProfiles, not raw network structures.
 """
 b=Builder();q=b.q
 Q={
  'Object':q('','Object'),'Void':q('','void'),'Boolean':q('','Boolean'),
  'mod':q('wormixmod','OpponentArsenal'),
  'capture':q('','capture'), 'onKeyDown':q('','onKeyDown'),'onKeyUp':q('','onKeyUp'),'hide':q('','hide'),
  'profiles':q('','profiles'),'overlay':q('','overlay'),'shade':q('','shade'),'pressed':q('','pressed'),
  'keyCode':q('','keyCode'), 'userProfile':q('','userProfile'),
  'getId':q('','getId'),'Application':q('','Application'),
  'length':q('','length'),'getBattleBackpack':q('','getBattleBackpack'),
  'BackpackHelper':q('ru.pragmatix.wormix.model.user','_-H1i'),
  'getBackpackDataXY':q('','getBackpackDataXY'),
  'BagBase':q('ru.pragmatix.wormix.gui.battle.bag','_-JH'),
  'rows':q('','_-9q'),'cols':q('','_-bw'),'factory':q('','_-212'),
  'ListCollection':q('feathers.data','ListCollection'),
  'BagCell':q('ru.pragmatix.wormix.model.battle','BagMenuCellInfo'),
  'fillCell':q('','_-HR'),'addItem':q('','addItem'),
  'screenNavigator':q('','screenNavigator'),'activeScreenID':q('','activeScreenID'),
  'activeScreen':q('','activeScreen'),
  'screenConst':q('ru.pragmatix.wormix.gui.screen','_-FR'),
  'BATTLE_SCENE':q('','BATTLE_SCENE'),
  'addChild':q('','addChild'),'removeFromParent':q('','removeFromParent'),
  'touchable':q('','touchable'),
  'Quad':q('starling.display','Quad'),'stageWidth':q('','stageWidth'),
  'stageHeight':q('','stageHeight'),'INSTANCE':q('','INSTANCE'),
  'alpha':q('','alpha'),
 }
 arridx=b.runtime()
 dim=b.uint(0x0b1020); opacity=b.dbl(0.70)
 # --- capture(Vector.<UserProfile>):void ---
 a=ASM();a.op(0xd0);a.op(0x30)
 a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
 a.op(0x60,Q['mod']);get(a,1);a.op(0x61,Q['profiles'])
 a.op(0x47);capture=a.out()
 # --- hide():void ---
 a=ASM();a.op(0xd0);a.op(0x30)
 a.op(0x60,Q['mod']);a.op(0x27);a.op(0x61,Q['pressed'])
 a.op(0x60,Q['mod']);a.op(0x66,Q['overlay']);a.br(0x12,'no_view')
 a.op(0x60,Q['mod']);a.op(0x66,Q['overlay']);a.op(0x26);a.op(0x4f,Q['removeFromParent'],1)
 a.op(0x60,Q['mod']);a.op(0x20);a.op(0x61,Q['overlay'])
 a.mark('no_view')
 a.op(0x60,Q['mod']);a.op(0x66,Q['shade']);a.br(0x12,'no_shade')
 a.op(0x60,Q['mod']);a.op(0x66,Q['shade']);a.op(0x26);a.op(0x4f,Q['removeFromParent'],1)
 a.op(0x60,Q['mod']);a.op(0x20);a.op(0x61,Q['shade'])
 a.mark('no_shade');a.op(0x47)
 hide=a.out()
 # --- onKeyUp(event:Object):void ---
 a=ASM();a.op(0xd0);a.op(0x30)
 get(a,1);a.op(0x66,Q['keyCode']);a.op(0x24,79);a.br(0x14,'up_done')
 a.op(0x60,Q['mod']);a.op(0x27);a.op(0x61,Q['pressed'])
 a.mark('up_done');a.op(0x47)
 onup=a.out()
 # --- onKeyDown(event:Object):void ---
 # locals: 2=profileVector,3=index,4=profile,5=weaponArray,
 # 6=ListCollection,7=BagMenuCellInfo,8=weaponIndex,9=BagMenuView,
 # 10=localUserId,11=activeGameScreen,12=Quad.
 a=ASM();a.op(0xd0);a.op(0x30)
 get(a,1);a.op(0x66,Q['keyCode']);a.op(0x24,79);a.br(0x14,'done')
 a.op(0x60,Q['mod']);a.op(0x66,Q['pressed']);a.br(0x11,'done')
 a.op(0x60,Q['mod']);a.op(0x26);a.op(0x61,Q['pressed'])
 a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.br(0x12,'done')
 a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.op(0x66,Q['activeScreenID'])
 a.op(0x60,Q['screenConst']);a.op(0x66,Q['BATTLE_SCENE']);a.br(0x14,'done')
 # Toggle the read-only view off.
 a.op(0x60,Q['mod']);a.op(0x66,Q['overlay']);a.br(0x12,'open')
 a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
 a.op(0x60,Q['mod']);a.op(0x26);a.op(0x61,Q['pressed']) # latch key until keyup
 a.br(0x10,'done')
 a.mark('open')
 a.op(0x60,Q['mod']);a.op(0x66,Q['profiles']);a.br(0x12,'done')
 a.op(0x60,Q['Application']);a.op(0x66,Q['userProfile']);a.br(0x12,'done')
 a.op(0x60,Q['Application']);a.op(0x66,Q['userProfile']);a.op(0x46,Q['getId'],0);put(a,10)
 a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.op(0x66,Q['activeScreen']);put(a,11)
 get(a,11);a.br(0x12,'done')
 a.op(0x60,Q['mod']);a.op(0x66,Q['profiles']);put(a,2)
 a.op(0x24,0);put(a,3)
 a.br(0x10,'pguard')
 a.mark('ploop',back=True)
 get(a,2);get(a,3);a.op(0x66,arridx);put(a,4)
 get(a,4);a.br(0x12,'pnext')
 get(a,4);a.op(0x46,Q['getId'],0);get(a,10);a.br(0x13,'pnext')
 # Read the same opponent BattleBackpack used by the game, not raw ids.
 a.op(0x60,Q['BackpackHelper'])
 get(a,4);a.op(0x46,Q['getBattleBackpack'],0)
 a.op(0x60,Q['BagBase']);a.op(0x66,Q['rows'])
 a.op(0x60,Q['BagBase']);a.op(0x66,Q['cols'])
 a.op(0x46,Q['getBackpackDataXY'],3);put(a,5)
 get(a,5);a.br(0x12,'pnext')
 # Clone the Q-menu's BagMenuCellInfo model for each cell, including empties.
 a.op(0x5d,Q['ListCollection']);a.op(0x4a,Q['ListCollection'],0);put(a,6)
 a.op(0x24,0);put(a,8)
 a.br(0x10,'wguard')
 a.mark('wloop',back=True)
 a.op(0x5d,Q['BagCell']);a.op(0x4a,Q['BagCell'],0);put(a,7)
 get(a,7);get(a,5);get(a,8);a.op(0x66,arridx);a.op(0x4f,Q['fillCell'],1)
 get(a,6);get(a,7);a.op(0x4f,Q['addItem'],1)
 a.op(0xc2,8)
 a.mark('wguard')
 get(a,8);get(a,5);a.op(0x66,Q['length']);a.br(0x15,'wloop')
 # Use the exact Q-menu class factory, same icon grid, layout and counters.
 a.op(0x60,Q['BagBase']);get(a,6);a.op(0x46,Q['factory'],1);put(a,9)
 get(a,9);a.op(0x27);a.op(0x61,Q['touchable'])  # NOT selectable, not even by tapping
 # Darkening backdrop (Starling Quad) to distinguish enemy arsenal.
 a.op(0x5d,Q['Quad'])
 a.op(0x60,Q['Application']);a.op(0x66,Q['INSTANCE']);a.op(0x66,Q['stageWidth'])
 a.op(0x60,Q['Application']);a.op(0x66,Q['INSTANCE']);a.op(0x66,Q['stageHeight'])
 a.op(0x2e,dim)
 a.op(0x4a,Q['Quad'],3);put(a,12)
 get(a,12);a.op(0x2f,opacity);a.op(0x61,Q['alpha'])
 get(a,12);a.op(0x27);a.op(0x61,Q['touchable'])
 get(a,11);get(a,12);a.op(0x4f,Q['addChild'],1)
 get(a,11);get(a,9);a.op(0x4f,Q['addChild'],1)
 a.op(0x60,Q['mod']);get(a,12);a.op(0x61,Q['shade'])
 a.op(0x60,Q['mod']);get(a,9);a.op(0x61,Q['overlay'])
 a.br(0x10,'done')
 a.mark('pnext')
 a.op(0xc2,3)
 a.mark('pguard')
 get(a,3);get(a,2);a.op(0x66,Q['length']);a.br(0x15,'ploop')
 a.mark('done');a.op(0x47)
 ondown=a.out()

 methods=[(0,Q['Void'],[]),(0,Q['Void'],[]),(0,Q['Void'],[]),
          (1,Q['Void'],[Q['Object']]),(1,Q['Void'],[Q['Object']]),
          (1,Q['Void'],[Q['Object']]),(0,Q['Void'],[])]
 a=ASM();a.op(0xd0);a.op(0x30);a.op(0xd0);a.op(0x49,0);a.op(0x47);iinit=a.out()
 a=ASM();a.op(0xd0);a.op(0x30);a.op(0x47);cinit=a.out()
 a=ASM();a.op(0xd0);a.op(0x30)
 a.op(0x5d,Q['mod']);a.op(0x60,Q['Object']);a.op(0x30)
 a.op(0x60,Q['Object']);a.op(0x58,0);a.op(0x1d);a.op(0x68,Q['mod']);a.op(0x47)
 scriptinit=a.out()
 codes=[(iinit,2,1,4,5),(cinit,1,1,3,4),(scriptinit,3,1,1,3),
        (capture,3,2,3,4),(ondown,8,13,3,4),(onup,2,2,3,4),(hide,3,1,3,4)]
 output=bytearray(b.constants())
 output.extend(vu(len(methods)))
 for argc,ret,args in methods:
  output.extend(vu(argc)+vu(ret))
  for arg in args:output.extend(vu(arg))
  output.extend(vu(0));output.append(0)
 output.extend(vu(0))
 output.extend(vu(1));output.extend(vu(Q['mod'])+vu(Q['Object']))
 output.append(0);output.extend(vu(0));output.extend(vu(0));output.extend(vu(0))
 output.extend(vu(1))  # cinit method 1
 output.extend(vu(8))  # four static slots + four static methods
 for name,typeq in [('profiles',Q['Object']),('overlay',Q['Object']),
                    ('shade',Q['Object']),('pressed',Q['Boolean'])]:
  output.extend(vu(Q[name]));output.append(0);output.extend(vu(0)+vu(typeq)+vu(0))
 for i,name in enumerate(('capture','onKeyDown','onKeyUp','hide'),3):
  output.extend(vu(Q[name]));output.append(1);output.extend(vu(0)+vu(i))
 output.extend(vu(1))
 output.extend(vu(2));output.extend(vu(1))
 output.extend(vu(Q['mod']));output.append(4);output.extend(vu(1)+vu(0))
 output.extend(vu(len(codes)))
 for i,(code,maxstack,localcount,idepth,mdepth) in enumerate(codes):
  output.extend(vu(i)+vu(maxstack)+vu(localcount)+vu(idepth)+vu(mdepth)+vu(len(code))+code)
  output.extend(vu(0)+vu(0))
 abc=bytes(output)
 parsed=ABC(abc)
 assert len(parsed.methods)==7 and len(parsed.instances)==1 and len(parsed.bodies)==7
 assert parsed.mname(parsed.instances[0]['name'])==MOD_CLASS
 return abc,{'class':MOD_CLASS,'renderer':'original _-JH -> _-918',
             'data':'PvpRequestController converted UserProfile -> getBattleBackpack -> BagMenuCellInfo',
             'methods':{str(i):len(code) for i,(code,*_) in enumerate(codes)},'size':len(abc)}


def original_abc_with_hooks(abc:bytes)->tuple[bytes,dict]:
 a=ABC(abc)
 targets={
  'capture':method_in_class(a,PVP_HOOK_CLASS,'updateProfiles',False),
  'keydown':method_in_class(a,KEY_CLASS,'keyDownHandler',False),
  'keyup':method_in_class(a,KEY_CLASS,'keyUpHandler',False),
  'deactivate':method_in_class(a,KEY_CLASS,'deactivate',False),
 }
 if not any(v is not None for v in targets.values()):return abc,{}
 if any(v is None for v in targets.values()):
  raise PatchError('Found only some required opponent overlay hook methods')
 # Add a namespace and three method references to the original ABC constant pools.
 strings=['wormixmod','OpponentArsenal','capture','onKeyDown','onKeyUp','hide']
 extra_strings=[]
 indexes={}
 for s in strings:
  matches=[i for i,x in enumerate(a.strings) if x==s]
  if matches:indexes[s]=matches[0]
  else:indexes[s]=a.string_count+len(extra_strings);extra_strings.append(s)
 nspool=a.namespaces
 nsindex=next((i for i,x in enumerate(nspool) if x and x[0]==0x16 and a.strings[x[1]]=='wormixmod'),None)
 addns=nsindex is None
 if addns:nsindex=len(nspool)
 qref={}
 extras=[]
 def mref(ns,name):
  for i,m in enumerate(a.multinames):
   if not m or m[0] not in (7,13):continue
   pn,st=m[1]
   namespace_name=a.strings[a.namespaces[pn][1]]
   if namespace_name==ns and a.strings[st]==name:return i
  nameidx=indexes[name]
  pack=(nsindex if ns else publicns,nameidx)
  for i,entry in enumerate(extras):
   if entry==pack:return len(a.multinames)+i
  extras.append(pack);return len(a.multinames)+len(extras)-1
 publicns=next(i for i,x in enumerate(nspool) if x and x[0]==0x16 and a.strings[x[1]]=='')
 qclass=mref('wormixmod','OpponentArsenal')
 qcapture=mref('','capture');qdown=mref('','onKeyDown');qup=mref('','onKeyUp');qhide=mref('','hide')
 # Identify pool byte positions exactly using the generic ABC reader.
 r=R(abc,a.string_end)
 ns_start=r.p; count=r.u30()
 for _ in range(count-1):r.b1();r.u30()
 ns_end=r.p
 r.u30(); # namespace_set count
 nsets=len(a.nssets)-1
 for _ in range(nsets):
  count2=r.u30()
  for __ in range(count2):r.u30()
 mn_start=r.p; count=r.u30()
 for _ in range(count-1):
  k=r.b1()
  if k in (7,13,9,14):r.u30();r.u30()
  elif k in (15,16,27,28):r.u30()
  elif k in (17,18):pass
  elif k==29:
   r.u30();n=r.u30()
   for __ in range(n):r.u30()
  else:raise PatchError(f'Unknown multiname kind {k}')
 mn_end=r.p
 assert mn_end==a.method_count_start
 # Modified only the beginning of the key handlers and end of updateProfiles.
 def callmod(methodq,with_arg=True):
  return bytes([0x60])+vu(qclass)+(bytes([0xd1]) if with_arg else b'')+bytes([0x4f])+vu(methodq)+vu(1 if with_arg else 0)
 replacement={}
 for key,qmethod in (('keydown',qdown),('keyup',qup),('deactivate',qhide)):
  mid=targets[key]; body=a.bodies[mid];code=body['code']
  if body['exceptions']:
   raise PatchError('Incompatible keyboard method exception table')
  # The working smooth-girder v7 and instant-fire v8 handlers already carry
  # prefixes before their d0 30 prologue. Inject an independent overlay hook
  # before that code: O is handled by the overlay; 0 by instant fire.
  injected=callmod(qmethod,with_arg=key!='deactivate')+code
  # All original branch source/target offsets shift by the same amount.
  replacement[mid]=encode_body(a,mid,injected)
 mid=targets['capture'];body=a.bodies[mid];code=body['code']
 if not code.startswith(b'\xd0\x30') or not code.endswith(b'\x47') or body['exceptions']:
  raise PatchError('Incompatible PvpRequestController.updateProfiles body')
 # Insert BEFORE final returnvoid. Prior branches targeting return now execute hook.
 replacement[mid]=encode_body(a,mid,code[:-1]+bytes([0x60])+vu(qclass)+b'\xd2\x4f'+vu(qcapture)+b'\x01\x47')
 output=bytearray(abc)
 for mid in sorted(replacement,key=lambda mid:a.bodies[mid]['start'],reverse=True):
  body=a.bodies[mid];output[body['start']:body['end']]=replacement[mid]
 # Insert new multinames, namespace and strings without disturbing original indices.
 new_mns=vu(len(a.multinames)+len(extras))+abc[mn_start+len(vu(len(a.multinames))):mn_end]
 for ns_idx,nam in extras:new_mns+=bytes([0x07])+vu(ns_idx)+vu(nam)
 output[mn_start:mn_end]=new_mns
 if addns:
  new_ns=vu(len(nspool)+1)+abc[ns_start+len(vu(len(nspool))):ns_end]+bytes([0x16])+vu(indexes['wormixmod'])
  output[ns_start:ns_end]=new_ns
 if extra_strings:
  new_str=bytearray(vu(a.string_count+len(extra_strings)))
  r=R(abc,a.string_start);r.u30();new_str.extend(abc[r.p:a.string_end])
  for s in extra_strings:
   encoded=s.encode('utf8');new_str.extend(vu(len(encoded))+encoded)
  output[a.string_start:a.string_end]=new_str
 new=bytes(output)
 p=ABC(new)
 assert all(p.bodies[mid]['code']==replacement_code_from_body(replacement[mid]) for mid in replacement)
 assert p.instances==a.instances and p.classes==a.classes and p.scripts==a.scripts
 for i,ob in a.bodies.items():
  if i not in replacement and p.bodies[i]['code']!=ob['code']:
   raise PatchError(f'Unrelated ABC method changed: {i}')
 return new,{'hooks':targets,'original_method_count':len(a.methods),'unrelated_methods_preserved':True}


def replacement_code_from_body(body:bytes):
 r=R(body)
 for i in range(5):r.u30()
 n=r.u30();return r.x(n)

def encode_body(a:ABC,mid:int,code:bytes):
 m=a.bodies[mid]
 # We require methods without body-local traits, and no exception blocks.
 if a.b[m['end']-2:m['end']]!=b'\x00\x00':
  raise PatchError(f'Unexpected body traits or exceptions in method {mid}')
 return (vu(mid)+vu(max(m['maxstack'],5))+vu(m['localcount'])+vu(m['idepth'])+
         vu(m['mdepth'])+vu(len(code))+code+b'\x00\x00')


def repair_v5_undefined_namespace(swf:bytes,compression='keep'):
 """Replace only the defective v5 overlay DoABC tag; preserve all other tags.

 This repairs the exact AVM2 namespace mistake (PackageNamespace name index 0
 -> PackageNamespace name index 1 for the real empty-string entry). The
 already-hooked original game ABC is never touched, even if it contains other
 user modifications.
 """
 fws,signature=unpack_swf(swf)
 tags=list(swf_tag_records(fws))
 modtags=[]
 for kind,start,ds,end in tags:
  if kind!=82:continue
  prefix,data=doabc_parts(bytes(fws[ds:end]))
  if prefix.endswith(MOD_TAG_NAME):modtags.append((start,end,prefix,data))
 if len(modtags)!=1:
  raise PatchError('Expected exactly one v5 OpponentArsenalMod DoABC tag')
 start,end,prefix,old_data=modtags[0]
 old=ABC(old_data)
 if len(old.instances)!=1 or old.mname(old.instances[0]['name'])!=MOD_CLASS or len(old.methods)!=7:
  raise PatchError('The installed overlay is not the known v5 class; refusing to overwrite it')
 bad_public=[i for i,x in enumerate(old.namespaces) if x and x[0]==0x16 and x[1]==0]
 if not bad_public:
  raise PatchError('Overlay does not have the v5 undefined-public-namespace problem (already fixed or customized)')
 if len(bad_public)!=1:
  raise PatchError('Unexpected number of invalid v5 public namespaces')
 # The *only* difference is the dedicated overlay class; no game ABC, login,
 # PvP hooks, weapon methods, or graphics/resources are rewritten.
 fixed,details=build_mod_abc()
 checked=ABC(fixed)
 assert all(x[1]!=0 for x in checked.namespaces[1:] if x[0]==0x16)
 fws[start:end]=swf_tag(82,prefix+fixed)
 fws[4:8]=struct.pack('<I',len(fws))
 if compression=='keep':compression=signature.decode('ascii').lower()
 if compression=='cws':result=b'CWS'+fws[3:8]+zlib.compress(fws[8:],9)
 elif compression=='fws':result=bytes(fws)
 else:raise PatchError('Unsupported compression: '+compression)
 parsed,_=unpack_swf(result)
 finaltags=list(swf_tag_records(parsed))
 if len(finaltags)!=len(tags):raise PatchError('Unexpected SWF tag count during v5 repair')
 oldfws,_=unpack_swf(swf)
 for (k,st,ds,fin),(k2,st2,ds2,fin2) in zip(tags,finaltags):
  if k!=k2:raise PatchError('Tag kind unexpectedly changed')
  if st!=start and oldfws[st:fin]!=parsed[st2:fin2]:
   raise PatchError('Repair changed a tag outside the defective v5 overlay')
 return result,{'status':'static-pass','repair':'v5-undefined-Object-namespace',
                'mod_abc':details,'unrelated_swf_tags_preserved':True,
                'new_swf_sha256':sha256(result),'runtime_tested':False}



def upgrade_existing_opponent_view(swf:bytes,compression='keep'):
 """Replace only known v5/v6 injected overlay ABC and convert capture hook
 from raw PvpProfileStructure local1 to the existing converted UserProfile
 vector local2. Leave all game code, weapon modifications, login unchanged.
 """
 fws,signature=unpack_swf(swf); tags=list(swf_tag_records(fws))
 edits=[]; found_mod=0; changed_capture=0
 for kind,start,ds,end in tags:
  if kind!=82:continue
  prefix,raw=doabc_parts(bytes(fws[ds:end]));a=ABC(raw)
  if prefix.endswith(MOD_TAG_NAME):
   found_mod+=1
   if a.mname(a.instances[0]['name'])!=MOD_CLASS or len(a.methods)!=7:
    raise PatchError('Unknown installed opponent mod; refusing upgrade')
   # A v7 mod has 4 slots and references the battle BagCell renderer.
   if any(x=='getBackpackDataXY' for x in a.strings):
    raise PatchError('Opponent icon grid v7 already installed')
   fixed,_=build_mod_abc()
   edits.append((start,end,swf_tag(82,prefix+fixed)))
   continue
  mid=method_in_class(a,PVP_HOOK_CLASS,'updateProfiles',False)
  if mid is None:continue
  code=a.bodies[mid]['code']; idxclass=a.find_multiname('OpponentArsenal','wormixmod')
  idxcapture=a.find_multiname('capture','')
  if len(idxclass)!=1 or len(idxcapture)!=1:
   raise PatchError('Missing or ambiguous original opponent capture hook')
  pre=bytes([0x60])+vu(idxclass[0]);suffix=bytes([0x4f])+vu(idxcapture[0])+bytes([1,0x47])
  old=pre+b'\xd1'+suffix
  if not code.endswith(old):
   raise PatchError('Unexpected installed opponent capture hook; refusing upgrade')
  updated=code[:-len(old)]+pre+b'\xd2'+suffix
  assert len(updated)==len(code)
  raw2=bytearray(raw);body=a.bodies[mid]
  raw2[body['code_start']:body['code_start']+len(code)]=updated
  # Validating the one-byte hook edit and all unrelated methods.
  b=ABC(bytes(raw2))
  assert all(b.bodies[i]['code']==v['code'] for i,v in a.bodies.items() if i!=mid)
  edits.append((start,end,swf_tag(82,prefix+bytes(raw2))))
  changed_capture+=1
 if found_mod!=1 or changed_capture!=1:
  raise PatchError(f'Expected one installed v5/v6 overlay and one capture hook; found {found_mod}/{changed_capture}')
 for start,end,newtag in sorted(edits,reverse=True):fws[start:end]=newtag
 fws[4:8]=struct.pack('<I',len(fws))
 if compression=='keep':compression=signature.decode('ascii').lower()
 if compression=='cws':result=b'CWS'+fws[3:8]+zlib.compress(fws[8:],9)
 elif compression=='fws':result=bytes(fws)
 else:raise PatchError('Unsupported compression '+compression)
 old,_=unpack_swf(swf);now,_=unpack_swf(result)
 orig=list(swf_tag_records(old));final=list(swf_tag_records(now))
 assert len(orig)==len(final) and [k for k,*_ in orig]==[k for k,*_ in final]
 assert [bytes(old[s:e]) for k,s,ds,e in orig if k!=82]==[bytes(now[s:e]) for k,s,ds,e in final if k!=82]
 return result,{'status':'static-pass','upgrade':'v5/v6 to v7 native icon grid',
                'capture_uses_converted_user_profiles':True,'original_unrelated_tags_preserved':True,
                'new_swf_sha256':sha256(result),'runtime_tested':False}

def add_opponent_view(swf:bytes,compression='keep'):
 fws,format=unpack_swf(swf)
 if b'OpponentArsenalMod\x00' in fws:
  return upgrade_existing_opponent_view(swf,compression)
 original_tag_records=list(swf_tag_records(fws))
 extra_abc,modreport=build_mod_abc()
 replace=[];seen=[];insert_before=None
 for kind,start,ds,end in original_tag_records:
  if kind!=82:continue
  prefix,abc=doabc_parts(fws[ds:end])
  updated,details=original_abc_with_hooks(abc)
  if details:
   seen.append(details);replace.append((start,end,swf_tag(82,prefix+updated)))
   insert_before=start
 if len(seen)!=1:
  raise PatchError(f'Expected all 4 hook methods in exactly one DoABC tag; found {len(seen)}')
 for start,end,repl in sorted(replace,reverse=True):fws[start:end]=repl
 # The independent mod class is loaded before original DoABC references it.
 new_tags=list(swf_tag_records(fws))
 anchor=next(s for k,s,ds,e in new_tags if k==82)
 modtag=swf_tag(82,b'\x00\x00\x00\x00'+MOD_TAG_NAME+extra_abc)
 fws[anchor:anchor]=modtag
 fws[4:8]=struct.pack('<I',len(fws))
 if compression=='keep':compression=format.decode('ascii').lower()
 if compression=='cws':result=b'CWS'+fws[3:8]+zlib.compress(fws[8:],9)
 elif compression=='fws':result=bytes(fws)
 else:raise PatchError('Unsupported compression: '+compression)
 parsed,_=unpack_swf(result)
 out_tags=list(swf_tag_records(parsed))
 assert len(out_tags)==len(original_tag_records)+1
 modtags=[(s,ds,e) for k,s,ds,e in out_tags if k==82 and bytes(parsed[ds:e]).startswith(b'\x00\x00\x00\x00'+MOD_TAG_NAME)]
 assert len(modtags)==1
 m=ABC(doabc_parts(parsed[modtags[0][1]:modtags[0][2]])[1])
 assert m.mname(m.instances[0]['name'])==MOD_CLASS
 # Every non-ABC SWF tag is byte-identical after the insertion.
 old_other=[bytes(unpack_swf(swf)[0][s:e]) for k,s,ds,e in original_tag_records if k!=82]
 new_other=[bytes(parsed[s:e]) for k,s,ds,e in out_tags if k!=82]
 if old_other!=new_other:raise PatchError('A non-ABC SWF tag changed unexpectedly')
 return result,{'status':'static-pass','method_hooks':seen,'mod_abc':modreport,
                'new_swf_sha256':sha256(result),'unrelated_non_abc_tags_preserved':True,
                'user_interface':'Native Starling battle arsenal icon grid, read-only, O toggles; Q unchanged',
                'runtime_tested':False}



# -------- v8: stop cell renderers from disposing SHARED skin textures --------
# The original _-918.dispose() destroys class-static skin textures whenever any
# renderer is destroyed. That is harmless with a single arsenal but invalidates
# still-live textures when the Q and O arsenals coexist. V8 suppresses only
# those *shared* texture disposals, leaving all per-cell cleanup intact.
RENDERER_CLASS = 'ru.pragmatix.wormix.gui.renderers::_-918'


def _renderer_safe_dispose_abc(abc: bytes) -> tuple[bytes, dict | None]:
    a = ABC(abc)
    mid = method_in_class(a, RENDERER_CLASS, 'dispose', False)
    if mid is None:
        return abc, None
    body = a.bodies[mid]
    if body['exceptions']:
        raise PatchError('Cannot safely adjust renderer with dispose() exceptions')
    code = body['code']
    enabled = a.find_multiname('cellEnabledScale9Texture')
    disabled = a.find_multiname('cellDisabledScale9Texture')
    names_dispose = a.find_multiname('dispose', '')
    if len(enabled) != 1 or len(disabled) != 1 or not names_dispose:
        raise PatchError('Required original shared renderer textures not found uniquely')

    # Enforce the original disposal shape. The two blocks have an iffalse
    # skip, call Texture.dispose(), and assign the shared class static to null.
    # Build byte patterns from ABC multiname indices, never file offsets.
    matches = []
    for dispose_qname in names_dispose:
        def dispose_block(texture_mn: int) -> bytes:
            prop = vu(texture_mn)
            return (b'\x60' + prop + b'\x12\x0d\x00\x00' +
                    b'\x60' + prop + b'\x4f' + vu(dispose_qname) + b'\x00' +
                    b'\x5e' + prop + b'\x20\x61' + prop)
        old_block = dispose_block(enabled[0]) + dispose_block(disabled[0])
        suffix = b'\xd0\x4e' + vu(dispose_qname) + b'\x00\x47'
        if not code.endswith(suffix):
            continue
        target = len(code) - len(suffix)
        start = target - len(old_block)
        if start < 0:
            continue
        # If already patched, verify the v8 jump and exact padding.
        jump_delta = target - (start + 4)
        safe_block = b'\x10' + jump_delta.to_bytes(3, 'little', signed=True) + b'\x02' * (len(old_block) - 4)
        if code[start:target] == safe_block:
            return abc, {'method': mid, 'status': 'already-safe', 'shared_textures_protected': True}
        if code[start:target] == old_block:
            matches.append((start, target, safe_block, old_block))
    if len(matches) != 1:
        raise PatchError('Unknown/modified renderer texture disposal code; safe fix cannot be applied')
    start, target, safe_block, old_block = matches[0]
    # There must be no outside branch target inside the old disposal block.
    # Existing iffalse jumps inside the replaced region have no external source.
    # The branch from the previous per-instance cleanup lands on start.
    updated_code = code[:start] + safe_block + code[target:]
    assert len(updated_code) == len(code)
    raw = bytearray(abc)
    at = body['code_start']
    raw[at:at + len(code)] = updated_code
    parsed = ABC(bytes(raw))
    for m, details in a.bodies.items():
        if m != mid and parsed.bodies[m]['code'] != details['code']:
            raise PatchError(f'Unrelated renderer ABC method changed: {m}')
    assert parsed.instances == a.instances and parsed.classes == a.classes
    assert parsed.bodies[mid]['code'] == updated_code
    return bytes(raw), {
        'method': mid,
        'status': 'fixed',
        'skipped_disposal_of': ['cellEnabledScale9Texture', 'cellDisabledScale9Texture'],
        'old_block_length': len(old_block),
        'new_jump_offset': start,
        'new_jump_target': target,
        'unrelated_methods_preserved': True,
    }


def protect_shared_skin_textures(swf: bytes, compression: str = 'keep') -> tuple[bytes, dict]:
    fws, format_signature = unpack_swf(swf)
    input_tags = list(swf_tag_records(fws))
    patches = []
    reports = []
    for kind, start, data_start, end in input_tags:
        if kind != 82:
            continue
        prefix, abc = doabc_parts(bytes(fws[data_start:end]))
        new_abc, report = _renderer_safe_dispose_abc(abc)
        if report:
            reports.append(report)
            if new_abc != abc:
                patches.append((start, end, swf_tag(82, prefix + new_abc)))
    if len(reports) != 1:
        raise PatchError(f'Expected exactly one arsenal cell renderer; found {len(reports)}')
    for start, end, new in sorted(patches, reverse=True):
        fws[start:end] = new
    fws[4:8] = struct.pack('<I', len(fws))
    if compression == 'keep':
        compression = format_signature.decode('ascii').lower()
    if compression == 'cws':
        result = b'CWS' + fws[3:8] + zlib.compress(fws[8:], 9)
    elif compression == 'fws':
        result = bytes(fws)
    else:
        raise PatchError('Unsupported compression: ' + compression)
    # Verify every non-ABC tag remains byte-identical; ABC method equality
    # checks are above and the changed renderer body stays the same size.
    base, _ = unpack_swf(swf)
    final, _ = unpack_swf(result)
    final_tags = list(swf_tag_records(final))
    if len(final_tags) != len(input_tags):
        raise PatchError('Unexpected change in SWF tag count')
    for old_tag, new_tag in zip(input_tags, final_tags):
        k, st, ds, end = old_tag
        k2, st2, ds2, end2 = new_tag
        if k != k2 or (k != 82 and base[st:end] != final[st2:end2]):
            raise PatchError('Unexpected unrelated SWF tag modification')
    return result, {'status': 'static-pass', 'renderer': RENDERER_CLASS, 'details': reports[0],
                    'non_abc_tags_preserved': True, 'runtime_tested': False}


def _already_visual_overlay(swf: bytes) -> bool:
    fws, _ = unpack_swf(swf)
    found = []
    for kind, start, ds, end in swf_tag_records(fws):
        if kind != 82:
            continue
        prefix, raw = doabc_parts(bytes(fws[ds:end]))
        if prefix.endswith(MOD_TAG_NAME):
            a = ABC(raw)
            if len(a.instances) != 1 or a.mname(a.instances[0]['name']) != MOD_CLASS:
                raise PatchError('Unexpected overlay tag content')
            found.append('getBackpackDataXY' in a.strings)
    if len(found) > 1:
        raise PatchError('Multiple opponent arsenal overlays found')
    return found == [True]


def add_opponent_view_v8(swf: bytes, compression: str = 'keep') -> tuple[bytes, dict]:
    if _already_visual_overlay(swf):
        working = swf
        base_report = {'status': 'static-pass', 'upgrade': 'v7 to v8 (skin texture fix)'}
    else:
        # Build v7 hooks and original native icon grid for v4 or unrelated mods,
        # or upgrade recognized v5/v6 injected text overlays.
        working, base_report = add_opponent_view(swf, 'keep')
    result, skins_report = protect_shared_skin_textures(working, compression)
    report = dict(base_report)
    report['renderer_fix'] = skins_report
    report['version'] = 8
    report['new_swf_sha256'] = sha256(result)
    report['runtime_tested'] = False
    return result, report

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 p.add_argument('input_swf',type=Path)
 p.add_argument('output_swf',type=Path)
 p.add_argument('--login-bin',type=Path,help='Optional: first apply universal login and iOS WebSocket patch')
 p.add_argument('--compression',choices=['keep','cws','fws'],default='keep')
 p.add_argument('--report',type=Path)
 args=p.parse_args(argv)
 if args.input_swf.resolve()==args.output_swf.resolve():p.error('Input and output must differ')
 try:
  source=args.input_swf.read_bytes();loginreport=None
  if args.login_bin:
   source,loginreport=patch_swf(source,args.login_bin.read_bytes(),compression='keep')
  result,report=add_opponent_view_v8(source,args.compression)
  report['login_patch_applied']=bool(args.login_bin)
  if loginreport:report['login_patch_sha256']=loginreport['output_sha256']
  args.output_swf.parent.mkdir(parents=True,exist_ok=True)
  args.output_swf.write_bytes(result)
  if args.report:
   args.report.parent.mkdir(parents=True,exist_ok=True)
   args.report.write_text(json.dumps(report,indent=2)+'\n')
  print('STATIC PASS:',args.output_swf,'SHA256',sha256(result))
  print('V8: O toggles opponent icon grid; Q textures protected. AIR runtime testing still required.')
  return 0
 except (ValueError,AssertionError,IndexError,OSError,UnicodeError,EOFError) as e:
  print('ERROR:',e,file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
'''

# Verified first-stage fingerprints. No blind patching of unknown keyboard code.
_BASES = {
 'recovered-original': {
  'sha256':'01fd858d6157b7287809ab0bd2f1e09b38d199cb72e9a07384a9be3934d5c678',
  'method_count':48575,
  'control':{
   'moveLeft':'5c645ac456d60261f1974090cefc427851b19c25aa49b165efd402a73b65f95b',
   'moveRight':'71ff5b9b890bfe4696720cb1f3ceb9619a2464b4c37772b2944c41625bc0e142',
   'onFrame':'983394e37f9b41eb09e1166b23be89fc400e03304449af2940433aefe9d374b7',
   'keyDownHandler':'caac1d76453a82efb6f2adc3adfeb50583df9cd70d56fb538b0c3ccd217cefa4',
   'keyUpHandler':'58cb3039a5791d9b6017afc39e1be99fe6286e6e498a2782405f5f84e663fe65',
   'activate':'c1de99df3836bda8dd2111dacb01e8a45c3724c58a7337012efa4159ba8388ab',
   'deactivate':'5a2e800fe1c9f6cd22089f681e2efbb206d78c99a4d1a8fc46129a9cd052135f',
  },
 },
 'arena-guard-v3': {
  'sha256':'a67997789dcfbb915a290b1fdedebcee194a44ec9c102454bac517d852fdf5fb',
  'method_count':48631,
  'control':{
   'moveLeft':'f0c1dc7641f015b3ea09ef8a4921cefad75e2d35ec3c07b2c5767e422e7d3337',
   'moveRight':'0b19b1964717bff496c683b8c5e78e2824e20a1e9c712f4d60de2330a7dc2fdb',
   'onFrame':'f6c1d1d78b55858db618e133f76efb2b3a0d998b7f2c8775b3e20904bbb09aa1',
   'keyDownHandler':'25b476531b65b842447052a72fdba9fc944c63fffaf87c941157488be8679e39',
   'keyUpHandler':'dc6aac673943d590c2680f80692a3bbd42c54d8a24edd7fbff0b2b652e7f66cd',
   'activate':'68dff04023fdcf10011ddaa45b72ba9bbf8e3d946d1baaeabc53bcee8f8e7a39',
   'deactivate':'25e037b71f755424610f23fc1c60b0c8dfd0c665a19773c8ffa2ef7ba30ff214',
  },
 },
}

# These are the expected fingerprints from the ORIGINAL v5->v7->v8 engines.
_V5_BASE = {k:_BASES['arena-guard-v3']['control'][k] for k in ('moveLeft','moveRight','onFrame')}
_V7_EXPECTED = {
 'moveLeft':'f14e22e5a5793f939e91d9da9da851ae181063e48ec825fac93c6ae584ee15cf',
 'moveRight':'e639eb776dc50361e5f6a3c75fa1dfa7d40ba9c54e7df7f828b28d5794370e2c',
 'keyDownHandler':'25b476531b65b842447052a72fdba9fc944c63fffaf87c941157488be8679e39',
 'keyUpHandler':'dc6aac673943d590c2680f80692a3bbd42c54d8a24edd7fbff0b2b652e7f66cd',
 'activate':'68dff04023fdcf10011ddaa45b72ba9bbf8e3d946d1baaeabc53bcee8f8e7a39',
 'deactivate':'25e037b71f755424610f23fc1c60b0c8dfd0c665a19773c8ffa2ef7ba30ff214',
 'onFrame':'57446521aa5b8db42ff67d7b03ee364738d217e57bc4fbdd0353936c8f927dcd',
}
_V8_EXPECTED = {
 'moveLeft':'3db2652ff7a76cd1edb0c192df89a33dcbf09a027b4a173d3cd923bff123826e',
 'moveRight':'21e4c8e581e06299845be5311d4fea467cf22fddf2c904139aaa5732b1df7d1a',
 'keyDownHandler':'6905d8599e39a7cd7519e6f0e48dcabc474d706a3520b63b09523a93abd0d0f3',
 'keyUpHandler':'efc6f671d7be4cfe3d239dc9b621b0f00992ef3fd1cad5ac361aa26f2b7b0be6',
 'activate':'7f1464ce0477c6a42185f1eaca20b7831502e8193d30c6b997d01c431e799db3',
 'deactivate':'b2018b57a44d819337d77f04df48bc9befd2ca5da914d0e0dcbabcb904292634',
 'onFrame':'57446521aa5b8db42ff67d7b03ee364738d217e57bc4fbdd0353936c8f927dcd',
}
_GIRDER = ('ru.pragmatix.wormix.crosshair','DesktopGirderCrosshair')
_KB = ('ru.pragmatix.wormix.controls.system','KeyboardControlSystem')
_FRAME = ('ru.pragmatix.wormix.controls.sets','_-lb')

def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def _import_engine(source: str, name: str):
    mod = types.ModuleType(name)
    mod.__file__ = '<bundled:' + name + '>'
    exec(compile(source, mod.__file__, 'exec'), mod.__dict__)
    return mod

def _inspect(swf: bytes):
    # ABC parser is used read-only to identify the actual game methods.
    import zlib
    mod = _import_engine(_V5_SOURCE, 'girder_inspector')
    if swf[:3] not in (b'CWS', b'FWS'):
        raise ValueError('Expected a CWS or FWS SWF')
    raw = swf if swf[:3] == b'FWS' else b'FWS' + swf[3:8] + zlib.decompress(swf[8:])
    hits = [(a,b,c) for a,b,c,t in mod.tag_entries(raw) if t == 82]
    if len(hits) != 1:
        raise ValueError('Expected exactly one original game DoABC block (not an already O-patched SWF)')
    _,start,end = hits[0]
    tag = raw[start:end]
    prefix_end = tag.find(b'\x00',4)
    if prefix_end < 0:
        raise ValueError('Malformed DoABC header')
    abc = mod.ABC(tag[prefix_end+1:])
    def code(cls, method):
        return abc.body(cls,method)['code']
    hashes = {'moveLeft':_sha(code(_GIRDER,'moveLeft')),
              'moveRight':_sha(code(_GIRDER,'moveRight')),
              'onFrame':_sha(code(_FRAME,'onFrame')),
              'keyDownHandler':_sha(code(_KB,'keyDownHandler')),
              'keyUpHandler':_sha(code(_KB,'keyUpHandler')),
              'activate':_sha(code(_KB,'activate')),
              'deactivate':_sha(code(_KB,'deactivate'))}
    return len(abc.bodies), hashes

def _replace_fingerprints(source: str, expected: dict, observed: dict) -> str:
    # Only replace known literal fingerprints after prior verified stages.
    for name, original in expected.items():
        updated = observed[name]
        if original != updated:
            if source.count(original) != 1:
                raise ValueError('Bundled source fingerprint not unique for ' + name)
            source = source.replace(original,updated)
    return source

def _run_stage(engine_source: str, entrypoint: str, data: bytes, compatible=True) -> bytes:
    with tempfile.TemporaryDirectory(prefix='arena-all-') as td:
        tmp = Path(td)
        infile, outfile = tmp/'input.swf', tmp/'output.swf'
        infile.write_bytes(data)
        mod = _import_engine(engine_source,'arena_' + entrypoint)
        getattr(mod,entrypoint)(infile,outfile,compatible)
        return outfile.read_bytes()


# -------- Wardrobe preview / missing battle-scene event guards --------
# Wardrobe hints create temporary Units without an active battle scene. Their
# hat/weapon buff and artifact buff register scene listeners in onPlaced and
# remove them in onCleared, which otherwise reaches DispatcherEventPair._-X2
# with a null dispatcher (ActionScript TypeError #1009). Guard their tiny
# listener-only methods. The base buff _-O17 also installs an onNextTurn
# listener in place(), and removes it in clear(). Guard those two operations
# without skipping their superclass setup/cleanup, and preserve normal battle
# behavior whenever Singletons._-t.scene is available.
_WARDROBE_BUFFS = (
    ('ru.pragmatix.wormix.objects.buffs.weapons', '_-9G'),
    ('ru.pragmatix.wormix.objects.buffs.buff', '_-I1A'),
)

def patch_wardrobe_scene_guards(source: bytes, compression: str = 'keep'):
    """Guard the wardrobe hat and artifact buffs, preserving unrelated bytes.

    Works on original SWFs, existing launcher/control-patched SWFs, and SWFs
    carrying earlier hat and artifact fixes. Each guard is idempotent. Refuses
    unfamiliar methods rather than overwriting them.
    """
    import struct, zlib, hashlib
    engine = _import_engine(_V5_SOURCE, 'wardrobe_abc_engine')
    if len(source) < 12 or source[:3] not in (b'CWS', b'FWS'):
        raise ValueError('Wardrobe fix supports only CWS and FWS SWFs')
    raw = (source if source[:3] == b'FWS' else
           b'FWS' + source[3:8] + zlib.decompress(source[8:]))
    if len(raw) != struct.unpack_from('<I', raw, 4)[0]:
        raise ValueError('Malformed source SWF length')
    matches = [(a,b,c) for a,b,c,t in engine.tag_entries(raw) if t == 82]
    target = None
    for start,ds,end in matches:
        tag = raw[ds:end]
        # Avoid decoding supplementary, non-game DoABC modules.
        if b'DesktopGirderCrosshair' not in tag or b'DispatcherEventPair' not in tag:
            continue
        abc_start = tag.find(b'\x00', 4) + 1
        if abc_start < 5:
            raise ValueError('Malformed game DoABC name')
        abc = engine.ABC(tag[abc_start:])
        if any(cls in abc.instances for cls in _WARDROBE_BUFFS):
            if target is not None:
                raise ValueError('Multiple game DoABC blocks contain wardrobe buffs')
            target = (start,ds,end,tag,abc_start,abc)
    if target is None:
        raise ValueError('The expected wardrobe buff classes are absent')
    start,ds,end,tag,abc_start,abc = target
    missing = [cls for cls in _WARDROBE_BUFFS if cls not in abc.instances]
    if missing:
        raise ValueError('Missing required wardrobe buff classes: ' + repr(missing))
    pool = abc.pool
    q_singletons = pool.mnidx('ru.pragmatix.wormix.controller', 'Singletons')
    q_services = pool.mnidx('', '_-t')
    q_scene = pool.mnidx('', 'scene')
    # Byte-identical to the object supplied as the listener dispatcher in
    # the original onPlaced/onCleared handlers for BOTH buff classes.
    scene_access = (b'\x60' + engine.u30(q_singletons) +
                    b'\x66' + engine.u30(q_services) +
                    b'\x66' + engine.u30(q_scene))
    guards = engine.Asm()
    guards.op('getlex', q_singletons)
    guards.op('getproperty', q_services)
    guards.op('iffalse', 'skip_scene')
    guards.op('getlex', q_singletons)
    guards.op('getproperty', q_services)
    guards.op('getproperty', q_scene)
    guards.op('iftrue', 'run_original')
    guards.label('skip_scene')
    guards.op('returnvoid')
    guards.label('run_original')
    prefix = guards.bytes()
    changes = {}
    already = []
    for cls in _WARDROBE_BUFFS:
        for method,listener in (('onPlaced','addListener'),
                                ('onCleared','removeListener')):
            body = abc.body(cls, method)
            code = body['code']
            label = cls[1] + '.' + method
            # The original hat-only patch placed the same guard immediately
            # after getlocal0/pushscope. Recognize it before validating the
            # original scene-access count, so repeated application is safe.
            patched = code.startswith(b'\xd0\x30' + prefix)
            original = (code[:2] + code[2+len(prefix):]) if patched else code
            q_listener = pool.mnidx('', listener)
            call_tail = b'\x4f' + engine.u30(q_listener) + b'\x03\x47'
            if (not original.startswith(b'\xd0\x30') or
                    original.count(scene_access) != 1 or
                    not original.endswith(call_tail) or
                    len(original) != 41):
                raise ValueError('Unexpected {} bytecode; refusing unsafe wardrobe fix'.format(label))
            # Exception offsets would require separate relocation. Neither
            # original method uses an exception table.
            rd = engine.Reader(abc.r.b, body['start'])
            for _ in range(5): rd.u30()
            rd.sl(rd.u30())
            if rd.u30() != 0:
                raise ValueError('Unexpected AVM2 exception table in ' + label)
            if patched:
                already.append(label)
                continue
            revised = code[:2] + prefix + code[2:]
            abc.setbody(cls, method, revised, body['locals'], body['maxstack'])
            changes[body['method']] = (label, revised)
    # The common timed buff _-O17 registers its onNextTurn listener directly
    # in place(), after calling super.place(unit). Wardrobe preview objects do
    # not have a battle scene, so it throws in DispatcherEventPair._-X2().
    # clear() must likewise skip the scene listener removal, but MUST still
    # call super.clear(). We modify only those two entry/cleanup methods.
    common_buff = ('ru.pragmatix.wormix.objects.buffs', '_-O17')
    if common_buff not in abc.instances:
        raise ValueError('Missing timed buff class: '+repr(common_buff))
    # The original obfuscated methods, verified from the recovered mobile
    # build. Methods in other source builds must match before we touch them.
    known_base_codes = {
        'place': bytes.fromhex(
            'd0 30 d0 40 bf ba 02 29 10 06 00 00 b0 af b3 d1 '
            '57 d0 d1 4e ba 02 01 60 b1 01 60 0e 66 19 66 2a '
            '60 32 66 9f 07 d0 66 ff 37 4f 96 02 03 47'),
        'clear': bytes.fromhex(
            'd0 30 60 81 14 40 c0 ba 02 29 10 06 00 00 1c ab '
            '07 d7 a1 87 11 1b 00 00 60 b1 01 60 0e 66 19 66 '
            '2a 60 32 66 9f 07 d0 66 ff 37 4f 98 02 03 d0 4e '
            '97 01 00 47'),
    }
    q_add = pool.mnidx('', 'addListener')
    q_remove = pool.mnidx('', 'removeListener')
    # Ensure the listener calls are exactly where expected, and no exception
    # table/branch boundary gets silently displaced by the new bytecode.
    place_original = known_base_codes['place']
    clear_original = known_base_codes['clear']
    if (place_original[26:32] != scene_access or
            clear_original[27:33] != scene_access or
            place_original[-5:] != b'\x4f'+engine.u30(q_add)+b'\x03\x47' or
            clear_original[42:46] != b'\x4f'+engine.u30(q_remove)+b'\x03' or
            clear_original[46:] != b'\xd0\x4e\x97\x01\x00\x47'):
        raise ValueError('Timed buff AVM2 method layout does not match known build')

    scene_check = engine.Asm()
    scene_check.op('getlex', q_singletons)
    scene_check.op('getproperty', q_services)
    scene_check.op('iffalse', 'no_scene')
    scene_check.op('getlex', q_singletons)
    scene_check.op('getproperty', q_services)
    scene_check.op('getproperty', q_scene)
    scene_check.op('iftrue', 'run_listener')
    scene_check.label('no_scene')
    scene_check.op('returnvoid')
    scene_check.label('run_listener')
    place_guard = scene_check.bytes()
    updated_place = place_original[:23] + place_guard + place_original[23:]

    clear_guard = engine.Asm()
    clear_guard.op('getlex', q_singletons)
    clear_guard.op('getproperty', q_services)
    clear_guard.op('iffalse', 'skip_listener')
    clear_guard.op('getlex', q_singletons)
    clear_guard.op('getproperty', q_services)
    clear_guard.op('getproperty', q_scene)
    clear_guard.op('iftrue', 'run_listener')
    clear_guard.label('skip_listener')
    clear_guard.op('jump', 'super_cleanup')
    clear_guard.label('run_listener')
    clear_guard.b.extend(clear_original[24:46])
    clear_guard.label('super_cleanup')
    clear_guard.b.extend(clear_original[46:])
    clear_section = clear_guard.bytes()
    updated_clear = bytearray(clear_original[:24] + clear_section)
    # clear() has an existing obfuscator branch at offset 20, targeting its
    # original returnvoid at offset 51. Relocate exactly that one branch over
    # the inserted scene guard. Its earlier jump at 10 ends before insertion.
    if clear_original[20] != 0x11 or clear_original[10:14] != b'\x10\x06\x00\x00':
        raise ValueError('Unexpected timed buff clear() branch layout')
    old_jump = int.from_bytes(clear_original[21:24], 'little', signed=True)
    increase = len(updated_clear) - len(clear_original)
    new_jump = old_jump + increase
    if not -(1<<23) <= new_jump < (1<<23):
        raise ValueError('AVM2 branch displacement out of range')
    updated_clear[21:24] = (new_jump & 0xffffff).to_bytes(3,'little')
    updated_clear = bytes(updated_clear)

    for method,expected_new in (('place',updated_place),('clear',updated_clear)):
        body = abc.body(common_buff, method)
        label = common_buff[1]+'.'+method
        if body['code'] == expected_new:
            already.append(label)
            continue
        if body['code'] != known_base_codes[method]:
            raise ValueError('Unexpected '+label+' bytecode; refusing unsafe wardrobe fix')
        rd=engine.Reader(abc.r.b,body['start'])
        for _ in range(5):rd.u30()
        rd.sl(rd.u30())
        if rd.u30()!=0:
            raise ValueError('Unexpected AVM2 exception table in '+label)
        abc.setbody(common_buff,method,expected_new,body['locals'],body['maxstack'])
        changes[body['method']] = (label,expected_new)
    if changes:
        tag2 = tag[:abc_start] + abc.output()
        hdr = struct.pack('<HI', (82 << 6) | 63, len(tag2))
        updated = raw[:start] + hdr + tag2 + raw[end:]
        updated = updated[:4] + struct.pack('<I',len(updated)) + updated[8:]
        # Validate all method bodies after writing the modified DoABC.
        verified = engine.ABC(tag2[abc_start:])
        if len(verified.bodies) != len(abc.bodies):
            raise AssertionError('AVM2 method count changed')
        for mid,orig in abc.bodies.items():
            after = verified.bodies[mid]['code']
            if mid in changes:
                if after != changes[mid][1]:
                    raise AssertionError('Wardrobe method serialization mismatch: '+changes[mid][0])
            elif after != orig['code']:
                raise AssertionError('Unrelated method body changed: {}'.format(mid))
        if (raw[:4] != updated[:4] or raw[8:start] != updated[8:start] or
                raw[end:] != updated[start+len(hdr)+len(tag2):]):
            raise AssertionError('Unrelated SWF tags changed')
    else:
        updated = raw
    original_sig = source[:3].decode('ascii').lower()
    chosen = original_sig if compression == 'keep' else compression
    if chosen == 'cws':
        result = b'CWS' + updated[3:8] + zlib.compress(updated[8:],9)
    elif chosen == 'fws':
        result = bytes(updated)
    else:
        raise ValueError('Unknown SWF compression: ' + str(chosen))
    decoded = (result if result[:3] == b'FWS' else
               b'FWS'+result[3:8]+zlib.decompress(result[8:]))
    if decoded != updated:
        raise AssertionError('Wardrobe patch SWF recompression failed')
    return result, {'status':'static-pass',
                    'changed_methods': sorted(v[0] for v in changes.values()),
                    'already_guarded_methods': sorted(already),
                    'buff_classes': ['::'.join(cls) for cls in _WARDROBE_BUFFS + (('ru.pragmatix.wormix.objects.buffs','_-O17'),)],
                    'reason':'wardrobe hat, artifact, and timed buff previews have no active battle scene',
                    'battle_listeners_untouched_when_scene_present': True,
                    'unrelated_methods_preserved': True,
                    'non_abc_tags_preserved': True,
                    'source_sha256': hashlib.sha256(source).hexdigest(),
                    'output_sha256': hashlib.sha256(result).hexdigest(),
                    'output_bytes': len(result),
                    'runtime_tested': False}

# --- Self-arsenal Q overlay: shared native icon grid; native Q on own turn ---
# Invoked after the existing v8 opponent overlay is installed.
def _build_dual_arsenal_abc(e, *, legacy_local_profile=False, use_captured_local=True):
    """Read-only O/Q overlay; legacy parameters reproduce v9/v10 exactly.

    Use the PvP controller's captured UserProfile vector for BOTH the local
    and opponent inventories. The active game master's local team pointer
    can be missing while ownership is handed to the other player. Returning
    early in that case made the Q key appear completely unresponsive.
    """
    b=e.Builder(); q=b.q
    Q={
      'Object':q('','Object'), 'Void':q('','void'), 'Boolean':q('','Boolean'), 'int':q('','int'),
      'mod':q('wormixmod','OpponentArsenal'),
      'capture':q('','capture'), 'onKeyDown':q('','onKeyDown'), 'onKeyUp':q('','onKeyUp'), 'hide':q('','hide'),
      'profiles':q('','profiles'), 'overlay':q('','overlay'), 'shade':q('','shade'),
      'pressed':q('','pressed'), 'qHeld':q('','qHeld'), 'viewKey':q('','viewKey'),
      'keyCode':q('','keyCode'), 'userProfile':q('','userProfile'),
      'getId':q('','getId'),'Application':q('','Application'),
      'length':q('','length'), 'getBattleBackpack':q('','getBattleBackpack'),
      'BackpackHelper':q('ru.pragmatix.wormix.model.user','_-H1i'),
      'getBackpackDataXY':q('','getBackpackDataXY'),
      'BagBase':q('ru.pragmatix.wormix.gui.battle.bag','_-JH'),
      'rows':q('','_-9q'), 'cols':q('','_-bw'), 'factory':q('','_-212'),
      'ListCollection':q('feathers.data','ListCollection'),
      'BagCell':q('ru.pragmatix.wormix.model.battle','BagMenuCellInfo'),
      'fillCell':q('','_-HR'), 'addItem':q('','addItem'),
      'screenNavigator':q('','screenNavigator'), 'activeScreenID':q('','activeScreenID'),
      'activeScreen':q('','activeScreen'),
      'screenConst':q('ru.pragmatix.wormix.gui.screen','_-FR'),
      'BATTLE_SCENE':q('','BATTLE_SCENE'),
      'addChild':q('','addChild'), 'removeFromParent':q('','removeFromParent'),
      'touchable':q('','touchable'),
      'Quad':q('starling.display','Quad'), 'stageWidth':q('','stageWidth'),
      'stageHeight':q('','stageHeight'), 'INSTANCE':q('','INSTANCE'),
      'alpha':q('','alpha'),
      'Singletons':q('ru.pragmatix.wormix.controller','Singletons'),
      'services':q('','_-t'), 'gameMaster':q('','gameMaster'),
      'localTurn':q('ru.pragmatix.wormix.game:IGameMaster','localTurn'),
    }
    if not legacy_local_profile and not use_captured_local:
        Q['getPlayerTeam']=q('ru.pragmatix.wormix.game:IGameMaster','getPlayerTeam')
        Q['getOwnerProfile']=q('','getOwnerProfile')
    arridx=b.runtime();dim=b.uint(0x0b1020);opacity=b.dbl(0.70)
    def gl(a,n): e.get(a,n)
    def sl(a,n): e.put(a,n)
    def propmod(a,name):a.op(0x60,Q['mod']);a.op(0x66,Q[name])
    def setmod(a,name):a.op(0x60,Q['mod'])
    # capture(Vector.<UserProfile>) discards outdated overlay on profile changes.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
    a.op(0x60,Q['mod']);gl(a,1);a.op(0x61,Q['profiles']);a.op(0x47)
    capture=a.out()
    # hide(), clears both overlay and backing shade; never disposes shared textures.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    setmod(a,'pressed');a.op(0x27);a.op(0x61,Q['pressed'])
    setmod(a,'viewKey');a.op(0x24,0);a.op(0x61,Q['viewKey'])
    propmod(a,'overlay');a.br(0x12,'no_view')
    propmod(a,'overlay');a.op(0x26);a.op(0x4f,Q['removeFromParent'],1)
    setmod(a,'overlay');a.op(0x20);a.op(0x61,Q['overlay'])
    a.mark('no_view')
    propmod(a,'shade');a.br(0x12,'no_shade')
    propmod(a,'shade');a.op(0x26);a.op(0x4f,Q['removeFromParent'],1)
    setmod(a,'shade');a.op(0x20);a.op(0x61,Q['shade'])
    a.mark('no_shade');a.op(0x47)
    hide=a.out()
    # onKeyUp: Boolean; true means swallow native Q key-up after a read-only Q press.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    gl(a,1);a.op(0x66,Q['keyCode']);a.op(0x24,79);a.br(0x14,'check_q')
    setmod(a,'pressed');a.op(0x27);a.op(0x61,Q['pressed'])
    a.br(0x10,'false')
    a.mark('check_q')
    gl(a,1);a.op(0x66,Q['keyCode']);a.op(0x24,81);a.br(0x14,'false')
    propmod(a,'qHeld');sl(a,2)
    setmod(a,'qHeld');a.op(0x27);a.op(0x61,Q['qHeld'])
    setmod(a,'pressed');a.op(0x27);a.op(0x61,Q['pressed'])
    gl(a,2);a.op(0x48)
    a.mark('false');a.op(0x27);a.op(0x48)
    onup=a.out()
    # onKeyDown: Boolean. O is always a visual-only opponent toggle (false),
    # Q during opponent turn opens a visual-only LOCAL backpack (true = consumed).
    # Q on own turn falls through to the ORIGINAL keyboard code (false), keeping
    # the game's standard selectable weapon menu and authoritative selection.
    # Locals 2=profiles,3=profileIndex,4=targetProfile,5=weaponCells,
    # 6=ListCollection,7=BagMenuCellInfo,8=weaponIndex,9=BagMenuView,
    # 10=localUserId,11=activeGameScreen,12=Quad,13=keyCode,
    # 14=swallowNativeEvent,15=gameService.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    a.op(0x27);sl(a,14)
    gl(a,1);a.op(0x66,Q['keyCode']);sl(a,13)
    gl(a,13);a.op(0x24,79);a.br(0x13,'valid_key') # ifeq O
    gl(a,13);a.op(0x24,81);a.br(0x14,'false') # ifne Q
    a.mark('valid_key')
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.br(0x12,'false')
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.op(0x66,Q['activeScreenID'])
    a.op(0x60,Q['screenConst']);a.op(0x66,Q['BATTLE_SCENE']);a.br(0x14,'false')
    gl(a,13);a.op(0x24,81);a.br(0x14,'handle')
    # Validate game master; if missing do not interfere with native controls.
    a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);sl(a,15)
    gl(a,15);a.br(0x12,'false')
    gl(a,15);a.op(0x66,Q['gameMaster']);sl(a,15)
    gl(a,15);a.br(0x12,'false')
    gl(a,15);a.op(0x46,Q['localTurn'],0);a.br(0x11,'own_turn')
    # Opponent's move: mark Q consumed, including OS key auto-repeat.
    a.op(0x26);sl(a,14)
    setmod(a,'qHeld');a.op(0x26);a.op(0x61,Q['qHeld'])
    a.br(0x10,'handle')
    a.mark('own_turn')
    propmod(a,'overlay');a.br(0x12,'false')
    a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
    a.br(0x10,'false')
    a.mark('handle')
    propmod(a,'pressed');a.br(0x11,'result')
    setmod(a,'pressed');a.op(0x26);a.op(0x61,Q['pressed'])
    propmod(a,'overlay');a.br(0x12,'open')
    # Same key toggles off; other key switches which arsenal is shown.
    propmod(a,'viewKey');gl(a,13);a.br(0x14,'switch_view')
    a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
    setmod(a,'pressed');a.op(0x26);a.op(0x61,Q['pressed'])
    a.br(0x10,'result')
    a.mark('switch_view')
    a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
    setmod(a,'pressed');a.op(0x26);a.op(0x61,Q['pressed'])
    a.mark('open')
    a.op(0x60,Q['Application']);a.op(0x66,Q['userProfile']);a.br(0x12,'result')
    a.op(0x60,Q['Application']);a.op(0x66,Q['userProfile']);a.op(0x46,Q['getId'],0);sl(a,10)
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.op(0x66,Q['activeScreen']);sl(a,11)
    gl(a,11);a.br(0x12,'result')
    if legacy_local_profile or not use_captured_local:
        # Recreate v9/v10 exactly for binary fingerprinted upgrades.
        gl(a,13);a.op(0x24,81);a.br(0x14,'opponent')
        if legacy_local_profile:
            a.op(0x60,Q['Application']);a.op(0x66,Q['userProfile']);sl(a,4)
        else:
            a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);sl(a,15)
            gl(a,15);a.br(0x12,'result')
            gl(a,15);a.op(0x66,Q['gameMaster']);sl(a,15)
            gl(a,15);a.br(0x12,'result')
            gl(a,15);a.op(0x46,Q['getPlayerTeam'],0);sl(a,15)
            gl(a,15);a.br(0x12,'result')
            gl(a,15);a.op(0x46,Q['getOwnerProfile'],0);sl(a,4)
            gl(a,4);a.br(0x12,'result')
        a.br(0x10,'build_grid')
    a.mark('opponent')
    propmod(a,'profiles');a.br(0x12,'result')
    propmod(a,'profiles');sl(a,2)
    a.op(0x24,0);sl(a,3)
    a.br(0x10,'pguard')
    a.mark('ploop',back=True)
    gl(a,2);gl(a,3);a.op(0x66,arridx);sl(a,4)
    gl(a,4);a.br(0x12,'pnext')
    if use_captured_local and not legacy_local_profile:
        # Q: same local ID; O: different ID. Both are already populated PvP
        # profiles captured from the existing updateProfiles handler.
        gl(a,13);a.op(0x24,81);a.br(0x13,'check_local')
        gl(a,4);a.op(0x46,Q['getId'],0);gl(a,10);a.br(0x13,'pnext')
        a.br(0x10,'build_grid')
        a.mark('check_local')
        gl(a,4);a.op(0x46,Q['getId'],0);gl(a,10);a.br(0x14,'pnext')
    else:
        gl(a,4);a.op(0x46,Q['getId'],0);gl(a,10);a.br(0x13,'pnext')
    # Found the selected profile; never change or transmit its weapon data.
    a.br(0x10,'build_grid')
    a.mark('pnext');a.op(0xc2,3)
    a.mark('pguard');gl(a,3);gl(a,2);a.op(0x66,Q['length']);a.br(0x15,'ploop')
    a.br(0x10,'result')
    a.mark('build_grid')
    a.op(0x60,Q['BackpackHelper'])
    gl(a,4);a.op(0x46,Q['getBattleBackpack'],0)
    a.op(0x60,Q['BagBase']);a.op(0x66,Q['rows'])
    a.op(0x60,Q['BagBase']);a.op(0x66,Q['cols'])
    a.op(0x46,Q['getBackpackDataXY'],3);sl(a,5)
    gl(a,5);a.br(0x12,'result')
    a.op(0x5d,Q['ListCollection']);a.op(0x4a,Q['ListCollection'],0);sl(a,6)
    a.op(0x24,0);sl(a,8)
    a.br(0x10,'wguard')
    a.mark('wloop',back=True)
    a.op(0x5d,Q['BagCell']);a.op(0x4a,Q['BagCell'],0);sl(a,7)
    gl(a,7);gl(a,5);gl(a,8);a.op(0x66,arridx);a.op(0x4f,Q['fillCell'],1)
    gl(a,6);gl(a,7);a.op(0x4f,Q['addItem'],1)
    a.op(0xc2,8)
    a.mark('wguard');gl(a,8);gl(a,5);a.op(0x66,Q['length']);a.br(0x15,'wloop')
    a.op(0x60,Q['BagBase']);gl(a,6);a.op(0x46,Q['factory'],1);sl(a,9)
    gl(a,9);a.op(0x27);a.op(0x61,Q['touchable'])
    a.op(0x5d,Q['Quad'])
    a.op(0x60,Q['Application']);a.op(0x66,Q['INSTANCE']);a.op(0x66,Q['stageWidth'])
    a.op(0x60,Q['Application']);a.op(0x66,Q['INSTANCE']);a.op(0x66,Q['stageHeight'])
    a.op(0x2e,dim);a.op(0x4a,Q['Quad'],3);sl(a,12)
    gl(a,12);a.op(0x2f,opacity);a.op(0x61,Q['alpha'])
    gl(a,12);a.op(0x27);a.op(0x61,Q['touchable'])
    gl(a,11);gl(a,12);a.op(0x4f,Q['addChild'],1)
    gl(a,11);gl(a,9);a.op(0x4f,Q['addChild'],1)
    setmod(a,'shade');gl(a,12);a.op(0x61,Q['shade'])
    setmod(a,'overlay');gl(a,9);a.op(0x61,Q['overlay'])
    setmod(a,'viewKey');gl(a,13);a.op(0x61,Q['viewKey'])
    a.mark('result');gl(a,14);a.op(0x48)
    a.mark('false');a.op(0x27);a.op(0x48)
    ondown=a.out()
    # Existing names and method IDs remain stable so existing game DoABC hooks
    # need only change callpropvoid -> callproperty/iffalse/returnvoid.
    methods=[(0,Q['Void'],[]),(0,Q['Void'],[]),(0,Q['Void'],[]),
             (1,Q['Void'],[Q['Object']]),(1,Q['Boolean'],[Q['Object']]),
             (1,Q['Boolean'],[Q['Object']]),(0,Q['Void'],[])]
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0xd0);a.op(0x49,0);a.op(0x47);iinit=a.out()
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0x47);cinit=a.out()
    a=e.ASM();a.op(0xd0);a.op(0x30)
    a.op(0x5d,Q['mod']);a.op(0x60,Q['Object']);a.op(0x30)
    a.op(0x60,Q['Object']);a.op(0x58,0);a.op(0x1d);a.op(0x68,Q['mod']);a.op(0x47)
    scriptinit=a.out()
    codes=[(iinit,2,1,4,5),(cinit,1,1,3,4),(scriptinit,3,1,1,3),
           (capture,3,2,3,4),(ondown,9,16,3,4),(onup,3,3,3,4),(hide,3,1,3,4)]
    output=bytearray(b.constants())
    output.extend(e.vu(len(methods)))
    for argc,ret,args in methods:
        output.extend(e.vu(argc)+e.vu(ret))
        for arg in args:output.extend(e.vu(arg))
        output.extend(e.vu(0));output.append(0)
    output.extend(e.vu(0))
    output.extend(e.vu(1));output.extend(e.vu(Q['mod'])+e.vu(Q['Object']))
    output.append(0);output.extend(e.vu(0));output.extend(e.vu(0));output.extend(e.vu(0))
    output.extend(e.vu(1))
    output.extend(e.vu(10)) # six static slots and four methods
    for name,typeq in [('profiles',Q['Object']),('overlay',Q['Object']),('shade',Q['Object']),
                       ('pressed',Q['Boolean']),('qHeld',Q['Boolean']),('viewKey',Q['int'])]:
        output.extend(e.vu(Q[name]));output.append(0)
        output.extend(e.vu(0)+e.vu(typeq)+e.vu(0))
    for i,name in enumerate(('capture','onKeyDown','onKeyUp','hide'),3):
        output.extend(e.vu(Q[name]));output.append(1);output.extend(e.vu(0)+e.vu(i))
    output.extend(e.vu(1));output.extend(e.vu(2));output.extend(e.vu(1))
    output.extend(e.vu(Q['mod']));output.append(4);output.extend(e.vu(1)+e.vu(0))
    output.extend(e.vu(len(codes)))
    for i,(code,maxstack,localcount,idepth,mdepth) in enumerate(codes):
        output.extend(e.vu(i)+e.vu(maxstack)+e.vu(localcount)+e.vu(idepth)+e.vu(mdepth)+e.vu(len(code))+code)
        output.extend(e.vu(0)+e.vu(0))
    out=bytes(output);parsed=e.ABC(out)
    assert len(parsed.methods)==7 and len(parsed.instances)==1 and len(parsed.bodies)==7
    assert parsed.mname(parsed.instances[0]['name'])==e.MOD_CLASS
    assert parsed.methods[4]['return_type']==Q['Boolean'] and parsed.methods[5]['return_type']==Q['Boolean']
    assert all(parsed.bodies[m]['code']==codes[m][0] for m in range(7))
    return out,{'class':e.MOD_CLASS,'version':(9 if legacy_local_profile else 12 if use_captured_local else 10),'keys':{'O':'read-only opponent','Q_opponent_turn':'read-only captured local PvP profile','Q_own_turn':'native selectable'},'mod_methods':7}



# --- O/Q read-only bag lifecycle safety during PvP turn transitions ---
# The native _-JH bag view is also used by read-only O/Q overlays.  Making the
# view "touchable=false" stops weapon selection by mouse, but *not* the native
# screen_addedToStageHandler, which calls selectLastWeapon() through
# Singletons._-t.gameMaster.activeUnit.  During a turn switch activeUnit may be
# null, and additionally that native handler pauses the battle timer, alters
# the game interface, and attaches live battle listeners.  Read-only previews
# should execute Feathers' base stage lifecycle, not these game mutations.
#
# On ordinary selectable bags (touchable=true) the entire original method is
# preserved unchanged and is reached on exactly the same instruction path.
_BAG_LIFECYCLE_CLASS = 'ru.pragmatix.wormix.gui.battle.bag::_-JH'
_BAG_LIFECYCLE_FINGERPRINTS = {
    'screen_addedToStageHandler': '5ef9f90b42e134387b5b9f2d4d61cd1e10605242350c79e4d51fafb02434e72b',
    'screen_removedFromStageHandler': '6dc3a95c4df08f172eeee8f7154c2fb2858de1e714154cef8c1bdeabe36990a7',
}

def _guard_bag_lifecycle(e, a, method_name, orig):
    if not orig.startswith(b'\xd0\x30'):
        raise ValueError('Unexpected native bag lifecycle prologue in '+method_name)
    touchable = a.find_multiname('touchable','')
    super_handler = a.find_multiname(method_name,'feathers.controls:Screen')
    if len(touchable) != 1 or len(super_handler) != 1:
        raise ValueError('Cannot uniquely identify native Feathers stage lifecycle method')
    # Callsuper must be in the original routine to ensure this is the expected
    # inheritance chain. No generic try/catch, no global error swallowing.
    known_super = b'\x4e'+e.vu(super_handler[0])+b'\x01'
    if orig.count(known_super) != 1:
        raise ValueError('Unexpected Feathers base lifecycle call in '+method_name)
    x=e.ASM()
    x.op(0xd0)                       # this
    x.op(0x66,touchable[0])         # this.touchable
    x.br(0x11,'normal')            # true => exact original body
    x.op(0xd0)                       # this
    x.op(0xd1)                       # stage event
    x.op(0x4e,super_handler[0],1)  # call Feathers Screen handler only
    x.op(0x47)                       # returnvoid
    x.mark('normal')
    return orig[:2]+x.out()+orig[2:]


def patch_readonly_bag_lifecycle(swf:bytes,compression='keep',engine=None):
    """Avoid native bag selection/timer side effects in read-only O/Q overlays.

    Supports SWFs patched by the existing Mac launcher with O/Q/P already
    installed; modifies exactly two method bodies and no arsenal overlay ABC.
    Idempotent. Unknown/native-customized handler bytecode is rejected.
    """
    if engine is None:
        engine=_import_engine(_OPPONENT_SOURCE,'arena_bag_lifecycle_guard')
    raw,signature=engine.unpack_swf(swf)
    tags=list(engine.swf_tag_records(raw))
    game=[]
    overlay_count=0
    for kind,start,ds,end in tags:
        if kind!=82:continue
        prefix,abc_bytes=engine.doabc_parts(bytes(raw[ds:end]))
        if prefix.endswith(engine.MOD_TAG_NAME):
            overlay_count+=1
            continue
        a=engine.ABC(abc_bytes)
        mid=engine.method_in_class(a,_BAG_LIFECYCLE_CLASS,
                                    'screen_addedToStageHandler',False)
        if mid is not None:
            game.append((start,end,prefix,a))
    if len(game)!=1 or overlay_count!=1:
        raise ValueError('Expected a game bag class and one read-only O/Q arsenal overlay')
    start,end,prefix,a=game[0]
    replacements={};already=[]
    for method,digest in _BAG_LIFECYCLE_FINGERPRINTS.items():
        mid=engine.method_in_class(a,_BAG_LIFECYCLE_CLASS,method,False)
        body=a.bodies[mid]
        if body['exceptions'] or a.b[body['end']-2:body['end']]!=b'\x00\x00':
            raise ValueError('Unexpected exceptions/body traits in native bag '+method)
        # Use the original fingerprint for non-patched bodies; reconstruct the
        # expected wrapper independently for already-patched ones.
        actual=body['code']
        # Existing patched form has the same original after the guard. Decode
        # its exact fixed prefix using the known initial prologue and offsets.
        if actual.startswith(b'\xd0\x30\xd0\x66'):
            p=engine.R(actual,4);p.u30()
            if p.b1()!=0x11:
                raise ValueError('Unknown previously modified bag '+method)
            jump=p.s24()
            if p.x(2)!=b'\xd0\xd1' or p.b1()!=0x4e:
                raise ValueError('Unknown previously modified bag '+method)
            p.u30();p.u30()
            if p.x(1)!=b'\x47':
                raise ValueError('Unknown previously modified bag '+method)
            orig=actual[:2]+actual[p.p:]
            if __import__('hashlib').sha256(orig).hexdigest()!=digest:
                raise ValueError('Noncanonical existing bag lifecycle patch: '+method)
            expected=_guard_bag_lifecycle(engine,a,method,orig)
            if actual!=expected:
                raise ValueError('Previously patched bag handler differs from expected guard')
            already.append(method)
            continue
        if __import__('hashlib').sha256(actual).hexdigest()!=digest:
            raise ValueError('Unknown native bag lifecycle bytecode: '+method)
        expected=_guard_bag_lifecycle(engine,a,method,actual)
        replacements[mid]=engine.encode_body(a,mid,expected)
    changes=[]
    if replacements:
        updated=bytearray(a.b)
        for mid in sorted(replacements,key=lambda m:a.bodies[m]['start'],reverse=True):
            b=a.bodies[mid];updated[b['start']:b['end']]=replacements[mid]
        parsed=engine.ABC(bytes(updated))
        if len(parsed.bodies)!=len(a.bodies):
            raise AssertionError('AVM2 method count changed')
        for mid,orig in a.bodies.items():
            wanted=(engine.replacement_code_from_body(replacements[mid])
                    if mid in replacements else orig['code'])
            if parsed.bodies[mid]['code']!=wanted:
                raise AssertionError('Unexpected method changed: '+str(mid))
        if parsed.instances!=a.instances or parsed.classes!=a.classes or parsed.scripts!=a.scripts:
            raise AssertionError('Native game trait metadata changed')
        updated_tag=engine.swf_tag(82,prefix+bytes(updated))
        raw[start:end]=updated_tag
        raw[4:8]=__import__('struct').pack('<I',len(raw))
        changes=list(_BAG_LIFECYCLE_FINGERPRINTS)
    fmt=signature.decode('ascii').lower() if compression=='keep' else compression
    if fmt=='cws':result=b'CWS'+raw[3:8]+__import__('zlib').compress(raw[8:],9)
    elif fmt=='fws':result=bytes(raw)
    else:raise ValueError('Unsupported SWF compression')
    verify,_=engine.unpack_swf(result)
    newtags=list(engine.swf_tag_records(verify))
    if len(tags)!=len(newtags):raise AssertionError('SWF tag count changed')
    for (k,s,ds,ee),(k2,s2,ds2,ee2) in zip(tags,newtags):
        if k!=k2 or (k!=82 and bytes(engine.unpack_swf(swf)[0][s:ee])!=bytes(verify[s2:ee2])):
            raise AssertionError('Unrelated SWF tag changed')
    return result,{
        'status':'static-pass','fix':'read-only bag stage lifecycle safety',
        'changed_methods':changes,'already_patched':already,
        'bag_selectable_on_own_turn_unchanged':True,
        'read_only_skips_selectLastWeapon_and_timer_mutations':True,
        'original_method_bodies_preserved_except_targeted_two':True,
        'other_swf_tags_preserved':True,
        'source_sha256':_sha(swf),'output_sha256':_sha(result),
        'output_bytes':len(result),'runtime_tested':False,
    }



def patch_self_arsenal_q(swf:bytes,compression='keep',engine=None):
    """Install/upgrade O/Q overlay, retaining launcher and P hooks.

    Accept verified v8/v9/v10/v12 overlays. v10-to-v12 changes only the
    dedicated overlay DoABC and preserves keyboard, native bag, and other code.
    """
    if engine is None:
        engine=_import_engine(_OPPONENT_SOURCE,'arena_opponent_arsenal_q')
    raw,signature=engine.unpack_swf(swf)
    tags=list(engine.swf_tag_records(raw))
    old_overlay,_=engine.build_mod_abc()
    new_overlay,new_details=_build_dual_arsenal_abc(engine)
    previous_overlay_v10,_=_build_dual_arsenal_abc(engine,use_captured_local=False)
    previous_overlay_v9,_=_build_dual_arsenal_abc(engine,legacy_local_profile=True)
    game=[];overlays=[]
    for kind,start,ds,end in tags:
        if kind!=82:continue
        prefix,abc=engine.doabc_parts(bytes(raw[ds:end]))
        if prefix.endswith(engine.MOD_TAG_NAME):
            overlays.append((start,end,prefix,abc))
        elif engine.method_in_class(engine.ABC(abc),engine.KEY_CLASS,'keyDownHandler',False) is not None:
            game.append((start,end,prefix,abc))
    if len(game)!=1 or len(overlays)!=1:
        raise ValueError('Expected one existing O arsenal overlay and one game keyboard ABC')
    os,oe,oprefix,oldabc=overlays[0]
    if oldabc == new_overlay:
        version='already-v12'
    elif oldabc == previous_overlay_v10:
        version='v10-to-v12'
    elif oldabc == previous_overlay_v9:
        version='v9-to-v12'
    elif oldabc == old_overlay:
        version='v8-to-v12'
    else:
        raise ValueError('Unexpected installed O/Q overlay variant; refusing unsafe Q upgrade')
    gs,ge,gprefix,gabc=game[0]
    a=engine.ABC(gabc)
    qclasses=a.find_multiname('OpponentArsenal','wormixmod')
    qdowns=a.find_multiname('onKeyDown','')
    qups=a.find_multiname('onKeyUp','')
    if len(qclasses)!=1 or not qdowns or not qups:
        raise ValueError('Cannot identify existing arsenal keyboard hooks')
    def mk_call(qmethod,returns_bool):
        # Existing hook calls onKeyDown(event) or onKeyUp(event) by unqualified name.
        x=bytes([0x60])+engine.vu(qclasses[0])+b'\xd1'
        x+=bytes([0x46 if returns_bool else 0x4f])+engine.vu(qmethod)+b'\x01'
        if returns_bool:
            x+=b'\x12\x01\x00\x00\x47'  # iffalse -> original, else returnvoid
        return x
    replacement={};changed=[]
    for name,qmethods in [('keyDownHandler',qdowns),('keyUpHandler',qups)]:
        mid=engine.method_in_class(a,engine.KEY_CLASS,name,False)
        body=a.bodies[mid]
        if body['exceptions']:
            raise ValueError('Keyboard hook method contains exception ranges')
        # P was installed *in front of* the O/Q keyboard hook. Treat its
        # verified interception prefix as opaque and preserve it byte-for-byte.
        prefix=b''
        pclasses=a.find_multiname('OpponentTurnOrder','wormixmod')
        if len(pclasses)==1:
            for qmethod in qmethods:
                pc=(b'\x60'+engine.vu(pclasses[0])+b'\xd1\x46'+
                    engine.vu(qmethod)+b'\x01\x12\x01\x00\x00\x47')
                if body['code'].startswith(pc):prefix=pc;break
        code=body['code'][len(prefix):]
        matches=[]
        for qmethod in qmethods:
            oldcall=mk_call(qmethod,False);newcall=mk_call(qmethod,True)
            if code.startswith(oldcall):matches.append(('old',oldcall,newcall))
            if code.startswith(newcall):matches.append(('new',oldcall,newcall))
        if len(matches)!=1:
            raise ValueError('Unknown or ambiguous existing '+name+' arsenal hook')
        state,oldcall,newcall=matches[0]
        if state=='old':
            updated=prefix+newcall+code[len(oldcall):]
            replacement[mid]=engine.encode_body(a,mid,updated)
            changed.append(name)
    if version in ('already-v12','v10-to-v12','v9-to-v12') and changed:
        raise ValueError('Detected partially upgraded Q arsenal hooks; refusing mixed version')
    if version=='v8-to-v12' and not changed:
        raise ValueError('Detected partially upgraded Q overlay; refusing mixed version')
    mods=[]
    if replacement:
        output=bytearray(gabc)
        for mid in sorted(replacement,key=lambda m:a.bodies[m]['start'],reverse=True):
            body=a.bodies[mid];output[body['start']:body['end']]=replacement[mid]
        updated=bytes(output);verified=engine.ABC(updated)
        for mid,ob in a.bodies.items():
            expected=engine.replacement_code_from_body(replacement[mid]) if mid in replacement else ob['code']
            if verified.bodies[mid]['code']!=expected:
                raise AssertionError('Game ABC method preservation failed: '+str(mid))
        assert verified.instances==a.instances and verified.classes==a.classes and verified.scripts==a.scripts
        mods.append((gs,ge,engine.swf_tag(82,gprefix+updated)))
    if version!='already-v12':
        mods.append((os,oe,engine.swf_tag(82,oprefix+new_overlay)))
    rewritten=bytearray(raw)
    for start,end,payload in sorted(mods,reverse=True):
        rewritten[start:end]=payload
    rewritten[4:8]=__import__('struct').pack('<I',len(rewritten))
    out_sig=signature.decode('ascii').lower() if compression=='keep' else compression
    if out_sig=='cws':
        out=b'CWS'+rewritten[3:8]+__import__('zlib').compress(rewritten[8:],9)
    elif out_sig=='fws':out=bytes(rewritten)
    else:raise ValueError('Unsupported SWF compression: '+str(out_sig))
    final,_=engine.unpack_swf(out)
    final_tags=list(engine.swf_tag_records(final))
    if len(tags)!=len(final_tags):raise AssertionError('SWF tag count changed')
    for (k,s,ds,end),(k2,s2,ds2,end2) in zip(tags,final_tags):
        if k!=k2 or (k!=82 and bytes(raw[s:end])!=bytes(final[s2:end2])):
            raise AssertionError('An unrelated SWF resource/tag changed')
    mod_count=0
    for k,s,ds,end in final_tags:
        if k!=82:continue
        prefix,abc=engine.doabc_parts(bytes(final[ds:end]))
        if prefix.endswith(engine.MOD_TAG_NAME):
            mod_count+=1
            if abc!=new_overlay:raise AssertionError('Q overlay verification failed')
    if mod_count!=1:raise AssertionError('Unexpected Q overlay count')
    import hashlib
    return out,{'status':'static-pass','version':'dual-O-Q-v12',
                'upgrade':version,'changed_game_methods':changed,'overlay_mod_abc':new_details,
                'Q':'self arsenal read-only on opponent turn, native selection on own turn',
                'O':'opponent arsenal read-only',
                'unrelated_swf_tags_preserved':True,'source_sha256':hashlib.sha256(swf).hexdigest(),
                'output_sha256':hashlib.sha256(out).hexdigest(),'runtime_tested':False}


# --- P: compact opponent move order overlay (client-side and read-only) ---
# This is appended after the O/Q overlay patch engine. It inserts a separate,
# tiny DoABC for arenamod::OpponentTurnOrder and hooks only key down/up.
# Data comes from the existing game master & live unit roster. It does not
# read/write multiplayer packets, change turn selection, or manipulate units.

# -------- Exact turn predictor (embedded, no companion file needed) --------
def build_predictor_abc(e):
    b=e.Builder(); q=b.q
    Q={key:q('',key) for key in (
        'Object','void','Boolean','int','String','panel','simDead','visibleRows',
        'rowCount','arrow','warning','init','hide','reset','beginRows',
        'registerRow','isSimDead','onPanelTouch','predictNext','updateArrow',
        'touchable','addEventListener','removeEventListener','getTouch',
        'getLocation','phase','y','stopImmediatePropagation','indexOf','push',
        'length','splice','refresh','lastText','text','x','rotation','alpha',
        'addChild','dispose','removeElement','addElementToCertainSortingLayer',
        'scene','gameMaster','teams','value','_-Sl','_-iV','_-jy','_-m1v',
        '_-q1v','isActive','_-oS','_-Ec','_-FA','_-VV','eliminated','_-FP',
        'units','getUnits','squad','isLocal','POINTERS_LAYER','TOUCH','ENDED',
    )}
    Q.update({
        'mod':q('wormixmod','OpponentTurnOrderPredictor'),
        'Pmod':q('wormixmod','OpponentTurnOrder'),
        'Singletons':q('ru.pragmatix.wormix.controller','Singletons'),
        'services':q('','_-t'),
        'TouchEvent':q('starling.events','TouchEvent'),
        'TouchPhase':q('starling.events','TouchPhase'),
        'Sprite':q('starling.display','Sprite'),
        'Quad':q('starling.display','Quad'),
        'SortingLayer':q('ru.pragmatix.wormix.scene','SortingLayer'),
        'squadI':q('ru.pragmatix.wormix.objects:IUnit','squad'),
        'unitX':q('ru.pragmatix.wormix.objects:IUnit','x'),
        'unitY':q('ru.pragmatix.wormix.objects:IUnit','y'),
        'arraySplice':q('','splice'),
        'vectorSplice':q('http://adobe.com/AS3/2006/builtin','splice'),
        'vectorIndexOf':q('http://adobe.com/AS3/2006/builtin','indexOf'),
        'Array':q('','Array'),
    })
    arr=b.runtime()
    Q['arr']=arr
    gold=b.uint(0xFFD700)
    shaft_wing_rot=b.dbl(0.7853981633974483)
    shaft_wing_neg=b.dbl(-0.7853981633974483)
    arrow_alpha=b.dbl(0.95)

    def gl(a,n):e.get(a,n)
    def sl(a,n):e.put(a,n)
    def prop(a,name):a.op(0x60,Q['mod']);a.op(0x66,Q[name])
    def setp(a,name,fn):a.op(0x60,Q['mod']);fn();a.op(0x61,Q[name])
    def pbyte(a,n):a.op(0x24,n)
    def new_array(a,local):
        a.op(0x5d,Q['Array']);a.op(0x4a,Q['Array'],0);sl(a,local)

    # Standard class/instance/script initializers.
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0xd0);a.op(0x49,0);a.op(0x47);iinit=a.out()
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0x47);cinit=a.out()
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0x5d,Q['mod']);a.op(0x60,Q['Object']);a.op(0x30)
    a.op(0x60,Q['Object']);a.op(0x58,0);a.op(0x1d);a.op(0x68,Q['mod']);a.op(0x47)
    scriptinit=a.out()

    # init(panel): make the panel a touch surface and attach one bubbling listener.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'panel');gl(a,1);a.br(0x13,'same_panel')
    prop(a,'panel');a.br(0x12,'attach')
    prop(a,'panel');a.op(0x60,Q['TouchEvent']);a.op(0x66,Q['TOUCH'])
    a.op(0x60,Q['mod']);a.op(0x66,Q['onPanelTouch'])
    a.op(0x4f,Q['removeEventListener'],2)
    a.mark('attach')
    setp(a,'panel',lambda:gl(a,1))
    gl(a,1);a.op(0x26);a.op(0x61,Q['touchable'])
    gl(a,1);a.op(0x60,Q['TouchEvent']);a.op(0x66,Q['TOUCH'])
    a.op(0x60,Q['mod']);a.op(0x66,Q['onPanelTouch'])
    a.op(0x4f,Q['addEventListener'],2)
    prop(a,'simDead');a.br(0x11,'same_panel')
    new_array(a,2);setp(a,'simDead',lambda:gl(a,2))
    a.mark('same_panel');a.op(0x47);init=a.out()

    # hide(): detach the panel listener and remove only our own world-space arrow.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'panel');a.br(0x12,'arrow')
    prop(a,'panel');a.op(0x60,Q['TouchEvent']);a.op(0x66,Q['TOUCH'])
    a.op(0x60,Q['mod']);a.op(0x66,Q['onPanelTouch'])
    a.op(0x4f,Q['removeEventListener'],2)
    setp(a,'panel',lambda:a.op(0x20))
    a.mark('arrow')
    prop(a,'arrow');a.br(0x12,'done')
    a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);a.op(0x66,Q['scene']);sl(a,1)
    gl(a,1);a.br(0x12,'dispose_only')
    gl(a,1);prop(a,'arrow');a.op(0x4f,Q['removeElement'],1)
    a.mark('dispose_only')
    prop(a,'arrow');a.op(0x4f,Q['dispose'],0)
    setp(a,'arrow',lambda:a.op(0x20))
    a.mark('done');a.op(0x47);hide=a.out()

    # reset(): called only when the P menu moves to a different battle screen.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
    new_array(a,1);setp(a,'simDead',lambda:gl(a,1))
    new_array(a,1);setp(a,'visibleRows',lambda:gl(a,1))
    setp(a,'rowCount',lambda:a.op(0x24,0))
    setp(a,'warning',lambda:a.op(0x27))
    a.op(0x47);reset=a.out()

    # beginRows(): clear the hit-test map before each text refresh.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    new_array(a,1);setp(a,'visibleRows',lambda:gl(a,1))
    setp(a,'rowCount',lambda:a.op(0x24,0))
    a.op(0x47);begin_rows=a.out()

    # registerRow(unit): preserve the exact row -> unit mapping displayed by P.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'visibleRows');a.br(0x11,'has_rows')
    new_array(a,2);setp(a,'visibleRows',lambda:gl(a,2))
    a.mark('has_rows')
    prop(a,'visibleRows');gl(a,1);a.op(0x4f,Q['push'],1)
    prop(a,'rowCount');a.op(0x24,1);a.op(0xa0);a.op(0x61,Q['rowCount'])
    a.op(0x47);register_row=a.out()

    # isSimDead(unit): Boolean.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'simDead');a.br(0x12,'false')
    prop(a,'simDead');gl(a,1);a.op(0x46,Q['indexOf'],1);a.op(0x24,0);a.br(0x18,'true')
    a.mark('false');a.op(0x27);a.op(0x48)
    a.mark('true');a.op(0x26);a.op(0x48)
    is_sim_dead=a.out()

    # onPanelTouch(event): tap a displayed row to toggle its hypothetical faint.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    gl(a,1);a.op(0x4f,Q['stopImmediatePropagation'],0)
    gl(a,1);prop(a,'panel');a.op(0x46,Q['getTouch'],1);sl(a,2)
    gl(a,2);a.br(0x12,'done')
    gl(a,2);a.op(0x66,Q['phase']);a.op(0x60,Q['TouchPhase']);a.op(0x66,Q['ENDED']);a.br(0x14,'done')
    gl(a,2);prop(a,'panel');a.op(0x46,Q['getLocation'],1);a.op(0x66,Q['y']);sl(a,3)
    gl(a,3);pbyte(a,18);a.br(0x15,'done')
    gl(a,3);prop(a,'rowCount');pbyte(a,26);a.op(0xa2);pbyte(a,18);a.op(0xa0);a.br(0x18,'done')
    gl(a,3);pbyte(a,18);a.op(0xa1);pbyte(a,26);a.op(0xa3);a.op(0x73);sl(a,4)
    prop(a,'visibleRows');gl(a,4);a.op(0x66,Q['arr']);sl(a,5)
    gl(a,5);a.br(0x12,'done')
    prop(a,'simDead');a.br(0x11,'has_sim')
    new_array(a,6);setp(a,'simDead',lambda:gl(a,6))
    a.mark('has_sim')
    prop(a,'simDead');gl(a,5);a.op(0x46,Q['indexOf'],1);sl(a,6)
    gl(a,6);pbyte(a,0);a.br(0x15,'add_sim')
    prop(a,'simDead');gl(a,6);pbyte(a,1);a.op(0x4f,Q['arraySplice'],2)
    a.br(0x10,'refresh')
    a.mark('add_sim')
    prop(a,'simDead');gl(a,5);a.op(0x4f,Q['push'],1)
    a.mark('refresh')
    a.op(0x60,Q['Pmod']);a.op(0x20);a.op(0x61,Q['lastText'])
    a.op(0x60,Q['Pmod']);a.op(0x4f,Q['refresh'],0)
    a.mark('done');a.op(0x47);panel_touch=a.out()

    # predictNext(gameMaster): invoke the ORIGINAL manager._-m1v() selection
    # routine after applying finalizeTurn's disposed-unit filtering to temporary
    # vectors. Every cursor and vector is restored before returning.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    setp(a,'warning',lambda:a.op(0x27))
    gl(a,1);a.br(0x12,'early_null')
    gl(a,1);a.op(0x66,Q['_-Sl']);sl(a,2)
    gl(a,2);a.br(0x12,'early_null')
    gl(a,2);a.op(0x66,Q['teams']);sl(a,3)
    gl(a,3);a.br(0x12,'early_null')
    gl(a,3);a.op(0x66,Q['length']);sl(a,4)
    gl(a,4);pbyte(a,0);a.br(0x13,'early_null')
    gl(a,2);a.op(0x66,Q['_-iV']);sl(a,33)
    gl(a,33);a.br(0x12,'early_null')
    gl(a,33);a.op(0x66,Q['value']);sl(a,5)
    # Locals 6..11 are snapshot arrays; 12..35 are loop/simulation scratch.
    pbyte(a,0);sl(a,25)  # modified=false
    a.op(0x20);sl(a,30)  # result=null
    a.mark('try_start')
    for n in range(6,12):new_array(a,n)
    prop(a,'simDead');sl(a,18)
    gl(a,18);a.br(0x11,'sim_ready')
    new_array(a,19);setp(a,'simDead',lambda:gl(a,19));prop(a,'simDead');sl(a,18)
    a.mark('sim_ready')
    pbyte(a,0);sl(a,22)  # totalUnits
    pbyte(a,0);sl(a,12)  # teamIndex
    a.br(0x10,'team_snapshot_guard')
    a.mark('team_snapshot',back=True)
    gl(a,3);gl(a,12);a.op(0x66,Q['arr']);sl(a,13)  # team
    gl(a,13);a.br(0x12,'snapshot_unsafe')
    gl(a,6);gl(a,13);a.op(0x66,Q['_-Ec']);a.op(0x4f,Q['push'],1)
    gl(a,7);gl(a,13);a.op(0x66,Q['_-FA']);a.op(0x4f,Q['push'],1)
    gl(a,13);a.op(0x66,Q['_-oS']);sl(a,14)  # squads
    gl(a,14);a.br(0x12,'snapshot_unsafe')
    pbyte(a,0);sl(a,15)  # squadIndex
    a.br(0x10,'squad_snapshot_guard')
    a.mark('squad_snapshot',back=True)
    gl(a,14);gl(a,15);a.op(0x66,Q['arr']);sl(a,16)
    gl(a,16);a.br(0x12,'snapshot_unsafe')
    gl(a,8);gl(a,16);a.op(0x4f,Q['push'],1)
    gl(a,9);gl(a,16);a.op(0x66,Q['_-FP']);a.op(0x4f,Q['push'],1)
    gl(a,10);gl(a,16);a.op(0x66,Q['units']);a.op(0x4f,Q['push'],1)
    gl(a,16);a.op(0x27);a.op(0x46,Q['getUnits'],1);sl(a,17)
    gl(a,17);a.br(0x12,'snapshot_unsafe')
    pbyte(a,0);sl(a,20)  # deadIndex
    a.br(0x10,'dead_guard')
    a.mark('dead_loop',back=True)
    gl(a,18);gl(a,20);a.op(0x66,Q['arr']);sl(a,21)
    gl(a,21);a.br(0x12,'dead_next')
    gl(a,21);a.op(0x66,Q['squadI']);gl(a,16);a.br(0x14,'dead_next')
    gl(a,17);gl(a,21);a.op(0x46,Q['vectorIndexOf'],1);sl(a,23)
    gl(a,23);pbyte(a,0);a.br(0x15,'dead_next')
    gl(a,17);gl(a,23);pbyte(a,1);a.op(0x4f,Q['vectorSplice'],2)
    a.mark('dead_next');a.op(0xc2,20)
    a.mark('dead_guard');gl(a,20);gl(a,18);a.op(0x66,Q['length']);a.br(0x15,'dead_loop')
    gl(a,11);gl(a,17);a.op(0x4f,Q['push'],1)
    gl(a,22);gl(a,17);a.op(0x66,Q['length']);a.op(0xa0);sl(a,22)
    a.op(0xc2,15)
    a.mark('squad_snapshot_guard');gl(a,15);gl(a,14);a.op(0x66,Q['length']);a.br(0x15,'squad_snapshot')
    a.op(0xc2,12)
    a.mark('team_snapshot_guard');gl(a,12);gl(a,4);a.br(0x15,'team_snapshot')
    # All snapshots are complete. Begin mutation of temporary vectors.
    a.op(0x26);sl(a,25)  # modified=true before the first replacement
    pbyte(a,0);sl(a,12)
    a.br(0x10,'apply_guard')
    a.mark('apply_loop',back=True)
    gl(a,8);gl(a,12);a.op(0x66,Q['arr']);sl(a,16)
    gl(a,11);gl(a,12);a.op(0x66,Q['arr']);sl(a,17)
    gl(a,16);gl(a,17);a.op(0x61,Q['units'])
    a.op(0xc2,12)
    a.mark('apply_guard');gl(a,12);gl(a,8);a.op(0x66,Q['length']);a.br(0x15,'apply_loop')
    # Repeatedly invoke the exact game method until the next non-local unit appears.
    a.mark('simulate')
    new_array(a,29)  # seen units
    pbyte(a,0);sl(a,27)  # step
    a.op(0x20);sl(a,30)  # result=null
    a.br(0x10,'step_guard')
    a.mark('step_loop',back=True)
    gl(a,2);a.op(0x46,Q['_-m1v'],0);sl(a,28)
    gl(a,28);a.br(0x12,'restore_path')
    gl(a,29);gl(a,28);a.op(0x46,Q['indexOf'],1);pbyte(a,0);a.br(0x18,'restore_path')
    gl(a,29);gl(a,28);a.op(0x4f,Q['push'],1)
    gl(a,28);a.op(0x66,Q['squadI']);sl(a,31)
    gl(a,31);a.br(0x12,'unsafe_candidate')
    gl(a,31);a.op(0x46,Q['isLocal'],0);a.br(0x11,'next_step')
    gl(a,28);sl(a,30)
    a.br(0x10,'restore_path')
    a.mark('unsafe_candidate')
    setp(a,'warning',lambda:a.op(0x26))
    a.br(0x10,'restore_path')
    a.mark('next_step');a.op(0xc2,27)
    a.mark('step_guard');gl(a,27);gl(a,22);pbyte(a,1);a.op(0xa0);a.br(0x15,'step_loop')
    a.mark('restore_path')
    a.mark('try_end')
    a.br(0x10,'restore')
    # Catch all VM exceptions from the original scheduler, then restore snapshots.
    a.mark('catch')
    a.op(0x29)
    setp(a,'warning',lambda:a.op(0x26))
    a.op(0x20);sl(a,30)
    gl(a,25);a.br(0x12,'catch_no_mutation')
    a.br(0x10,'restore')
    a.mark('catch_no_mutation')
    gl(a,30);a.op(0x48)
    # Restore manager/team/squad cursors and the original unit vectors.
    a.mark('restore')
    gl(a,2);a.op(0x66,Q['_-iV']);gl(a,5);a.op(0x61,Q['value'])
    pbyte(a,0);sl(a,12)
    a.br(0x10,'restore_team_guard')
    a.mark('restore_team_loop',back=True)
    gl(a,3);gl(a,12);a.op(0x66,Q['arr']);sl(a,13)
    gl(a,13);gl(a,6);gl(a,12);a.op(0x66,Q['arr']);a.op(0x61,Q['_-Ec'])
    gl(a,13);gl(a,7);gl(a,12);a.op(0x66,Q['arr']);a.op(0x61,Q['_-FA'])
    a.op(0xc2,12)
    a.mark('restore_team_guard');gl(a,12);gl(a,4);a.br(0x15,'restore_team_loop')
    pbyte(a,0);sl(a,32)
    a.br(0x10,'restore_squad_guard')
    a.mark('restore_squad_loop',back=True)
    gl(a,8);gl(a,32);a.op(0x66,Q['arr']);sl(a,16)
    gl(a,16);gl(a,9);gl(a,32);a.op(0x66,Q['arr']);a.op(0x61,Q['_-FP'])
    gl(a,16);gl(a,10);gl(a,32);a.op(0x66,Q['arr']);a.op(0x61,Q['units'])
    a.op(0xc2,32)
    a.mark('restore_squad_guard');gl(a,32);gl(a,8);a.op(0x66,Q['length']);a.br(0x15,'restore_squad_loop')
    gl(a,30);a.op(0x48)
    # Early exits before any temporary mutation.
    a.mark('snapshot_unsafe')
    setp(a,'warning',lambda:a.op(0x26))
    a.br(0x10,'early_null')
    a.mark('early_null');a.op(0x20);a.op(0x48)
    code_predict=a.out()
    exceptions=[(a.labels['try_start'],a.labels['try_end'],a.labels['catch'],0,0)]

    # updateArrow(target): persistent gold pointer in the game's pointer layer.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    gl(a,1);a.br(0x12,'remove')
    a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);a.op(0x66,Q['scene']);sl(a,3)
    gl(a,3);a.br(0x12,'done')
    prop(a,'arrow');a.br(0x11,'position')
    a.op(0x5d,Q['Sprite']);a.op(0x4a,Q['Sprite'],0);sl(a,2)
    gl(a,2);a.op(0x27);a.op(0x61,Q['touchable'])
    gl(a,2);a.op(0x2f,arrow_alpha);a.op(0x61,Q['alpha'])
    # Vertical shaft.
    a.op(0x5d,Q['Quad']);pbyte(a,6);pbyte(a,24);a.op(0x2e,gold);a.op(0x4a,Q['Quad'],3);sl(a,4)
    gl(a,4);a.b.extend(b'\x24\xfd');a.op(0x61,Q['x'])
    gl(a,2);gl(a,4);a.op(0x4f,Q['addChild'],1)
    # Left and right arrowhead strokes.
    a.op(0x5d,Q['Quad']);pbyte(a,5);pbyte(a,14);a.op(0x2e,gold);a.op(0x4a,Q['Quad'],3);sl(a,4)
    gl(a,4);a.op(0x2f,shaft_wing_rot);a.op(0x61,Q['rotation'])
    gl(a,4);a.b.extend(b'\x24\xf8');a.op(0x61,Q['x'])
    gl(a,4);pbyte(a,14);a.op(0x61,Q['y'])
    gl(a,2);gl(a,4);a.op(0x4f,Q['addChild'],1)
    a.op(0x5d,Q['Quad']);pbyte(a,5);pbyte(a,14);a.op(0x2e,gold);a.op(0x4a,Q['Quad'],3);sl(a,4)
    gl(a,4);a.op(0x2f,shaft_wing_neg);a.op(0x61,Q['rotation'])
    gl(a,4);pbyte(a,8);a.op(0x61,Q['x'])
    gl(a,4);pbyte(a,14);a.op(0x61,Q['y'])
    gl(a,2);gl(a,4);a.op(0x4f,Q['addChild'],1)
    setp(a,'arrow',lambda:gl(a,2))
    gl(a,3);prop(a,'arrow');a.op(0x60,Q['SortingLayer']);a.op(0x66,Q['POINTERS_LAYER']);a.op(0x4f,Q['addElementToCertainSortingLayer'],2)
    a.mark('position')
    prop(a,'arrow');gl(a,1);a.op(0x66,Q['unitX']);a.op(0x61,Q['x'])
    prop(a,'arrow');gl(a,1);a.op(0x66,Q['unitY']);pbyte(a,70);a.op(0xa1);a.op(0x61,Q['y'])
    a.br(0x10,'done')
    a.mark('remove')
    prop(a,'arrow');a.br(0x12,'done')
    a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);a.op(0x66,Q['scene']);sl(a,3)
    gl(a,3);a.br(0x12,'remove_dispose')
    gl(a,3);prop(a,'arrow');a.op(0x4f,Q['removeElement'],1)
    a.mark('remove_dispose')
    prop(a,'arrow');a.op(0x4f,Q['dispose'],0)
    setp(a,'arrow',lambda:a.op(0x20))
    a.mark('done');a.op(0x47);update_arrow=a.out()

    methods=[(0,Q['void'],[]),(0,Q['void'],[]),(0,Q['void'],[]),
             (1,Q['void'],[Q['Object']]),(0,Q['void'],[]),(0,Q['void'],[]),
             (0,Q['void'],[]),(1,Q['void'],[Q['Object']]),
             (1,Q['Boolean'],[Q['Object']]),(1,Q['void'],[Q['Object']]),
             (1,Q['Object'],[Q['Object']]),(1,Q['void'],[Q['Object']])]
    codes=[(iinit,2,1,4,5),(cinit,1,1,3,4),(scriptinit,3,1,1,3),
           (init,6,4,3,4),(hide,5,3,3,4),(reset,3,2,3,4),
           (begin_rows,3,2,3,4),(register_row,4,2,3,4),
           (is_sim_dead,3,2,3,4),(panel_touch,7,7,3,4),
           (code_predict,12,36,3,4,exceptions),(update_arrow,8,5,3,4)]
    output=bytearray(b.constants());output+=e.vu(len(methods))
    for argc,ret,args in methods:
        output+=e.vu(argc)+e.vu(ret)
        for arg in args:output+=e.vu(arg)
        output+=e.vu(0)+b'\0'
    output+=e.vu(0)  # metadata
    output+=e.vu(1)+e.vu(Q['mod'])+e.vu(Q['Object'])+b'\0'+e.vu(0)+e.vu(0)+e.vu(0)
    output+=e.vu(1)+e.vu(15)  # 6 static slots + 9 static methods
    for name,typeq in [('panel',Q['Object']),('simDead',Q['Object']),
        ('visibleRows',Q['Object']),('rowCount',Q['int']),('arrow',Q['Object']),
        ('warning',Q['Boolean'])]:
        output+=e.vu(Q[name])+b'\0'+e.vu(0)+e.vu(typeq)+e.vu(0)
    for i,name in [(3,'init'),(4,'hide'),(5,'reset'),(6,'beginRows'),
                   (7,'registerRow'),(8,'isSimDead'),(9,'onPanelTouch'),
                   (10,'predictNext'),(11,'updateArrow')]:
        output+=e.vu(Q[name])+b'\1'+e.vu(0)+e.vu(i)
    output+=e.vu(1)+e.vu(2)+e.vu(1)+e.vu(Q['mod'])+b'\4'+e.vu(1)+e.vu(0)
    output+=e.vu(len(codes))
    for i,entry in enumerate(codes):
        code,stack,localcount,idepth,mdepth=entry[:5]
        ex=entry[5] if len(entry)>5 else []
        output+=(e.vu(i)+e.vu(stack)+e.vu(localcount)+e.vu(idepth)+e.vu(mdepth)+
                 e.vu(len(code))+code+e.vu(len(ex)))
        for item in ex:
            for value in item:output+=e.vu(value)
        output+=e.vu(0)
    result=bytes(output)
    return result,{'class':'wormixmod::OpponentTurnOrderPredictor',
                   'algorithm':'GameMaster._-C1b -> TeamManager._-m1v -> TeamManager._-d1F -> Team._-q1V -> Squad._-kK',
                   'temporary_state':'disposed and hypothetical-dead units filtered; all pointers/vectors restored',
                   'methods':len(methods),'runtime_tested':False}


def _build_opponent_turn_order_abc(e, *, legacy_cached_text=False, use_predictor=False):
    """Create P overlay; legacy flag builds exact old bytes for safe upgrades."""
    b=e.Builder();q=b.q
    Q={key:q('',key) for key in ('Object','void','Boolean','int','String',
        'onKeyDown','onKeyUp','onFrame','hide','refresh','keyCode','panel','label',
        'shown','held','known','last','battleScreen','lastText','highlight','visible','length','indexOf',
        'push','text','x','y','alpha','touchable','addChild','removeFromParent',
        'addEventListener','activeScreenID','screenNavigator','activeScreen',
        'BATTLE_SCENE','isLocal','getAllUnits','disposed','hp','squad','getId')}
    Q.update({'mod':q('wormixmod','OpponentTurnOrder'),
        'Application':q('ru.pragmatix.wormix.controller','Application')})
    # Application resides in a different package in the existing O/Q overlay.
    Q['Application']=q('','Application')
    if use_predictor:
        Q['Predictor']=q('wormixmod','OpponentTurnOrderPredictor')
        for name in ('init','reset','beginRows','registerRow','isSimDead','predictNext','updateArrow','warning'):
            Q[name]=q('',name)
    Q['screenConst']=q('ru.pragmatix.wormix.gui.screen','_-FR')
    Q['Singletons']=q('ru.pragmatix.wormix.controller','Singletons')
    Q['services']=q('','_-t');Q['gameMaster']=q('','gameMaster')
    Q['localTurn']=q('ru.pragmatix.wormix.game:IGameMaster','localTurn')
    Q['activeUnit']=q('ru.pragmatix.wormix.game:IGameMaster','activeUnit')
    Q['squadI']=q('ru.pragmatix.wormix.objects:IUnit','squad')
    Q['hpI']=q('ru.pragmatix.wormix.objects:IUnit','hp')
    Q['disposedI']=q('ru.pragmatix.wormix.objects:IUnit','disposed')
    Q['Sprite']=q('starling.display','Sprite')
    Q['Quad']=q('starling.display','Quad')
    Q['TextField']=q('starling.text','TextField')
    Q['TextFormat']=q('starling.text','TextFormat')
    Q['Array']=q('','Array')
    Q['enterFrame']=q('','ENTER_FRAME')
    Q['Event']=q('starling.events','Event')
    arr=b.runtime()
    Q['arr']=arr
    Q['bg']=b.uint(0x172236);Q['white']=b.uint(0xffffff);Q['gold']=b.uint(0x806D23)
    opacity=b.dbl(0.88)
    def gl(a,n):e.get(a,n)
    def sl(a,n):e.put(a,n)
    def prop(a,name):a.op(0x60,Q['mod']);a.op(0x66,Q[name])
    def setp(a,name,fn):a.op(0x60,Q['mod']);fn();a.op(0x61,Q[name])
    def pstr(a,s):a.op(0x2c,b.s(s))
    def pu(a,n):a.op(0x25,n)
    def ret(a,yes):a.op(0x26 if yes else 0x27);a.op(0x48)

    # iinit, cinit, script init (same valid structure as existing O/Q helper).
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0xd0);a.op(0x49,0);a.op(0x47);iinit=a.out()
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0x47);cinit=a.out()
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0x5d,Q['mod']);a.op(0x60,Q['Object']);a.op(0x30)
    a.op(0x60,Q['Object']);a.op(0x58,0);a.op(0x1d);a.op(0x68,Q['mod']);a.op(0x47)
    scriptinit=a.out()

    # hide(): removes the scene-local, self-refreshed display. Keep roster
    # references while toggled off so the next move remains predictable.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    setp(a,'shown',lambda:a.op(0x27))
    if use_predictor:
        a.op(0x60,Q['Predictor']);a.op(0x4f,Q['hide'],0)
    # A freshly rebuilt TextField starts empty. Invalidate its previous
    # contents so refresh() always paints text on the next P toggle.
    if not legacy_cached_text:
        setp(a,'lastText',lambda:a.op(0x20))
    prop(a,'panel');a.br(0x12,'done')
    prop(a,'panel');a.op(0x26);a.op(0x4f,Q['removeFromParent'],1)
    setp(a,'panel',lambda:a.op(0x20))
    setp(a,'label',lambda:a.op(0x20))
    setp(a,'highlight',lambda:a.op(0x20))
    a.mark('done');a.op(0x47);hide=a.out()

    # onKeyUp: only P key is consumed; all original keys flow to their handlers.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    gl(a,1);a.op(0x66,Q['keyCode']);a.op(0x24,80);a.br(0x14,'false')
    setp(a,'held',lambda:a.op(0x27))
    ret(a,True)
    a.mark('false');ret(a,False);up=a.out()

    # onKeyDown: only P is handled, and key repeat is suppressed. The full
    # overlay is owned by the Starling battle screen, not by the network model.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    gl(a,1);a.op(0x66,Q['keyCode']);a.op(0x24,80);a.br(0x14,'false')
    prop(a,'held');a.br(0x11,'true')
    setp(a,'held',lambda:a.op(0x26))
    prop(a,'shown');a.br(0x12,'open')
    a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
    a.br(0x10,'true')
    a.mark('open')
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.br(0x12,'true')
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.op(0x66,Q['activeScreenID'])
    a.op(0x60,Q['screenConst']);a.op(0x66,Q['BATTLE_SCENE']);a.br(0x14,'true')
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.op(0x66,Q['activeScreen']);sl(a,2)
    gl(a,2);a.br(0x12,'true')
    # Avoid retaining team references between distinct battle screens.
    prop(a,'battleScreen');gl(a,2);a.br(0x13,'same_screen')
    setp(a,'known',lambda:a.op(0x20))
    setp(a,'last',lambda:a.op(0x20))
    setp(a,'battleScreen',lambda:gl(a,2))
    if use_predictor:
        a.op(0x60,Q['Predictor']);a.op(0x4f,Q['reset'],0)
    a.mark('same_screen')
    a.op(0x5d,Q['Sprite']);a.op(0x4a,Q['Sprite'],0);sl(a,3)
    gl(a,3);a.op(0x27);a.op(0x61,Q['touchable'])
    gl(a,3);a.op(0x24,10);a.op(0x61,Q['x'])
    gl(a,3);a.op(0x25,120);a.op(0x61,Q['y'])
    # dark translucent 246x218 backdrop
    a.op(0x5d,Q['Quad']);pu(a,246);pu(a,218);a.op(0x2e,Q['bg']);a.op(0x4a,Q['Quad'],3);sl(a,4)
    gl(a,4);a.op(0x2f,opacity);a.op(0x61,Q['alpha'])
    gl(a,3);gl(a,4);a.op(0x4f,Q['addChild'],1)
    # Thin gold highlight behind the next character (not just a text arrow).
    a.op(0x5d,Q['Quad']);pu(a,232);a.op(0x24,18);a.op(0x2e,Q['gold'])
    a.op(0x4a,Q['Quad'],3);sl(a,7)
    gl(a,7);a.op(0x27);a.op(0x61,Q['visible'])
    gl(a,7);a.op(0x24,7);a.op(0x61,Q['x'])
    gl(a,3);gl(a,7);a.op(0x4f,Q['addChild'],1)
    setp(a,'highlight',lambda:gl(a,7))
    # TextFormat('Arial',13,white) for reliable embedded/system text rendering
    a.op(0x5d,Q['TextFormat']);pstr(a,'Arial');a.op(0x24,13);a.op(0x2e,Q['white'])
    a.op(0x4a,Q['TextFormat'],3);sl(a,5)
    a.op(0x5d,Q['TextField']);pu(a,232);pu(a,207);pstr(a,'');gl(a,5)
    a.op(0x4a,Q['TextField'],4);sl(a,6)
    gl(a,6);a.op(0x24,7);a.op(0x61,Q['x'])
    gl(a,6);a.op(0x24,6);a.op(0x61,Q['y'])
    gl(a,3);gl(a,6);a.op(0x4f,Q['addChild'],1)
    gl(a,2);gl(a,3);a.op(0x4f,Q['addChild'],1)
    setp(a,'panel',lambda:gl(a,3))
    if use_predictor:
        a.op(0x60,Q['Predictor']);gl(a,3);a.op(0x4f,Q['init'],1)
    setp(a,'label',lambda:gl(a,6))
    setp(a,'shown',lambda:a.op(0x26))
    # Attach Starling frame callback to the visible sprite (not a global tick).
    gl(a,3);a.op(0x60,Q['Event']);a.op(0x66,Q['enterFrame'])
    a.op(0x60,Q['mod']);a.op(0x66,Q['onFrame'])
    a.op(0x4f,Q['addEventListener'],2)
    a.op(0x60,Q['mod']);a.op(0x4f,Q['refresh'],0)
    a.mark('true');ret(a,True)
    a.mark('false');ret(a,False)
    down=a.out()

    # onFrame: called by Starling on the display tree each frame while visible.
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0x60,Q['mod']);a.op(0x4f,Q['refresh'],0);a.op(0x47)
    frame=a.out()

    # refresh locals: 1=master, 2=allUnits, 3=index, 4=unit, 5=known,
    # 6=active, 7=lastIdx, 8=scanIdx, 9=next, 10=text, 11=shownCount,
    # 12=length, 13=origin, 14=scanCount, 15=squad, 16=screen.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'shown');a.br(0x12,'done')
    prop(a,'label');a.br(0x12,'done')
    if use_predictor:
        a.op(0x60,Q['Predictor']);a.op(0x4f,Q['beginRows'],0)
    prop(a,'highlight');a.op(0x27);a.op(0x61,Q['visible'])
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.br(0x12,'remove')
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.op(0x66,Q['activeScreenID'])
    a.op(0x60,Q['screenConst']);a.op(0x66,Q['BATTLE_SCENE']);a.br(0x14,'remove')
    a.op(0x60,Q['Application']);a.op(0x66,Q['screenNavigator']);a.op(0x66,Q['activeScreen']);sl(a,16)
    prop(a,'battleScreen');gl(a,16);a.br(0x14,'remove')
    a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);sl(a,1)
    gl(a,1);a.br(0x12,'done')
    gl(a,1);a.op(0x66,Q['gameMaster']);sl(a,1)
    gl(a,1);a.br(0x12,'done')
    gl(a,1);a.op(0x26);a.op(0x46,Q['getAllUnits'],1);sl(a,2)
    gl(a,2);a.br(0x12,'done')
    prop(a,'known');sl(a,5)
    gl(a,5);a.br(0x11,'known_ok')
    a.op(0x5d,Q['Array']);a.op(0x4a,Q['Array'],0);sl(a,5)
    setp(a,'known',lambda:gl(a,5))
    a.mark('known_ok')
    a.op(0x24,0);sl(a,3)
    a.br(0x10,'scan_guard')
    a.mark('scan',back=True)
    gl(a,2);gl(a,3);a.op(0x66,Q['arr']);sl(a,4)
    gl(a,4);a.br(0x12,'scan_next')
    gl(a,4);a.op(0x66,Q['squadI']);sl(a,15)
    gl(a,15);a.br(0x12,'scan_next')
    gl(a,15);a.op(0x46,Q['isLocal'],0);a.br(0x11,'scan_next')
    gl(a,5);gl(a,4);a.op(0x46,Q['indexOf'],1);a.b.extend(b'\x24\xff');a.br(0x14,'scan_next')
    gl(a,5);gl(a,4);a.op(0x46,Q['push'],1);a.op(0x29)
    a.mark('scan_next');a.op(0xc2,3)
    a.mark('scan_guard');gl(a,3);gl(a,2);a.op(0x66,Q['length']);a.br(0x15,'scan')
    if use_predictor:
        a.op(0x60,Q['Predictor']);gl(a,1);a.op(0x46,Q['predictNext'],1);sl(a,9)
        a.op(0x60,Q['Predictor']);gl(a,9);a.op(0x4f,Q['updateArrow'],1)
    else:
        # Update last seen opponent during their active turn. Do not mistake
        # non-player summons/other teams for an opponent teammate.
        gl(a,1);a.op(0x46,Q['localTurn'],0);a.br(0x11,'skip_active')
        gl(a,1);a.op(0x66,Q['activeUnit']);sl(a,6)
        gl(a,6);a.br(0x12,'skip_active')
        gl(a,5);gl(a,6);a.op(0x46,Q['indexOf'],1);a.op(0x24,0);a.br(0x15,'skip_active')
        setp(a,'last',lambda:gl(a,6))
        a.mark('skip_active')
        # next index = (last alive enemy's position + 1), wrapping. Keeping the
        # original array also preserves position if last-seen character has died.
        gl(a,5);a.op(0x66,Q['length']);sl(a,12)
        prop(a,'last');sl(a,6)
        a.b.extend(b'\x24\xff');sl(a,7)
        gl(a,6);a.br(0x12,'last_done')
        gl(a,5);gl(a,6);a.op(0x46,Q['indexOf'],1);sl(a,7)
        a.mark('last_done')
        gl(a,7);a.op(0x24,1);a.op(0xa0);sl(a,13)
        a.op(0x20);sl(a,9)
        a.op(0x24,0);sl(a,14)
        a.br(0x10,'next_guard')
        a.mark('next_scan',back=True)
        gl(a,13);gl(a,14);a.op(0xa0);sl(a,8)
        gl(a,8);gl(a,12);a.br(0x15,'under_len')
        gl(a,8);gl(a,12);a.op(0xa1);sl(a,8)
        a.mark('under_len')
        gl(a,5);gl(a,8);a.op(0x66,Q['arr']);sl(a,4)
        gl(a,4);a.br(0x12,'next_continue')
        gl(a,4);a.op(0x66,Q['disposedI']);a.br(0x11,'next_continue')
        gl(a,4);a.op(0x66,Q['hpI']);a.op(0x24,0);a.br(0x16,'next_continue')
        gl(a,4);sl(a,9)
        a.br(0x10,'next_done')
        a.mark('next_continue');a.op(0xc2,14)
        a.mark('next_guard');gl(a,14);gl(a,12);a.br(0x15,'next_scan')
        a.mark('next_done')
    # Build a small, strictly read-only multiline label. HP is the visible
    # identity; object references are used internally to survive damage.
    if use_predictor:
        a.op(0x60,Q['Predictor']);a.op(0x66,Q['warning']);a.br(0x12,'normal_header')
        pstr(a,'ENEMY ORDER [P]  ENGINE EDGE\n');sl(a,10);a.br(0x10,'header_done')
        a.mark('normal_header');pstr(a,'ENEMY ORDER [P]  TAP=FAINT/UNDO\n');sl(a,10)
        a.mark('header_done')
    else:
        pstr(a,'ENEMY ORDER  [P]\n');sl(a,10)
    a.op(0x24,0);sl(a,3)
    a.op(0x24,0);sl(a,11)
    a.br(0x10,'text_guard')
    a.mark('text_loop',back=True)
    gl(a,5);gl(a,3);a.op(0x66,Q['arr']);sl(a,4)
    gl(a,4);a.br(0x12,'text_next')
    gl(a,4);a.op(0x66,Q['disposedI']);a.br(0x11,'text_next')
    if not use_predictor:
        gl(a,4);a.op(0x66,Q['hpI']);a.op(0x24,0);a.br(0x16,'text_next')
    # Max 8 rows to stay inside the compact panel.
    gl(a,11);a.op(0x24,8);a.br(0x18,'text_done')
    if use_predictor:
        a.op(0x60,Q['Predictor']);gl(a,4);a.op(0x4f,Q['registerRow'],1)
        a.op(0x60,Q['Predictor']);gl(a,4);a.op(0x46,Q['isSimDead'],1);sl(a,17)
    if use_predictor:
        gl(a,17);a.br(0x11,'sim_prefix')
        gl(a,10);gl(a,4);gl(a,9);a.br(0x14,'not_next')
        pstr(a,'> ');a.br(0x10,'got_prefix')
        a.mark('not_next');pstr(a,'  ');a.br(0x10,'got_prefix')
        a.mark('sim_prefix');pstr(a,'x ')
        a.mark('got_prefix');a.op(0xa0)
    else:
        gl(a,10);gl(a,4);gl(a,9);a.br(0x14,'not_next')
        pstr(a,'> ');a.br(0x10,'got_prefix')
        a.mark('not_next');pstr(a,'  ')
        a.mark('got_prefix');a.op(0xa0)
    gl(a,11);a.op(0x24,1);a.op(0xa0);a.op(0x70);a.op(0xa0)
    pstr(a,'.  ');a.op(0xa0)
    gl(a,4);a.op(0x66,Q['hpI']);a.op(0x70);a.op(0xa0)
    pstr(a,' HP');a.op(0xa0)
    if use_predictor:
        gl(a,17);a.br(0x11,'sim_suffix')
        gl(a,4);gl(a,9);a.br(0x14,'no_next_suffix')
        pstr(a,'  < NEXT');a.op(0xa0)
        prop(a,'highlight');gl(a,11);a.op(0x24,18);a.op(0xa2)
        a.op(0x24,26);a.op(0xa0);a.op(0x61,Q['y'])
        prop(a,'highlight');a.op(0x26);a.op(0x61,Q['visible'])
        a.br(0x10,'no_next_suffix')
        a.mark('sim_suffix');pstr(a,'  [SIM OUT]');a.op(0xa0)
        a.br(0x10,'no_next_suffix')
        a.mark('no_next_suffix')
    else:
        gl(a,4);gl(a,9);a.br(0x14,'no_next_suffix')
        pstr(a,'  < NEXT');a.op(0xa0)
        prop(a,'highlight');gl(a,11);a.op(0x24,18);a.op(0xa2)
        a.op(0x24,26);a.op(0xa0);a.op(0x61,Q['y'])
        prop(a,'highlight');a.op(0x26);a.op(0x61,Q['visible'])
        a.mark('no_next_suffix')
    pstr(a,'\n');a.op(0xa0)
    sl(a,10)
    a.op(0xc2,11)
    a.mark('text_next');a.op(0xc2,3)
    a.mark('text_guard');gl(a,3);gl(a,12);a.br(0x15,'text_loop')
    a.mark('text_done')
    gl(a,11);a.op(0x24,0);a.br(0x14,'show')
    gl(a,10);pstr(a,'  No surviving opponents');a.op(0xa0);sl(a,10)
    a.mark('show')
    prop(a,'lastText');gl(a,10);a.br(0x13,'done')
    setp(a,'lastText',lambda:gl(a,10))
    prop(a,'label');gl(a,10);a.op(0x61,Q['text'])
    a.br(0x10,'done')
    a.mark('remove')
    a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
    setp(a,'known',lambda:a.op(0x20))
    setp(a,'last',lambda:a.op(0x20))
    setp(a,'battleScreen',lambda:a.op(0x20))
    if use_predictor:
        a.op(0x60,Q['Predictor']);a.op(0x4f,Q['reset'],0)
    a.mark('done');a.op(0x47)
    refresh=a.out()

    methods=[(0,Q['void'],[]),(0,Q['void'],[]),(0,Q['void'],[]),
             (1,Q['Boolean'],[Q['Object']]),(1,Q['Boolean'],[Q['Object']]),
             (0,Q['void'],[]),(1,Q['void'],[Q['Object']]),(0,Q['void'],[])]
    refresh_stack=16 if use_predictor else 14
    refresh_locals=18 if use_predictor else 17
    codes=[(iinit,2,1,4,5),(cinit,1,1,3,4),(scriptinit,3,1,1,3),
           (down,12,8,3,4),(up,3,2,3,4),(hide,3,1,3,4),
           (frame,2,2,3,4),(refresh,refresh_stack,refresh_locals,3,4)]
    output=bytearray(b.constants());output+=e.vu(len(methods))
    for argc,ret,args in methods:
        output+=e.vu(argc)+e.vu(ret)
        for arg in args:output+=e.vu(arg)
        output+=e.vu(0)+b'\0'
    output+=e.vu(0)  # metadata
    output+=e.vu(1)+e.vu(Q['mod'])+e.vu(Q['Object'])+b'\0'+e.vu(0)+e.vu(0)+e.vu(0)
    output+=e.vu(1)+e.vu(14)  # 9 slots + 5 static methods
    for name,typeq in [('panel',Q['Object']),('label',Q['Object']),('shown',Q['Boolean']),
        ('held',Q['Boolean']),('known',Q['Object']),('last',Q['Object']),
        ('battleScreen',Q['Object']),('lastText',Q['String']),('highlight',Q['Object'])]:
        output+=e.vu(Q[name])+b'\0'+e.vu(0)+e.vu(typeq)+e.vu(0)
    for i,name in [(3,'onKeyDown'),(4,'onKeyUp'),(5,'hide'),(6,'onFrame'),(7,'refresh')]:
        output+=e.vu(Q[name])+b'\1'+e.vu(0)+e.vu(i)
    output+=e.vu(1)+e.vu(2)+e.vu(1)+e.vu(Q['mod'])+b'\4'+e.vu(1)+e.vu(0)
    output+=e.vu(len(codes))
    for i,(code,stack,localcount,idepth,mdepth) in enumerate(codes):
        output+=(e.vu(i)+e.vu(stack)+e.vu(localcount)+e.vu(idepth)+e.vu(mdepth)+
                 e.vu(len(code))+code+e.vu(0)+e.vu(0))
    result=bytes(output);parsed=e.ABC(result)
    assert len(parsed.methods)==8 and len(parsed.bodies)==8
    assert parsed.mname(parsed.instances[0]['name'])=='wormixmod::OpponentTurnOrder'
    assert all(parsed.bodies[i]['code']==codes[i][0] for i in range(8))
    details={'mod_class':'wormixmod::OpponentTurnOrder', 'mode':'read-only',
        'display':'live opponent HP order, next surviving character marked',
        'source':'live game master squads/units', 'methods':8}
    if use_predictor:
        details.update({'version':'P-v3-exact-scheduler','prediction':'calls original GameMaster/SquadManager scheduler with temporary filtered unit vectors; restores all cursors and vectors','interaction':'tap an opponent row to simulate faint; tap again to restore','arrow':'persistent gold arrow above predicted next opponent','runtime_tested':False})
    return result,details


def patch_opponent_turn_order_p(swf:bytes,compression='keep',engine=None):
    """Incremental P v3 overlay: exact scheduler, tap-to-faint simulation, gold arrow.

    One independent new DoABC and two keyboard input-method prefixes. No
    changes to the game master, network serializers, unit stats or assets.
    """
    if engine is None:
        engine=_import_engine(_OPPONENT_SOURCE,'arena_opponent_turn_order_p')
    import struct,zlib,hashlib
    raw,sig=engine.unpack_swf(swf)
    tags=list(engine.swf_tag_records(raw))
    wanted,details=_build_opponent_turn_order_abc(engine,use_predictor=True)
    # Keep byte-exact fingerprints for the two prior P overlays. Only upgrade
    # these known versions; refuse unknown third-party DoABC payloads.
    previous_v2,_=_build_opponent_turn_order_abc(engine)
    previous_v1,_=_build_opponent_turn_order_abc(engine,legacy_cached_text=True)
    predictor_wanted,predictor_details=build_predictor_abc(engine)
    ptag=b'OpponentTurnOrderMod\0'
    predtag=b'OpponentTurnOrderPredictorMod\0'
    extra=[];predictors=[];games=[];oldmod=[]
    for k,s,ds,end in tags:
        if k!=82:continue
        prefix,body=engine.doabc_parts(bytes(raw[ds:end]))
        if prefix.endswith(ptag):extra.append((s,end,prefix,body))
        elif prefix.endswith(predtag):predictors.append((s,end,prefix,body))
        elif prefix.endswith(engine.MOD_TAG_NAME):oldmod.append((s,end,prefix,body))
        elif engine.method_in_class(engine.ABC(body),engine.KEY_CLASS,'keyDownHandler',False) is not None:
            games.append((s,end,prefix,body))
    if len(games)!=1 or len(oldmod)!=1 or len(extra)>1 or len(predictors)>1:
        raise ValueError('P patch requires one game ABC, one O/Q overlay, and at most one P/predictor DoABC')
    if not extra and not oldmod[0][3]==_build_dual_arsenal_abc(engine)[0]:
        raise ValueError('P patch requires installed v12 Q/O overlay. Apply --arsenal-q-only first.')
    if extra and extra[0][3] not in (wanted,previous_v1,previous_v2):
        raise ValueError('Existing P overlay differs from verified v1/v2 implementations; no overwrite')
    if predictors and predictors[0][3] != predictor_wanted:
        raise ValueError('Existing P predictor helper differs from the verified implementation; no overwrite')
    gs,ge,gprefix,gabc=games[0]
    a=engine.ABC(gabc)
    # Reuse the installed public method names, and append the one QName for
    # the new P class. The existing 'arenamod' namespace is already defined.
    pclasses=a.find_multiname('OpponentTurnOrder','wormixmod')
    qdowns=a.find_multiname('onKeyDown','')
    qups=a.find_multiname('onKeyUp','')
    if not qdowns or not qups:
        raise ValueError('Installed O/Q keyboard method names not found')
    namespace=next((i for i,x in enumerate(a.namespaces)
        if x and x[0]==0x16 and a.strings[x[1]]=='wormixmod'),None)
    if namespace is None:raise ValueError('O/Q wormixmod namespace missing')
    edits=[]
    if pclasses:
        if len(pclasses)!=1:raise ValueError('Ambiguous P class QName')
        qp=pclasses[0]
    else:qp=len(a.multinames)
    pdown=qdowns[0];pup=qups[0]
    def hook(qmethod):
        return (b'\x60'+engine.vu(qp)+b'\xd1\x46'+engine.vu(qmethod)+
                b'\x01\x12\x01\x00\x00\x47')
    replacements={};state=[]
    for method,idx in [('keyDownHandler',pdown),('keyUpHandler',pup)]:
        mid=engine.method_in_class(a,engine.KEY_CLASS,method,False)
        body=a.bodies[mid]
        if body['exceptions']:raise ValueError('P patch refuses keyboard exception tables')
        code=body['code'];h=hook(idx)
        if code.startswith(h):state.append('installed')
        else:
            # Require the existing O/Q bool interceptor, so we never insert
            # into unknown third-party handlers without a recognized anchor.
            qclass=a.find_multiname('OpponentArsenal','wormixmod')
            oldhook=(b'\x60'+engine.vu(qclass[0])+b'\xd1\x46'+engine.vu(idx)+
                     b'\x01\x12\x01\x00\x00\x47')
            if not code.startswith(oldhook):
                raise ValueError('Unexpected '+method+' keyboard hook. No modifications written.')
            state.append('new')
            replacements[mid]=engine.encode_body(a,mid,h+code)
    if len(set(state))!=1:raise ValueError('Partially installed P patch; refusing inconsistent state')
    if state[0]=='installed' and not extra:
        raise ValueError('P keyboard hooks exist but overlay tag is missing')
    if state[0]=='new' and extra:
        raise ValueError('P overlay tag exists but keyboard hooks are missing')
    mods=[]
    if replacements:
        patched=bytearray(gabc)
        for mid in sorted(replacements,key=lambda m:a.bodies[m]['start'],reverse=True):
            body=a.bodies[mid]
            patched[body['start']:body['end']]=replacements[mid]
        # Add a P QName string/multiname, keeping every original index stable.
        if not pclasses:
            strindex=a.strings.index('OpponentTurnOrder') if 'OpponentTurnOrder' in a.strings else a.string_count
            if strindex==a.string_count:
                r=engine.R(gabc,a.string_start);r.u30()
                strings=(engine.vu(a.string_count+1)+gabc[r.p:a.string_end]+
                    engine.vu(len(b'OpponentTurnOrder'))+b'OpponentTurnOrder')
                patched[a.string_start:a.string_end]=strings
            rr=engine.R(gabc,a.string_end);count=rr.u30()
            for _ in range(count-1):rr.b1();rr.u30()
            rr.u30()
            for _ in range(len(a.nssets)-1):
                z=rr.u30()
                for __ in range(z):rr.u30()
            mn_start=rr.p;n=rr.u30()
            for _ in range(n-1):
                kind=rr.b1()
                if kind in (7,13,9,14):rr.u30();rr.u30()
                elif kind in (15,16,27,28):rr.u30()
                elif kind in (17,18):pass
                elif kind==29:
                    rr.u30();n1=rr.u30()
                    for __ in range(n1):rr.u30()
                else:raise ValueError('Unexpected ABC multiname kind '+str(kind))
            mn_end=rr.p
            # Important: insertion offsets based on original ABC; insert from
            # high to low so string modification cannot shift multiname offset.
            # The multi and string insertion above both use slices of `gabc`.
            newmn=engine.vu(len(a.multinames)+1)+gabc[mn_start+len(engine.vu(len(a.multinames))):mn_end]
            newmn+=b'\x07'+engine.vu(namespace)+engine.vu(strindex)
            # Reconstruct to avoid reapplying a previously displaced region.
            fixed=bytearray(gabc)
            for mid in sorted(replacements,key=lambda m:a.bodies[m]['start'],reverse=True):
                bb=a.bodies[mid];fixed[bb['start']:bb['end']]=replacements[mid]
            fixed[mn_start:mn_end]=newmn
            if strindex==a.string_count:fixed[a.string_start:a.string_end]=strings
            patched=fixed
        parsed=engine.ABC(bytes(patched))
        assert parsed.mname(qp)=='wormixmod::OpponentTurnOrder'
        for mid,ob in a.bodies.items():
            expected=engine.replacement_code_from_body(replacements[mid]) if mid in replacements else ob['code']
            if parsed.bodies[mid]['code']!=expected:
                raise AssertionError('Unexpected game method modified: '+str(mid))
        assert parsed.instances==a.instances and parsed.classes==a.classes and parsed.scripts==a.scripts
        mods.append((gs,ge,engine.swf_tag(82,gprefix+bytes(patched))))
    if not extra:
        mods.append((gs,gs,engine.swf_tag(82,b'\x00\x00\x00\x00'+ptag+wanted)))
    elif extra[0][3] != wanted:
        ps,pe,prefix,_=extra[0]
        mods.append((ps,pe,engine.swf_tag(82,prefix+wanted)))
    if not predictors:
        mods.append((gs,gs,engine.swf_tag(82,b'\x00\x00\x00\x00'+predtag+predictor_wanted)))
    output=bytearray(raw)
    for s,end,data in sorted(mods,key=lambda x:(x[0],x[1]),reverse=True):
        output[s:end]=data
    output[4:8]=struct.pack('<I',len(output))
    compression=sig.decode('ascii').lower() if compression=='keep' else compression
    if compression=='cws':result=b'CWS'+output[3:8]+zlib.compress(output[8:],9)
    elif compression=='fws':result=bytes(output)
    else:raise ValueError('Unsupported SWF compression')
    restored,_=engine.unpack_swf(result)
    rt=list(engine.swf_tag_records(restored))
    before=[bytes(raw[s:end]) for k,s,ds,end in tags if k!=82]
    after=[bytes(restored[s:end]) for k,s,ds,end in rt if k!=82]
    assert before==after,'Non-ABC resources unexpectedly changed'
    count=0;predictor_count=0
    for k,s,ds,end in rt:
        if k!=82:continue
        prefix,body=engine.doabc_parts(restored[ds:end])
        if prefix.endswith(ptag):
            assert body==wanted;count+=1
        elif prefix.endswith(predtag):
            assert body==predictor_wanted;predictor_count+=1
    assert count==1 and predictor_count==1
    if not extra:upgrade='new-v3'
    elif extra[0][3]==previous_v1:upgrade='v1-to-v3'
    elif extra[0][3]==previous_v2:upgrade='v2-to-v3'
    else:upgrade='already-v3'
    return result,{'status':'static-pass','feature':'P exact game scheduler + tap-to-simulate-faint + gold next-opponent arrow',
        'upgrade':upgrade,
        'modified_methods':list(('keyDownHandler','keyUpHandler') if replacements else ()),
        'new_DoABC':not bool(extra), 'new_predictor_DoABC':not bool(predictors),
        'other_assets_preserved':True,
        'output_sha256':hashlib.sha256(result).hexdigest(),'runtime_tested':False,
        'prediction':'calls original SquadManager._-m1v() used by GameMaster._-C1b; skips local actors and restores all temporary state',
        'simulation':'tap an opponent row to remove that unit from a temporary post-finalize roster; tap again to restore'}


# -------- Cloaked Guardian (embedded incremental patch) --------
_GUARDIAN_HIDEABLE = ("ru.pragmatix.wormix.weapons.ammo", "HideableGuardingBot")
_GUARDIAN_INVISIBLE = ("ru.pragmatix.wormix.weapons.ammo", "InvisibleGuardingBot")


def _guardian_unpack_swf(data: bytes) -> tuple[bytes, bytes]:
    signature = data[:3]
    if signature == b"CWS":
        raw = b"FWS" + data[3:8] + zlib.decompress(data[8:])
    elif signature == b"FWS":
        raw = data
    else:
        raise ValueError("Only CWS and FWS SWFs are supported")
    if len(raw) < 8 or len(raw) != struct.unpack_from("<I", raw, 4)[0]:
        raise ValueError("Malformed SWF length")
    return raw, signature


def _guardian_make_tag(kind: int, payload: bytes) -> bytes:
    if len(payload) < 63:
        return struct.pack("<H", (kind << 6) | len(payload)) + payload
    return struct.pack("<HI", (kind << 6) | 63, len(payload)) + payload


def _guardian_qname(pool, namespace: str, name: str) -> int:
    return pool.mnidx(namespace, name)


def patch_cloaked_guardian(source: bytes, compression: str = "keep") -> tuple[bytes, dict]:
    """Patch enemy HideableGuardingBot visibility, preserving all other code."""
    engine = _import_engine(_V5_SOURCE, "cloaked_guardian_patch_engine")
    raw, signature = _guardian_unpack_swf(source)
    entries = list(engine.tag_entries(raw))
    candidates = []

    for tag_index, (start, data_start, end, kind) in enumerate(entries):
        if kind != 82:
            continue
        tag = raw[data_start:end]
        abc_start = tag.find(b"\x00", 4)
        if abc_start < 0:
            continue
        abc_start += 1
        prefix = tag[:abc_start]
        try:
            abc = engine.ABC(tag[abc_start:])
        except Exception:
            continue
        if _GUARDIAN_HIDEABLE in abc.instances and _GUARDIAN_INVISIBLE in abc.instances:
            candidates.append((tag_index, start, data_start, end, prefix, abc))

    if len(candidates) != 1:
        raise ValueError(
            "Expected exactly one game DoABC containing HideableGuardingBot "
            f"and InvisibleGuardingBot; found {len(candidates)}"
        )

    tag_index, tag_start, data_start, tag_end, doabc_prefix, abc = candidates[0]
    pool = abc.pool
    q = {
        "singletons": _guardian_qname(pool, "ru.pragmatix.wormix.controller", "Singletons"),
        "services": _guardian_qname(pool, "", "_-t"),
        "game_master": _guardian_qname(pool, "", "gameMaster"),
        "get_player_team": _guardian_qname(
            pool, "ru.pragmatix.wormix.game:IGameMaster", "getPlayerTeam"
        ),
        "get_team_id": _guardian_qname(pool, "", "getTeamId"),
        "owner": _guardian_qname(pool, "", "owner"),
        "squad": _guardian_qname(pool, "ru.pragmatix.wormix.objects:IUnit", "squad"),
        "active_squad": _guardian_qname(
            pool, "ru.pragmatix.wormix.game:IGameMaster", "activeSquad"
        ),
    }

    body = abc.body(_GUARDIAN_HIDEABLE, "onSOT")
    code = body["code"]

    guard = engine.Asm()
    guard.op("getlocal0")
    guard.op("pushscope")
    guard.op("getlex", q["singletons"])
    guard.op("getproperty", q["services"])
    guard.op("getproperty", q["game_master"])
    guard.op("callproperty", q["get_player_team"], 0)
    guard.op("callproperty", q["get_team_id"], 0)
    guard.op("getlex", q["owner"])
    guard.op("getproperty", q["squad"])
    guard.op("callproperty", q["get_team_id"], 0)
    guard.b.append(0xAB)  # equals
    guard.op("iffalse", "enemy")

    branch_opcode_pos = len(guard.b) - 4
    branch_prefix = bytes(guard.b[: branch_opcode_pos + 1])

    # Idempotency: recognize our exact guard and verify its branch target.
    if code.startswith(branch_prefix):
        delta = int.from_bytes(
            code[branch_opcode_pos + 1 : branch_opcode_pos + 4],
            "little",
            signed=True,
        )
        branch_target = branch_opcode_pos + 4 + delta
        if branch_target == len(code) - 1 and code[-1] == 0x47:
            return source, {
                "status": "already-patched",
                "target_class": "HideableGuardingBot",
                "target_method": "onSOT",
                "runtime_tested": False,
            }
        raise ValueError(
            "A partial or unknown Cloaked Guardian guard is present; "
            "refusing to stack another patch"
        )

    # The original method starts by comparing the active squad with the
    # owner's squad. Fingerprint that exact semantic prefix before editing.
    original_prefix = (
        b"\xD0\x30"
        + bytes([0x60]) + engine.u30(q["singletons"])
        + bytes([0x66]) + engine.u30(q["services"])
        + bytes([0x66]) + engine.u30(q["game_master"])
        + bytes([0x66]) + engine.u30(q["active_squad"])
        + bytes([0x46]) + engine.u30(q["get_team_id"]) + b"\x00"
        + bytes([0x60]) + engine.u30(q["owner"])
        + bytes([0x66]) + engine.u30(q["squad"])
        + bytes([0x46]) + engine.u30(q["get_team_id"]) + b"\x00\xAB"
    )
    if not code.startswith(original_prefix) or not code.endswith(b"\x47"):
        raise ValueError(
            "HideableGuardingBot.onSOT does not match a recognized stock "
            "layout; refusing to patch"
        )

    # Exception-table offsets would need relocation. Fail closed if a future
    # build adds any.
    reader = engine.Reader(abc.b, body["start"])
    for _ in range(5):
        reader.u30()
    reader.sl(reader.u30())
    if reader.u30() != 0:
        raise ValueError("onSOT has exception handlers; refusing unsafe patch")

    # Enemy owner: return before hidden/timer logic. Local owner: continue
    # through the original onSOT body unchanged.
    guard.b.extend(code[2:])
    guard.label("enemy")
    guard.op("returnvoid")
    new_code = guard.bytes()

    abc.setbody(
        _GUARDIAN_HIDEABLE,
        "onSOT",
        new_code,
        body["locals"],
        body["maxstack"],
    )
    new_abc = abc.output()

    # Reparse and prove that exactly one method body changed.
    verified = engine.ABC(new_abc)
    verified_body = verified.body(_GUARDIAN_HIDEABLE, "onSOT")
    if verified_body["code"] != new_code:
        raise AssertionError("Patched onSOT did not survive ABC serialization")
    if len(verified.bodies) != len(abc.bodies):
        raise AssertionError("AVM2 method-body count changed")
    for method_id, old_body in abc.bodies.items():
        expected = new_code if method_id == body["method"] else old_body["code"]
        if verified.bodies[method_id]["code"] != expected:
            raise AssertionError(f"Unexpected method changed: {method_id}")

    new_payload = doabc_prefix + new_abc
    new_tag = _guardian_make_tag(82, new_payload)
    rewritten = bytearray(raw)
    rewritten[tag_start:tag_end] = new_tag
    rewritten[4:8] = struct.pack("<I", len(rewritten))

    # Prove tag count is stable and every tag except the target DoABC is
    # byte-identical.
    after_entries = list(engine.tag_entries(bytes(rewritten)))
    if len(after_entries) != len(entries):
        raise AssertionError("SWF tag count changed")
    for index, (before, after) in enumerate(zip(entries, after_entries)):
        before_start, _, before_end, before_kind = before
        after_start, _, after_end, after_kind = after
        if index == tag_index:
            if before_kind != 82 or after_kind != 82:
                raise AssertionError("Target DoABC tag changed type")
        elif (
            before_kind != after_kind
            or raw[before_start:before_end] != rewritten[after_start:after_end]
        ):
            raise AssertionError(f"Unrelated SWF tag {index} changed")

    output_format = signature.decode("ascii").lower() if compression == "keep" else compression
    if output_format == "cws":
        result = b"CWS" + rewritten[3:8] + zlib.compress(rewritten[8:], 9)
    elif output_format == "fws":
        result = bytes(rewritten)
    else:
        raise ValueError("Unsupported compression: " + output_format)

    roundtrip, _ = _guardian_unpack_swf(result)
    if roundtrip != bytes(rewritten):
        raise AssertionError("SWF compression round-trip failed")

    return result, {
        "status": "static-pass",
        "target_class": "HideableGuardingBot",
        "target_method": "onSOT",
        "modified_method_count": 1,
        "modified_method_id": body["method"],
        "enemy_guardian": "skips hide/timer logic; original clip alpha is left unchanged",
        "local_guardian": "original onSOT logic executes unchanged",
        "network_or_gameplay_state_modified": False,
        "all_other_method_bodies_preserved": True,
        "all_other_swf_tags_preserved": True,
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "output_sha256": hashlib.sha256(result).hexdigest(),
        "source_bytes": len(source),
        "output_bytes": len(result),
        "runtime_tested": False,
    }


def patch_all(source: bytes, *, compatible_variant=False, login_bin=None, compression='keep'):
    size, hashes = _inspect(source)
    profile = None
    for name, spec in _BASES.items():
        if size == spec['method_count'] and all(hashes[k]==v for k,v in spec['control'].items()):
            profile = name
            break
    if profile is None:
        raise ValueError('Unknown original game build or altered girder/frame methods. No output written.')
    baseline = _BASES[profile]
    if _sha(source)!=baseline['sha256'] and not compatible_variant:
        raise ValueError('This is a modified ' + profile + ' SWF; add --compatible-variant only if other changes are unrelated.')
    if b'__continuousGirderLastTick' in source:
        raise ValueError('Smooth-girder patch already appears present. Supply the original SWF.')
    print('Input profile:', profile, '(AVM2 methods:',size,')')
    # Stage 0: wardrobe previews can create hats and artifacts with battle-only buff listeners.
    current,wardrobe_report=patch_wardrobe_scene_guards(source)
    print('PASS: wardrobe hat/artifact/timed buff null-scene guards')
    # Stage 1: 103.5 degrees/s smooth-arrow rotation; Shift = 18 degrees/s.
    v5src=_replace_fingerprints(_V5_SOURCE,_V5_BASE,baseline['control'])
    current=_run_stage(v5src,'build',current)
    n,stagehash=_inspect(current)
    if n!=size:raise ValueError('Method count changed after smooth-girder stage')
    print('PASS: smooth girder')
    # Stage 2: A/D invokes original 30 or 22.5 degree steps once per press.
    v7src=_replace_fingerprints(_V7_SOURCE,_V7_EXPECTED,stagehash)
    v7src=v7src.replace('assert len(patched.bodies)==len(abc.bodies)==48631',
                            'assert len(patched.bodies)==len(abc.bodies)')
    current=_run_stage(v7src,'build_v7',current)
    n,stagehash=_inspect(current)
    if n!=size:raise ValueError('Method count changed after A/D stage')
    print('PASS: original fixed-step A/D')
    # Stage 3: top-row 0 generates an immediate CS_CHARGE / CS_RELEASE pair.
    v8src=_replace_fingerprints(_V8_SOURCE,_V8_EXPECTED,stagehash)
    v8src=v8src.replace('assert len(patched.bodies)==len(abc.bodies)==48631',
                            'assert len(patched.bodies)==len(abc.bodies)')
    current=_run_stage(v8src,'build_v8',current)
    n,_=_inspect(current)
    if n!=size:raise ValueError('Method count changed after instant-fire stage')
    print('PASS: instant fire on top-row 0')
    # Stage 4: native read-only opponent arsenal on O in a second DoABC block.
    opponent=_import_engine(_OPPONENT_SOURCE,'arena_opponent_arsenal')
    current,overlay_report=opponent.add_opponent_view_v8(current,'keep')
    print('PASS: O opponent arsenal and shared skin-texture safety fix')
    # Stage 5: Q is read-only for the LOCAL arsenal on opponent turns. On our
    # own turn Q falls through to the game's native selectable weapon menu.
    current,q_report=patch_self_arsenal_q(current,'keep',engine=opponent)
    print('PASS: Q self-arsenal preview off-turn; native Q selection on-turn')
    # Stage 6: P toggles a small, read-only opponent HP move-order panel.
    current,p_report=patch_opponent_turn_order_p(current,'keep',engine=opponent)
    print('PASS: P opponent HP turn order, next-actor prediction and fainted removal')
    # Stage 7: the native bag screen must never select a weapon or pause timers
    # when a read-only O/Q overlay is attached during PvP turn transitions.
    current,bag_report=patch_readonly_bag_lifecycle(current,'keep',engine=opponent)
    print('PASS: O/Q read-only lifecycle guard for PvP turn switches')
    # Stage 8: opponent-only Cloaked Guardian visibility.
    current,guardian_report=patch_cloaked_guardian(current,'keep')
    print('PASS: opponent-only Cloaked Guardian visibility')
    # Optional captured-login injection, entirely separate from input actions.
    if login_bin is not None:
        current,login_report=opponent.patch_swf(current,login_bin,'keep')
        print('PASS: optional login injection; resulting SWF contains private authentication bytes')
    else:
        login_report=None
    if compression == 'keep': compression=source[:3].decode('ascii').lower()
    if compression != current[:3].decode('ascii').lower():
        import zlib,struct
        raw,_=opponent.unpack_swf(current)
        if compression=='fws':current=bytes(raw)
        elif compression=='cws':current=b'CWS'+raw[3:8]+zlib.compress(raw[8:],9)
        else:raise ValueError('Unsupported compression: '+compression)
    # Final read-back: verify native O overlay, original SWF resources and counts.
    raw,_=opponent.unpack_swf(current)
    tags=list(opponent.swf_tag_records(raw))
    game=[]
    for kind,start,ds,end in tags:
        if kind==82:
            prefix,body=opponent.doabc_parts(raw[ds:end])
            a=opponent.ABC(body)
            if opponent.method_in_class(a,
                'ru.pragmatix.wormix.controls.system::KeyboardControlSystem',
                'keyDownHandler',False) is not None:
                game.append(a)
    if len(game)!=1 or len(game[0].bodies)!=size:
        raise ValueError('Final game DoABC validation failed')
    if not opponent._already_visual_overlay(current):
        raise ValueError('Opponent arsenal missing from output')
    # Other than the DoABC tags, every resource is preserved byte-identically.
    originalraw,_=opponent.unpack_swf(source)
    orig_other=[bytes(originalraw[s:e]) for k,s,d,e in opponent.swf_tag_records(originalraw) if k!=82]
    out_other=[bytes(raw[s:e]) for k,s,d,e in opponent.swf_tag_records(raw) if k!=82]
    if orig_other!=out_other:
        raise ValueError('An unrelated SWF tag changed')
    return current, {'status':'static-pass','profile':profile,'original_methods':size,
        'source_sha256':_sha(source),'output_sha256':_sha(current),
        'output_bytes':len(current), 'smooth_speed_deg_s':103.5,
        'shift_speed_deg_s':18,'A_D_degrees':'30 or 22.5 per original girder property',
        'O':'read-only opponent arsenal', 'Q':'self arsenal read-only on opponent move / native selectable on own move',
        'P':'original scheduler prediction, hypothetical faint toggle, golden next-opponent arrow',
        'guardian_visibility':guardian_report,
        '0':'instant charge and release',
        'login_bin_applied':login_bin is not None,
        'other_swf_tags_preserved':True,'runtime_tested':False,
        'overlay':overlay_report, 'self_arsenal':q_report, 'turn_order_p':p_report,
        'bag_transition_fix':bag_report, 'wardrobe':wardrobe_report}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input',type=Path,help='Original recovered wormix-mobile.swf')
    p.add_argument('output',type=Path,help='New combined game SWF')
    p.add_argument('--compatible-variant',action='store_true',help='Allow unrelated changes when original control method fingerprints still match')
    p.add_argument('--wardrobe-only',action='store_true',help='Fix wardrobe #1009 in existing launcher-patched or original SWFs without applying control or overlay patches')
    p.add_argument('--arsenal-q-only',action='store_true',help='Upgrade Q to use the captured local PvP profile, preserving existing O/P/wardrobe/launcher patches')
    p.add_argument('--turn-order-p-only',action='store_true',help='Add or upgrade P v3: exact game turn order, tap-to-simulate faint, and gold next-opponent arrow on an O/Q-patched SWF')
    p.add_argument('--arsenal-transition-only',action='store_true',help='Fix O/Q read-only bag opening during PvP turn transitions, preserving other patches')
    p.add_argument('--guardian-only',action='store_true',help='Apply opponent-only Cloaked Guardian visibility, preserving all other patches')
    p.add_argument('--upgrade-existing',action='store_true',help='Apply all incremental upgrades to a previously combined O/Q-patched SWF (wardrobe, Q, P, transition, Guardian)')
    p.add_argument('--login-bin',type=Path,help='Optional private framed MobileLogin packet; embeds captured authentication credentials')
    p.add_argument('--compression',choices=['keep','cws','fws'],default='keep')
    p.add_argument('--report',type=Path,help='Write JSON with hashes and patch outcomes, not credentials')
    args=p.parse_args(argv)
    if args.input.resolve()==args.output.resolve():p.error('Input and output must differ')
    try:
        source=args.input.read_bytes()
        packet=args.login_bin.read_bytes() if args.login_bin else None
        if args.upgrade_existing:
            args.wardrobe_only=args.arsenal_q_only=args.turn_order_p_only=args.arsenal_transition_only=args.guardian_only=True
        if args.wardrobe_only or args.arsenal_q_only or args.turn_order_p_only or args.arsenal_transition_only or args.guardian_only:
            if packet is not None:
                raise ValueError('--login-bin cannot be used with incremental-only flags')
            result=source
            report={'status':'static-pass'}
            if args.wardrobe_only:
                result,report=patch_wardrobe_scene_guards(result,compression='keep')
            if args.arsenal_q_only:
                result,qreport=patch_self_arsenal_q(result,compression='keep')
                report={'status':'static-pass','arsenal_q':qreport,
                        'wardrobe':report if args.wardrobe_only else None}
            if args.turn_order_p_only:
                result,preport=patch_opponent_turn_order_p(result,compression='keep')
                report={'status':'static-pass','turn_order_p':preport,
                        'previous':report if (args.wardrobe_only or args.arsenal_q_only) else None}
            if args.arsenal_transition_only:
                result,bagreport=patch_readonly_bag_lifecycle(result,compression='keep')
                report={'status':'static-pass','bag_transition_fix':bagreport,
                        'previous':report if (args.wardrobe_only or args.arsenal_q_only or args.turn_order_p_only) else None}
            if args.guardian_only:
                result,greport=patch_cloaked_guardian(result,compression='keep')
                report={'status':'static-pass','guardian_visibility':greport,
                        'previous':report if (args.wardrobe_only or args.arsenal_q_only or args.turn_order_p_only or args.arsenal_transition_only) else None}
            if args.compression != 'keep':
                import zlib,struct
                raw=result if result[:3]==b'FWS' else b'FWS'+result[3:8]+zlib.decompress(result[8:])
                if args.compression=='cws':result=b'CWS'+raw[3:8]+zlib.compress(raw[8:],9)
                else:result=raw
            report['output_sha256']=_sha(result)
        else:
            result,report=patch_all(source,compatible_variant=args.compatible_variant,
                                    login_bin=packet,compression=args.compression)
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_bytes(result)
        if args.report:
            args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
        print('PASS: wrote',args.output,'('+str(len(result))+' bytes)')
        print('SHA-256:',report['output_sha256'])
        print('AIR/multiplayer execution not tested for this source build.')
        if packet:print('CAUTION: output contains captured login/authentication data. Keep private.')
        return 0
    except (ValueError,LookupError,IndexError,AssertionError,KeyError,TypeError,UnicodeError,OSError) as exc:
        print('ERROR:',exc,file=sys.stderr)
        return 1

if __name__=='__main__':raise SystemExit(main())
