/**
 * Orb Canvas — esfera orgânica simbionte em Three.js.
 *
 * Shader de fragmento desenha metaballs com deformação temporal e rim-light
 * tingido pelo estado emocional. Shader stdlib-only, sem dependências externas
 * além de three. A implementação é simples de propósito — Fase 2 do roadmap
 * aprofundará tentáculos, SDFs animados e partículas.
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbState, paletteFor } from "./state";

const VERT = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const FRAG = /* glsl */ `
  precision highp float;
  varying vec2 vUv;
  uniform float uTime;
  uniform vec3 uBase;
  uniform vec3 uGlow;
  uniform vec3 uRim;
  uniform float uIntensity;

  // noise simples (sem textura externa)
  float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
  float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    float a = hash(i), b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0)), d = hash(i + vec2(1.0, 1.0));
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(a, b, u.x) + (c - a) * u.y * (1.0 - u.x) + (d - b) * u.x * u.y;
  }

  void main() {
    vec2 p = vUv * 2.0 - 1.0;
    float r = length(p);
    float t = uTime * 0.6;
    float wob = 0.07 * noise(p * 3.0 + t) + 0.05 * noise(p * 7.0 - t);
    float boundary = 0.78 + wob;
    float alpha = smoothstep(boundary, boundary - 0.05, r);
    float rim = smoothstep(boundary - 0.02, boundary, r);
    vec3 col = mix(uBase, uGlow, 0.5 + 0.5 * sin(t + r * 6.0));
    col = mix(col, uRim, rim * 0.9);
    col *= uIntensity;
    gl_FragColor = vec4(col, alpha);
  }
`;

function hslToRgb(h: number, s = 0.8, l = 0.55): THREE.Color {
  return new THREE.Color().setHSL(h / 360, s, l);
}

export function OrbCanvas({ state, onClick }: { state: OrbState; onClick: () => void }) {
  const mount = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!mount.current) return;
    const el = mount.current;
    const scene = new THREE.Scene();
    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    const resize = () => {
      const size = Math.min(el.clientWidth, el.clientHeight);
      renderer.setSize(size, size, false);
    };
    el.appendChild(renderer.domElement);
    renderer.domElement.style.cursor = "pointer";
    renderer.domElement.addEventListener("click", onClick);

    const pal = paletteFor(state);
    const uniforms = {
      uTime: { value: 0 },
      uBase: { value: hslToRgb(pal.base, 0.7, 0.18) },
      uGlow: { value: hslToRgb(pal.glow, 0.8, 0.45) },
      uRim: { value: hslToRgb(pal.rim, 0.9, 0.55) },
      uIntensity: { value: 1.0 },
    };
    const geom = new THREE.PlaneGeometry(2, 2);
    const mat = new THREE.ShaderMaterial({
      vertexShader: VERT,
      fragmentShader: FRAG,
      uniforms,
      transparent: true,
    });
    const mesh = new THREE.Mesh(geom, mat);
    scene.add(mesh);
    resize();
    window.addEventListener("resize", resize);

    let raf = 0;
    const t0 = performance.now();
    const tick = () => {
      uniforms.uTime.value = (performance.now() - t0) / 1000;
      renderer.render(scene, camera);
      raf = requestAnimationFrame(tick);
    };
    tick();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      renderer.domElement.removeEventListener("click", onClick);
      renderer.dispose();
      geom.dispose();
      mat.dispose();
      el.removeChild(renderer.domElement);
    };
  }, [state, onClick]);

  return (
    <div
      ref={mount}
      style={{
        position: "absolute",
        right: 24,
        bottom: 24,
        width: 180,
        height: 180,
        pointerEvents: "auto",
      }}
    />
  );
}
