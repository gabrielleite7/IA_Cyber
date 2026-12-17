/**
 * VENOM symbiote orb — a procedural, audio-reactive organic sphere (Three.js/WebGL).
 *
 * A glossy black icosphere displaced by 3D simplex noise into a living, tentacled
 * surface, with a fresnel rim whose colour and intensity follow the orb state
 * (idle/listen/thinking/speaking/success/error). It consumes the SAME parameter
 * vector as the existing 2D orb (see ./orbStates.ts), so it drops into the HUD's
 * state machine without changing it.
 *
 * No external assets (HDR/env maps): reflections are faked with a fresnel +
 * procedural specular so it runs offline on Kali.
 */
import * as THREE from 'three';

import { ORB_PARAMS, type OrbState, PARAM_INDEX } from './orbStates';

const VERT = /* glsl */ `
uniform float uTime;
uniform float uAudio;      // 0..1 live audio level
uniform float uMorph;      // how far the surface unfolds
uniform float uPulse;      // breathing speed
uniform float uGlitch;     // error-state distortion
varying vec3 vNormalW;
varying vec3 vPos;
varying float vDisp;

// --- Ashima 3D simplex noise (public domain) ---
vec4 permute(vec4 x){return mod(((x*34.0)+1.0)*x,289.0);}
vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}
float snoise(vec3 v){
  const vec2 C=vec2(1.0/6.0,1.0/3.0); const vec4 D=vec4(0.0,0.5,1.0,2.0);
  vec3 i=floor(v+dot(v,C.yyy)); vec3 x0=v-i+dot(i,C.xxx);
  vec3 g=step(x0.yzx,x0.xyz); vec3 l=1.0-g; vec3 i1=min(g.xyz,l.zxy); vec3 i2=max(g.xyz,l.zxy);
  vec3 x1=x0-i1+C.xxx; vec3 x2=x0-i2+C.yyy; vec3 x3=x0-D.yyy;
  i=mod(i,289.0);
  vec4 p=permute(permute(permute(i.z+vec4(0.0,i1.z,i2.z,1.0))+i.y+vec4(0.0,i1.y,i2.y,1.0))+i.x+vec4(0.0,i1.x,i2.x,1.0));
  float n_=1.0/7.0; vec3 ns=n_*D.wyz-D.xzx;
  vec4 j=p-49.0*floor(p*ns.z*ns.z);
  vec4 x_=floor(j*ns.z); vec4 y_=floor(j-7.0*x_);
  vec4 x=x_*ns.x+ns.yyyy; vec4 y=y_*ns.x+ns.yyyy; vec4 h=1.0-abs(x)-abs(y);
  vec4 b0=vec4(x.xy,y.xy); vec4 b1=vec4(x.zw,y.zw);
  vec4 s0=floor(b0)*2.0+1.0; vec4 s1=floor(b1)*2.0+1.0; vec4 sh=-step(h,vec4(0.0));
  vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy; vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
  vec3 p0=vec3(a0.xy,h.x); vec3 p1=vec3(a0.zw,h.y); vec3 p2=vec3(a1.xy,h.z); vec3 p3=vec3(a1.zw,h.w);
  vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));
  p0*=norm.x;p1*=norm.y;p2*=norm.z;p3*=norm.w;
  vec4 m=max(0.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.0); m=m*m;
  return 42.0*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));
}

// Position-dependent displacement (constants that don't vary over the surface
// are added in main; they cancel out when we build the normal by differences).
float dispAt(vec3 P){
  float t = uTime * (0.3 + uPulse * 0.5);
  float base = snoise(P * 1.6 + vec3(0.0, t, 0.0));
  float ridge = pow(abs(snoise(P * 3.2 - vec3(t * 0.7))), 1.5);
  float tentacle = smoothstep(0.55, 1.0, ridge) * (0.35 + 0.65 * uMorph);
  float glitch = uGlitch * 0.25 * snoise(P * 8.0 + uTime * 9.0);
  return base * (0.12 + 0.10 * uMorph) + tentacle + glitch;
}
void main(){
  vec3 n = normalize(normal);
  float breathe = 0.04 * sin(uTime * (1.0 + uPulse * 3.0)) + uAudio * 0.35;
  // Analytic displaced normal: displace three nearby points along the surface
  // and take their cross product -> smooth, liquid normals that follow the bumps.
  vec3 t1 = normalize(cross(n, abs(n.y) < 0.99 ? vec3(0.0,1.0,0.0) : vec3(1.0,0.0,0.0)));
  vec3 t2 = cross(n, t1);
  float e = 0.02;
  vec3 A = position + n * (dispAt(position) + breathe);
  vec3 B = (position + t1*e) + n * (dispAt(position + t1*e) + breathe);
  vec3 C = (position + t2*e) + n * (dispAt(position + t2*e) + breathe);
  vec3 nd = normalize(cross(B - A, C - A));
  if (dot(nd, n) < 0.0) nd = -nd;
  vDisp = dispAt(position) + breathe;
  vec4 world = modelMatrix * vec4(A, 1.0);
  vPos = world.xyz;
  vNormalW = normalize(mat3(modelMatrix) * nd);
  gl_Position = projectionMatrix * viewMatrix * world;
}
`;

