import React, { useState, useRef, useEffect } from "react";
import * as THREE from "three";
import { warn } from "./shared";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { experiment } from "../../../packages/physics_adapter/lever";
import "./lab.css";
const initial = { left: 2, right: 1, a: 20, b: 40 };
import { Directory } from "./directory";
export default function Lab() {
  return <Directory lever={<Lever />} />;
}
function Lever() {
  const [p, set] = useState(initial),
    [error, fail] = useState(false),
    host = useRef<HTMLDivElement>(null);
  const [running, play] = useState(false),
    active = useRef(false),
    reading = useRef<HTMLSpanElement>(null);
  function toggle(value: boolean) {
    active.current = value;
    play(value);
  }
  const { l, r, label } = experiment(p);
  useEffect(() => {
    const el = host.current;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      fail(true);
      warn("当前浏览器不支持 WebGL，仍可查看静力读数。");
      return;
    }
    const scene = new THREE.Scene(),
      camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
    scene.background = new THREE.Color(0xedf6ff);
    camera.position.set(2.2, 1.2, 12.5);

    el.appendChild(renderer.domElement);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enablePan = false;
    controls.target.set(0, -0.55, 0);
    controls.update();
    controls.minDistance = 5;
    controls.maxDistance = 16;
    function block(x, y, w, h, z, color) {
      const m = new THREE.Mesh(
        new THREE.BoxGeometry(w, h, z),
        new THREE.MeshStandardMaterial({ color }),
      );
      m.position.set(x, y, 0);
      scene.add(m);
      return m;
    }
    block(0, -4.12, 5.9, 0.16, 1.8, 0x24435c);
    block(0, -2.02, 0.19, 4.04, 0.38, 0x7196ae);
    const beam = new THREE.Group();
    scene.add(beam);
    beam.add(block(0, 0, 5.6, 0.18, 0.35, 0x187d82));
    const loads: { x: number; group: THREE.Group }[] = [];
    for (let n = -10; n <= 10; n++)
      beam.add(block(n * 0.25, 0.1, 0.02, 0.035, 0.36, 0x34454b));
    for (const [x, f, c] of [
      [-p.a * 0.05, p.left, 0xec701e],
      [p.b * 0.05, p.right, 0x087b70],
    ]) {
      const group = new THREE.Group();
      scene.add(group);
      group.position.x = x;
      loads.push({ group, x });
      group.add(
        block(0, -0.35, 0.025, 0.6, 0.025, c),
        block(0, -0.65 - f * 0.055, 0.35, f * 0.11, 0.42, c),
      );
    }
    scene.add(new THREE.HemisphereLight(0xffffff, 0xbbccdd, 2));
    const sun = new THREE.DirectionalLight(0xffffff, 2);
    sun.position.set(3, 5, 2);
    scene.add(sun);
    const draw = () => renderer.render(scene, camera);
    controls.addEventListener("change", draw);
    const resize = new ResizeObserver(() => {
      renderer.setSize(el.clientWidth, 460);
      camera.aspect = el.clientWidth / 460;
      camera.updateProjectionMatrix();
      draw();
    });
    resize.observe(el);
    let last = performance.now(),
      elapsed = 0;
    const sim = experiment(p);
    if (reading.current) reading.current.textContent = "0.0°";
    renderer.setAnimationLoop((t) => {
      if (active.current) {
        if (elapsed >= sim.duration) elapsed = 0;
        elapsed = Math.min(
          sim.duration,
          elapsed + Math.max(0, t - last) / 1000,
        );
        const state = sim.sample(elapsed);
        if (elapsed >= sim.duration) toggle(false);
        beam.rotation.z = state.angle;
        for (const { x, group } of loads)
          group.position.set(
            x * Math.cos(state.angle),
            x * Math.sin(state.angle),
            0,
          );
        if (reading.current)
          reading.current.textContent =
            ((state.angle * 180) / Math.PI).toFixed(1) + "°";
        draw();
      }
      last = t;
    });
    return () => {
      renderer.setAnimationLoop(null);
      resize.disconnect();
      controls.dispose();
      scene.traverse((m) => {
        if (m instanceof THREE.Mesh) {
          m.geometry.dispose();
          m.material.dispose();
        }
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [p]);
  return (
    <div className="panel edu-lab">
      <div className="line">
        <h2>杠杆平衡条件 · 三维演示</h2>
        <em>力学实验</em>
      </div>
      <p>
        每次运行 4
        秒。下方为水平初始力矩，正角表示左端下沉。调参后从水平位置重新开始。拖动旋转视角，滚轮缩放。
      </p>
      <div className="lab-scene" ref={host} />
      <div className="fields">
        {[
          ["left", "左侧力"],
          ["a", "左力臂"],
          ["right", "右侧力"],
          ["b", "右力臂"],
        ].map(([key, name]) => {
          const arm = key.length === 1;
          return (
            <label key={key}>
              {name}　{p[key]} {arm ? "cm" : "N"}
              <input
                type="range"
                min={arm ? 5 : 1}
                step={arm ? 5 : 1}
                max={arm ? 50 : 6}
                value={p[key]}
                onChange={(e) => set({ ...p, [key]: +e.target.value })}
              />
            </label>
          );
        })}
      </div>
      <div className="line">
        <b>
          {l.toFixed(2)} N·m　 /　{r.toFixed(2)} N·m
        </b>
        <em>{label}</em>
        <span>
          转角 <span ref={reading} />
        </span>
        <button
          className="primary"
          disabled={error}
          onClick={() => toggle(!running)}
        >
          {running ? "暂停" : "开始"}
        </button>
        <button
          onClick={() => {
            toggle(false);
            set({ ...initial });
          }}
        >
          重置
        </button>
      </div>
    </div>
  );
}
