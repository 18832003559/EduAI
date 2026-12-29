import React, { useState, useEffect, useRef } from "react";
import * as THREE from "three";
import { warn } from "./shared";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
const names: any = {
  mechanics: "力学",
  electric: "电场",
  magnetic: "磁场",
  circuit: "电路",
  composite: "复合场",
  optics: "光学",
  acoustics: "声学",
  fluid: "流体",
  thermal: "热学",
  induction: "电磁感应",
  wave: "机械波",
  modern: "近代物理",
  mass: "质量",
  position: "位置",
  velocity: "速度",
  acceleration: "加速度",
  resistance: "电阻",
  current: "电流",
  voltage: "电压",
  power: "功率",
  temperature: "温度",
  frequency: "频率",
  radius: "半径",
  height: "高度",
  distance: "距离",
  length: "长度",
  speed: "速率",
  wavelength: "波长",
  density: "密度",
  focal_length: "焦距",
  image_height: "像高",
  object_distance: "物距",
  velocity_magnitude: "速率",
  pressure: "压强",
  time: "时间",
  force: "力",
  gravity: "重力",
  angle: "角度",
};
function domain(e: any) {
  if (e.domain) return e.domain;
  return (
    {
      MechanicalEnergy: "mechanics",
      RampFriction: "mechanics",
      Pinhole: "optics",
      TotalReflection: "optics",
      NoiseBarrier: "acoustics",
      SolidPressure: "fluid",
      LiquidPressure: "fluid",
      AtmosphericPressure: "fluid",
      ThermometerCalibration: "thermal",
      TransformerBench: "induction",
      StraightWireField: "magnetic",
      SolenoidField: "magnetic",
      Electromagnet: "magnetic",
      Motor: "magnetic",
      BoilingWater: "thermal",
      DoubleBarRail: "induction",
      PhotoelectricEffect: "modern",
      Collision: "mechanics",
    }[e.id] || "wave"
  );
}
const label = (s: string) => s.replace(/[a-z_]+/gi, (k) => names[k] || k);
function Plot({ frames, index, metric }: any) {
  const host = useRef<HTMLDivElement>(null),
    seek = useRef<((n: number) => void) | null>(null);
  useEffect(() => {
    const el = host.current;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      warn("WebGL 不可用，可通过下方读数回放。");
      return;
    }
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene(),
      camera = new THREE.PerspectiveCamera(40, 1, 0.01, 100);
    scene.background = new THREE.Color(0xf0edff);
    camera.position.set(0, 1.2, 9);
    const controls = new OrbitControls(camera, el.firstChild as HTMLElement);
    const draw = () => renderer.render(scene, camera);
    controls.addEventListener("change", draw);
    const markers: any[] = [];
    const count = frames[0].points.length;
    const vec = (x, y, z = 0) => new THREE.Vector3(x, y, z);
    const paths = Array.from({ length: count || 1 }, (_, j) =>
      frames.map((f, i) => {
        const p = f.points[j];
        return p
          ? vec(p.x, p.y, p.z)
          : vec(f.time, f.values[metric]?.value || 0);
      }),
    );
    const bounds = new THREE.Box3().setFromPoints(paths.flat());
    const center = bounds.getCenter(new THREE.Vector3()),
      size = bounds.getSize(new THREE.Vector3());
    const scale = 5 / Math.max(size.x, size.y, size.z, 1e-8);
    const grid = new THREE.GridHelper(7, 14, 0xc3b7ec, 0xd9d3ef);
    grid.position.y = -2.7;
    scene.add(grid);
    paths.forEach((points, j) => {
      points.forEach((p) => {
        if (count) p.sub(center).multiplyScalar(scale);
        else
          p.set(
            ((p.x - center.x) * 5) / (size.x || 1),
            ((p.y - center.y) * 4) / (size.y || 1),
            0,
          );
      });
      const color = [0x5a3acb, 0xe8681c, 0x147b91][j % 3];
      scene.add(
        new THREE.Line(
          new THREE.BufferGeometry().setFromPoints(points),
          new THREE.LineBasicMaterial({ color }),
        ),
      );
      const marker = new THREE.Mesh(
        new THREE.SphereGeometry(0.13),
        new THREE.MeshNormalMaterial(),
      );
      scene.add(marker);
      markers.push(marker);
    });
    seek.current = (n) => {
      markers.forEach((m, i) => m.position.copy(paths[i][n]));
      draw();
    };
    const resize = new ResizeObserver(() => {
      renderer.setSize(el.clientWidth, 330);
      camera.aspect = el.clientWidth / 330;
      camera.updateProjectionMatrix();
      draw();
    });
    resize.observe(el);
    return () => {
      resize.disconnect();
      controls.dispose();
      scene.traverse((o: any) => {
        o.geometry?.dispose();
        o.material?.dispose();
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [frames, metric]);
  useEffect(() => seek.current?.(index), [frames, index, metric]);
  return (
    <div className="lab-scene" ref={host}>
    </div>
  );
}
function Result({ result, run }: any) {
  const { frames, inputs } = result;
  const [index, seek] = useState(0),
    [playing, play] = useState(false),
    [metric, select] = useState(0);
  const current = frames[index];
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(
      () => (index < frames.length - 1 ? seek(index + 1) : play(false)),
      Math.max(18, 4000 / frames.length),
    );
    return () => clearTimeout(timer);
  }, [playing, index]);
  return (
    <div data-engine={result.engine}>
      <small>
        {result.engine}　·　{frames.length} 帧　·　{result.events} 个事件
      </small>
      {frames.length > 1 && (
        <>
          <p>
            {frames[0].points.length
              ? "空间轨迹 · 拖动旋转，滚轮缩放"
              : "随时间变化 · 点击下方读数切换观测量"}
          </p>
          <Plot frames={frames} index={index} metric={metric} />
          <div className="row">
            <button
              className="primary"
              onClick={() => {
                if (index === frames.length - 1) seek(0);
                play(!playing);
              }}
            >
              {playing ? "暂停" : "开始"}
            </button>
            <input
              style={{ flex: 1 }}
              type="range"
              min={0}
              max={frames.length - 1}
              value={index}
              onChange={(e) => {
                play(false);
                seek(+e.target.value);
              }}
            />
            {current.time.toFixed(3)} s
          </div>
        </>
      )}
      <h3>实验读数</h3>
      <div className="lab-readings">
        {current.values.map((x, i) => (
          <button
            key={i}
            className={i === metric ? "active" : ""}
            onClick={() => select(i)}
            title={x.formula}
          >
            <small>{label(x.name)}</small>
            <b>
              {Number(x.value.toPrecision(6))} {x.unit}
            </b>
          </button>
        ))}
      </div>
      {current.values[metric]?.formula && (
        <p>公式　{current.values[metric].formula}</p>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const changes = {};
          new FormData(e.currentTarget).forEach((v, k) => {
            if (+v !== inputs[k].value) changes[k] = +v;
          });
          run({ ...result.changes, ...changes });
        }}
      >
        <h3>实验参数</h3>
        <div className="lab-readings">
          {inputs.map((x, i) => (
            <label key={i}>
              {label(x.path.slice(0, -1).join(" · "))} ({x.unit})
              <input
                type="number"
                step="any"
                name={String(i)}
                required
                defaultValue={x.value}
              />
            </label>
          ))}
        </div>
        <div className="actions">
          <button type="button" onClick={() => run({})}>
            重置
          </button>
          <button className="primary">重新计算</button>
        </div>
      </form>
    </div>
  );
}
export function Directory({ lever }: any) {
  const [menu, setMenu] = useState<any[]>([]),
    [id, choose] = useState("lever-balance"),
    [query, search] = useState(""),
    [category, filter] = useState(""),
    [result, show] = useState<any>(),
    [error, fail] = useState("");
  useEffect(() => {
    if (error) warn("计算未完成，保留上次有效结果。" + error);
  }, [error]);
  const worker = useRef<Worker>(null),
    pending = useRef<any>({});
  useEffect(() => {
    const w = new Worker(new URL("./engine.worker.ts", import.meta.url), {
      type: "module",
    });
    worker.current = w;
    w.onmessage = ({ data }) => {
      if (data.menu) setMenu(data.menu);
      else if (data.id === pending.current.id) {
        if (data.error) fail(data.error);
        else {
          fail("");
          show({ ...data, changes: pending.current.changes });
        }
      }
    };
    w.onerror = () => fail("实验引擎未能加载，请刷新后重试");
    return () => w.terminate();
  }, []);
  function run(id, changes = {}) {
    pending.current = { id, changes };
    fail("");
    if (id !== "lever-balance") worker.current.postMessage(pending.current);
  }
  const selected = menu.find((x) => x.id === id);
  const visible = menu.filter(
    (x) =>
      (!category || category === domain(x)) &&
      (x.title + (x.description || "")).includes(query),
  );
  return (
    <>
      <section className="panel edu-lab">
        <div className="row">
          <b>实验目录 · {menu.length}</b>
          <input
            placeholder="搜索实验或知识点"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <select
            aria-label="实验领域"
            value={category}
            onChange={(e) => filter(e.target.value)}
          >
            <option value="">全部领域</option>
            {Array.from(new Set(menu.map(domain))).map((k) => (
              <option key={k} value={k}>
                {names[k] || k}
              </option>
            ))}
          </select>
        </div>
        <div className="lab-list">
          {visible.map((x) => (
            <button
              data-scene={x.id}
              key={x.id}
              className={id === x.id ? "active" : ""}
              onClick={() => {
                choose(x.id);
                show(null);
                run(x.id);
              }}
            >
              {x.title}
            </button>
          ))}
          {!visible.length && "暂无匹配实验"}
        </div>
      </section>
      {error && (
        <div className="panel">
          <button onClick={() => run(id)}>恢复默认参数</button>
        </div>
      )}
      {id === "lever-balance" ? (
        lever
      ) : (
        <section className="panel edu-lab">
          <h2>{selected?.title}</h2>
          <p>{selected?.description}</p>
          {result?.id === id ? (
            <Result
              key={JSON.stringify(result.changes)}
              result={result}
              run={(v) => run(id, v)}
            />
          ) : (
            !error && "正在计算…"
          )}
        </section>
      )}
    </>
  );
}