const FRAG = /* glsl */ `
precision highp float;
uniform float uTime;
uniform vec3  uRim;     // rim colour (state)
uniform float uBright;  // rim intensity
uniform float uCore;    // inner glow
varying vec3 vNormalW;
varying vec3 vPos;
varying float vDisp;

void main(){
  vec3 N = normalize(vNormalW);   // smooth analytic displaced normal from VERT
  vec3 V = normalize(cameraPosition - vPos);
  float fres = pow(1.0 - clamp(dot(N, V), 0.0, 1.0), 2.4);
  // Glossy black base with a faint directional specular (fake reflection).
  vec3 L = normalize(vec3(0.6, 0.9, 0.7));
  float spec = pow(max(dot(reflect(-L, N), V), 0.0), 48.0);
  vec3 base = vec3(0.015);                       // near-black, glossy
  vec3 rim  = uRim * fres * uBright;             // state-coloured rim
  vec3 glow = uRim * uCore * 0.5 * smoothstep(0.2, -0.4, vDisp); // molten core in crevices
  vec3 col  = base + rim + glow + vec3(spec) * 0.6;
  gl_FragColor = vec4(col, 1.0);
}
`;

// Per-state rim colour. VENOM is black/organic; the rim carries the "mood".
const STATE_RIM: Record<OrbState, [number, number, number]> = {
  idle:    [0.10, 0.80, 0.55], // teal-green glow at rest
  wake:    [0.20, 1.00, 0.70],
  listen:  [0.15, 0.70, 1.00], // listening: cyan-blue
  easy:    [0.30, 0.90, 0.60],
  normal:  [0.55, 0.55, 1.00], // thinking: indigo
  hard:    [0.80, 0.30, 1.00], // hard thinking: violet
  tool:    [0.20, 0.90, 0.90],
  speak:   [0.20, 1.00, 0.60], // speaking: bright green
  success: [0.20, 1.00, 0.45],
  error:   [1.00, 0.18, 0.20], // error: red
};

export type SymbioteHandle = {
  setStateByName(state: OrbState): void;
  setParams(v: Float32Array | readonly number[]): void;
  setAudio(level: number): void;
  resize(w: number, h: number): void;
  dispose(): void;
  readonly renderer: THREE.WebGLRenderer;
};

export function createVenomSymbiote(
  canvas: HTMLCanvasElement,
  opts: { width?: number; height?: number; detail?: number } = {},
): SymbioteHandle {
  const width = opts.width ?? (canvas.clientWidth || 512);
  const height = opts.height ?? (canvas.clientHeight || 512);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(1);
  renderer.setSize(width, height, false);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
  camera.position.set(0, 0, 3.4);

  const uniforms = {
    uTime: { value: 0 },
    uAudio: { value: 0 },
    uMorph: { value: ORB_PARAMS.idle[PARAM_INDEX.morph] },
    uPulse: { value: ORB_PARAMS.idle[PARAM_INDEX.pulse] },
    uGlitch: { value: 0 },
    uRim: { value: new THREE.Color(...STATE_RIM.idle) },
    uBright: { value: ORB_PARAMS.idle[PARAM_INDEX.bright] },
    uCore: { value: ORB_PARAMS.idle[PARAM_INDEX.core] },
  };

  // detail is a recursion level: 6 -> ~81k triangles, smooth enough for noise
  // displacement. Anything above ~8 explodes memory (20*4^detail triangles).
  const geometry = new THREE.IcosahedronGeometry(1, Math.min(opts.detail ?? 6, 8));
  const material = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: VERT,
    fragmentShader: FRAG,
  });
  const mesh = new THREE.Mesh(geometry, material);
  scene.add(mesh);

  let raf = 0;
  const clock = new THREE.Clock();
  const target = { rim: new THREE.Color(...STATE_RIM.idle) };

  function frame() {
    const dt = clock.getDelta();
    uniforms.uTime.value += dt;
    mesh.rotation.y += dt * (0.15 + uniforms.uPulse.value * 0.1);
    // ease rim colour toward target so state changes never snap
    (uniforms.uRim.value as THREE.Color).lerp(target.rim, Math.min(1, dt * 4));
    renderer.render(scene, camera);
    raf = requestAnimationFrame(frame);
  }
  raf = requestAnimationFrame(frame);

  function setParams(v: Float32Array | readonly number[]) {
    uniforms.uMorph.value = v[PARAM_INDEX.morph];
    uniforms.uPulse.value = v[PARAM_INDEX.pulse];
    uniforms.uGlitch.value = v[PARAM_INDEX.glitch];
    uniforms.uBright.value = v[PARAM_INDEX.bright];
    uniforms.uCore.value = v[PARAM_INDEX.core];
  }

  return {
    setStateByName(state: OrbState) {
      setParams(ORB_PARAMS[state]);
      target.rim.setRGB(...STATE_RIM[state]);
    },
    setParams,
    setAudio(level: number) {
      uniforms.uAudio.value = Math.max(0, Math.min(1, level));
    },
    resize(w: number, h: number) {
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
    },
    dispose() {
      cancelAnimationFrame(raf);
      geometry.dispose();
      material.dispose();
      renderer.dispose();
    },
    renderer,
  };
}
