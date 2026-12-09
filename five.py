from pathlib import Path
from zlib import crc32
import lzma
import tarfile
import struct

def stored(n):
    return b'\0' + pack('HH', n, n ^ 65535)

def matches(pairs):
    """One final fixed-Huffman block, entirely LZ77 backward copies."""
    bits = []
    def put(x, n):
        bits.extend((x >> i) & 1 for i in range(n))
    def huff(x, n):
        bits.extend((x >> i) & 1 for i in reversed(range(n)))
    def slot(x, base, widths):
        k = max(i for i,b in enumerate(base) if b <= x)
        return k, x-base[k], widths[k]
    put(3, 3)
    for length, distance in pairs:
        k,e,w = slot(length, list(range(3,11))+[11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258],
                     [0]*8+[1]*4+[2]*4+[3]*4+[4]*4+[5]*4+[0])
        s = 257+k
        huff(s-256,7) if s<280 else huff(192+s-280,8)
        put(e,w)
        widths = [0]*4+[v for v in range(1,14) for _ in (0,1)]
        base = [1]
        for w in widths[:-1]:
            base.append(base[-1]+(1<<w))
        k,e,w = slot(distance,base,widths)
        huff(k,5)
        put(e,w)
    huff(0,7)
    return sum(b<<i for i,b in enumerate(bits)).to_bytes((len(bits)+7)//8,'little')

def pack(fmt, *args):
    return struct.pack('<'+fmt, *args)

N = 2048
NAME = b'relay.rar.gz'
G = pack('BBBBIBBH',31,139,8,12,0,0,255,N+4)+b'QR'+pack('H',N)
# RFC 1952: FNAME follows the entire FEXTRA field (including template T).
RAR_NAME = b'relay.rar\0'
HZ = 34+len(NAME)
FZ = 68+len(NAME)
MASK = (1<<32)-1

def vi(v):
    for i in range(8):
        if v < 1<<(7+7*i):
            return bytes([(256-(256>>i)) | (v>>(8*i))]) + (v % (1<<(8*i))).to_bytes(i,'little')
    return b'\xff'+pack('Q',v)

def rar_block(kind,flags,data):
    h=pack('BHH',kind,flags,7+len(data))+data
    return pack('H',crc32(h)&65535)+h

def wrappers(zsize, c7, cs):
    """Each stage is prefix + exact ZIP bytes + suffix."""
    name=b'relay.zip'
    ti=tarfile.TarInfo(name.decode())
    ti.size=zsize
    tarhead=ti.tobuf(format=tarfile.USTAR_FORMAT)
    pad=(-zsize)%512+1024
    # Single Zstd frame: one raw block and a final RLE block of tar padding.
    ts=512+zsize+pad
    sp=b'\x28\xb5\x2f\xfd\xa0'+pack('I',ts)+((512+zsize)<<3).to_bytes(3,'little')+tarhead
    sq=((pad<<3)|3).to_bytes(3,'little')+b'\0'
    ssize=len(sp)+zsize+len(sq)
    # Native LZMA2 compressed first chunk; then a raw continuation chunk.
    filt=[{'id':lzma.FILTER_LZMA2,'dict_size':65536}]
    enc=lzma.compress(sp,format=lzma.FORMAT_RAW,filters=filt)
    assert enc[0]>=0x80 and enc[-1]==0
    lp=enc[:-1]+b'\x02'+(zsize+len(sq)-1).to_bytes(2,'big')
    lq=sq+b'\0'
    packed=len(lp)+zsize+len(lq)
    names=b'\0'+('relay.tar.zst\0').encode('utf-16le')
    h=(bytes.fromhex('01 04 06 00 01 09')+vi(packed)+bytes.fromhex('00 07 0b 01 00 01 21 21 01 08 0c')
       +vi(ssize)+bytes.fromhex('0a 01')+pack('I',cs)+bytes.fromhex('00 00 05 01 11')+vi(len(names))+names+b'\0\0')
    sh=pack('QQI',packed,len(h),crc32(h))
    ap=bytes.fromhex('377abcaf271c0004')+pack('I',crc32(sh))+sh+lp
    aq=lq+h
    asize=len(ap)+zsize+len(aq)
    rn=b'relay.7z'
    rf=pack('IIBIIBBHI',asize,asize,3,c7,0x210000,20,0x30,len(rn),0o100644)+rn
    rp=b'Rar!\x1a\x07\0'+rar_block(0x73,0,bytes(6))+rar_block(0x74,0x8000,rf)
    rq=rar_block(0x7b,0x4000,b'')
    return [(sp,sq),(ap,aq),(rp+ap,aq+rq)]

def copies(parts):
    pos=N
    ops=[]
    for off,n in parts:
        while n:
            k=min(258,n)
            if n-k in (1,2): k-=3-(n-k)
            assert k>=3
            ops.append((k,pos-off))
            pos+=k; off+=k; n-=k
    return matches(ops)

def build(x):
    cg,cr,c7,cs=[(x>>(32*i))&MASK for i in range(4)]
    # Fixed, nonoverlapping template slots. Iteration is over tiny lengths
    # only, never over archive contents or CRC values.
    a=b=b' '*24
    for _ in range(24):
        da=5+len(G)+N+len(a)
        zs=HZ+N+da+FZ
        (sp,sq),(ap,aq),(p,q)=wrappers(zs,c7,cs)
        aa=copies([(0,len(RAR_NAME)+5+len(p)+HZ),(0,N),(1024,len(b)+8)])
        bb=copies([(768,5+len(G)),(0,N),(1280,len(a)+FZ+len(q))])
        if (a,b)==(aa,bb):break
        a,b=aa,bb
    else:raise RuntimeError('layout did not stabilize')
    rs=len(p)+zs+len(q)
    gs=len(G)+N+len(RAR_NAME)+5+len(p)+HZ+N+len(b)+8
    fields=(20,0,8,0,33,cg,da,gs)
    H=pack('I5H3I2H',0x04034b50,*fields,len(NAME),N+4)+NAME+pack('HH',0x5152,N)
    C=pack('I6H3I5H2I',0x02014b50,20,*fields,len(NAME),0,0,0,0,0,0)+NAME
    F=C+pack('I4H2IH',0x06054b50,0,0,1,1,len(C),HZ+N+da,0)
    E=pack('II',cr,rs)
    A=stored(len(G)+N)+G
    B=RAR_NAME+stored(len(p)+HZ+N)+p+H
    T=bytearray(N)
    for off,v,end in [(0,B,768),(768,A,1024),(1024,b+E,1280),(1280,a+F+q,N-4),(N-4,pack('I',x>>128),N)]:
        assert off+len(v)<=end
        T[off:off+len(v)]=v
    z=H+T+A+T+a+F
    g=G+T+B+T+b+E
    assert len(z)==zs and len(g)==gs
    return z,g,p+z+q,ap+z+aq,sp+z+sq

def residual(x):
    return (x & ((1<<128)-1)) ^ sum(crc32(v)<<(32*i) for i,v in enumerate(build(x)[1:]))

def solve():
    c=residual(0)
    basis={}
    for i in range(160):
        m=1<<i
        v=residual(m)^c
        while v:
            k=v.bit_length()-1
            if k not in basis:
                basis[k]=(v,m)
                break
            q,r=basis[k]; v^=q; m^=r
    m=0
    while c:
        v,r=basis[c.bit_length()-1]; c^=v; m^=r
    assert residual(m)==0
    return m

if __name__=='__main__':
    stages=build(solve())
    Path(__file__).with_name('relay.zip').write_bytes(stages[0])
    print('ZIP, gzip, RAR, 7z, tar.zst:',*(len(v) for v in stages))
