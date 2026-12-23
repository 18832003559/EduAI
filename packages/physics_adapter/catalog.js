import { EXPERIMENT_CATALOG } from "../../vendor/physicsos/packages/agent-tools/src/experiment-catalog.ts";
import * as S from "@physicsos/physics-scene";
import { pickEngine, simulateScene, ENGINES } from "@physicsos/physics-runtime";
export const catalog = [
  ...EXPERIMENT_CATALOG,
  ...[
    ["MechanicalEnergy", "机械能转化"],
    ["RampFriction", "斜面摩擦与能量"],
    ["Pinhole", "小孔成像"],
    ["TotalReflection", "全反射"],
    ["NoiseBarrier", "噪声屏障"],
    ["SolidPressure", "固体压强"],
    ["LiquidPressure", "液体压强"],
    ["AtmosphericPressure", "大气压强"],
    ["ThermometerCalibration", "温度计校准"],
    ["TransformerBench", "变压器"],
    ["StraightWireField", "直导线磁场"],
    ["SolenoidField", "通电螺线管"],
    ["Electromagnet", "电磁铁"],
    ["Motor", "电动机"],
    ["BoilingWater", "水的沸腾"],
    ["DoubleBarRail", "双杆导轨"],
    ["LongitudinalWave", "纵波"],
    ["ReflectionRefraction", "波的反射与折射"],
    ["Diffraction", "波的衍射"],
    ["Doppler", "多普勒效应"],
    ["PhotoelectricEffect", "光电效应"],
    ["Collision", "两物体碰撞"],
  ].map(([id, title]) => ({
    id,
    title,
    build: () =>
      id === "Collision"
        ? S.createCollisionScene({
            bodies: [
              { id: "a", mass: 1, position: [-2, 0], velocity: [1, 0] },
              { id: "b", mass: 1, position: [2, 0], velocity: [-1, 0] },
            ],
          })
        : S["create" + id + "Scene"](),
  })),
];
export const buildScene = (e) => e.build("eduai-" + e.id, e.title);
export function run(scene) {
  const selected = pickEngine(scene);
  if (!selected.entry) throw Error("当前参数不在引擎支持范围");
  return simulateScene(scene, selected.entry, "eduai-run", "eduai-trace");
}
export const engines = ENGINES.map((e) => e.engine.engineId);
