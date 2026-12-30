// Modèle du dragon : formats du jeu (skn, skl, anm compressé) vers three.js. X est inversé, comme dans les GLB.
import * as THREE from 'three'
const buf=async u=>new DataView(await (await fetch(u)).arrayBuffer())
export async function loadDragon(files){
 const [k,l]=await Promise.all([buf('/cache/'+files.mesh),buf('/cache/'+files.bones)])
 let o=4;const major=k.getUint16(o,true);o+=4;const ns=k.getUint32(o,true);o+=4+ns*80;let vs=52;if(major>=4)o+=4
 const ic=k.getUint32(o,true),vc=k.getUint32(o+4,true);o+=8;if(major>=4){vs=k.getUint32(o,true);o+=8+40}
 const idx=[];for(let i=0;i<ic;i+=3){const g=j=>k.getUint16(o+(i+j)*2,true);idx.push(g(0),g(2),g(1))}o+=ic*2
 // Squelette
 const jc=l.getUint16(14,true),inf=l.getUint32(16,true),jo=l.getInt32(20,true),io=l.getInt32(28,true)
 const bones=[],par=[],hash=new Map()
 for(let i=0;i<jc;i++){const p=jo+i*100,f=n=>l.getFloat32(p+n,true);const b=new THREE.Bone();par.push(l.getInt16(p+4,true));hash.set(l.getUint32(p+8,true),i)
  b.position.set(-f(16),f(20),f(24));b.scale.set(f(28),f(32),f(36));b.quaternion.set(f(40),-f(44),-f(48),f(52));b.name='j'+i;bones.push(b)}
 const root=new THREE.Group();par.forEach((p,i)=>(p<0?root:bones[p]).add(bones[i]));root.updateMatrixWorld(true)
 const map=[];for(let i=0;i<inf;i++)map.push(l.getUint16(io+i*2,true))
 const pos=[],nor=[],uv=[],si=[],sw=[]
 for(let i=0;i<vc;i++){const p=o+i*vs,f=n=>k.getFloat32(p+n,true);pos.push(-f(0),f(4),f(8));for(let j=0;j<4;j++){si.push(map[k.getUint8(p+12+j)]??0);sw.push(f(16+j*4))}nor.push(-f(32),f(36),f(40));uv.push(f(44),f(48))}
 const g=new THREE.BufferGeometry();g.setIndex(idx);const A=(n,a,s)=>g.setAttribute(n,new THREE.Float32BufferAttribute(a,s));A('position',pos,3);A('normal',nor,3);A('uv',uv,2);g.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(si,4));A('skinWeight',sw,4)
 const tex=await new THREE.TextureLoader().loadAsync('/cache/'+files.texture);tex.flipY=false;tex.colorSpace=THREE.SRGBColorSpace
 const mesh=new THREE.SkinnedMesh(g,new THREE.MeshLambertMaterial({map:tex,side:THREE.DoubleSide}));mesh.frustumCulled=false;root.add(mesh);mesh.bind(new THREE.Skeleton(bones),new THREE.Matrix4())
 const clips={}
 for(const n of ['attack','idle']){const d=await buf('/cache/'+files[n]);const F=n=>d.getFloat32(n,true),I=n=>d.getInt32(n,true)
  const J=I(24),N=I(28),dur=F(36),tm=[F(68),F(72),F(76)],tM=[F(80),F(84),F(88)],sm=[F(92),F(96),F(100)],sM=[F(104),F(108),F(112)],fo=I(116)+12,ho=I(124)+12
  const tr={};for(let i=0;i<N;i++){const p=fo+i*10,t=d.getUint16(p,true)/65535*dur,x=d.getUint16(p+2,true),j=x&0x3fff,ty=x>>14,a=d.getUint16(p+4,true),b=d.getUint16(p+6,true),c=d.getUint16(p+8,true);let v
   if(ty===0){const bits=BigInt(a)|BigInt(b)<<16n|BigInt(c)<<32n;const m=Number(bits>>45n&3n),q=s=>Number(bits>>s&0x7fffn)/32767*Math.SQRT2-Math.SQRT1_2;const A=q(30n),B=q(15n),C=q(0n),D=Math.sqrt(Math.max(0,1-A*A-B*B-C*C));const w=[A,B,C];w.splice(m,0,D);v=[w[0],-w[1],-w[2],w[3]]}
   else{const mn=ty===1?tm:sm,mx=ty===1?tM:sM;v=[a,b,c].map((y,i)=>mn[i]+y/65535*(mx[i]-mn[i]));if(ty===1)v[0]=-v[0]}
   const key=j+'_'+ty;(tr[key]??=[]).push([t,v])}
  const tracks=[];for(const key in tr){const[j,ty]=key.split('_').map(Number);const bi=hash.get(d.getUint32(ho+j*4,true));if(bi===undefined)continue;const ks=tr[key].sort((x,y)=>x[0]-y[0]).filter((x,i,a)=>!i||x[0]>a[i-1][0])
   if(ty===0){for(let i=1;i<ks.length;i++){const p=ks[i-1][1],c=ks[i][1];if(p.reduce((s,x,i)=>s+x*c[i],0)<0)ks[i][1]=c.map(x=>-x)}}
   const T=ty===0?THREE.QuaternionKeyframeTrack:THREE.VectorKeyframeTrack;tracks.push(new T(`j${bi}.${['quaternion','position','scale'][ty]}`,ks.map(x=>x[0]),ks.flatMap(x=>x[1])))}
  clips[n]=new THREE.AnimationClip(n,dur,tracks)}
 return{root,clips}
}

/** Pièces d'un modèle du jeu (.skn) dans sa pose de repos, X inversé. */
export function readSkin(buffer){
 const k=new DataView(buffer),major=k.getUint16(4,true);let o=8;const n=k.getUint32(o,true);o+=4;const parts=[]
 for(let i=0;i<n;i++,o+=80){let name='';for(let j=0;j<64;j++){const c=k.getUint8(o+j);if(!c)break;name+=String.fromCharCode(c)}parts.push({name:name.toLowerCase(),start:k.getUint32(o+72,true),count:k.getUint32(o+76,true)})}
 if(major>=4)o+=4
 const ic=k.getUint32(o,true),vc=k.getUint32(o+4,true);o+=8;let vs=52;if(major>=4){vs=k.getUint32(o,true);o+=48}
 const at=o,vo=o+ic*2,pos=[],nor=[],uv=[]
 for(let i=0;i<vc;i++){const f=n=>k.getFloat32(vo+i*vs+n,true);pos.push(-f(0),f(4),f(8));nor.push(-f(32),f(36),f(40));uv.push(f(44),f(48))}
 const A=(a,s)=>new THREE.Float32BufferAttribute(a,s),P=A(pos,3),N=A(nor,3),U=A(uv,2)
 return parts.map(({name,start,count})=>{const g=new THREE.BufferGeometry(),idx=[];for(let i=start;i<start+count;i+=3){const v=j=>k.getUint16(at+(i+j)*2,true);idx.push(v(0),v(2),v(1))}
  g.setIndex(idx);g.setAttribute('position',P);g.setAttribute('normal',N);g.setAttribute('uv',U);return{name,geometry:g}})
}
