import * as engine from "@physicsos/engine-lever";

export function experiment(p: {
  left: number;
  right: number;
  a: number;
  b: number;
}) {
  if (!engine) throw Error("PhysicsOS engine missing");
  const gravity = 9.81;
  const input = {
    leverId: "lab",
    gravity,
    beamLength: 1.12,
    left: {
      hangerId: "L",
      side: "left" as const,
      mass: p.left / gravity,
      armLength: p.a / 100,
    },
    right: {
      hangerId: "R",
      side: "right" as const,
      mass: p.right / gravity,
      armLength: p.b / 100,
    },
  };
  const m = engine.momentsOf(input);
  const model = engine.resolveLeverRotationalModel(input);
  return {
    l: m.leftMoment,
    r: m.rightMoment,
    label: m.balanced
      ? "杠杆平衡"
      : m.netMoment > 0
        ? "左侧力矩较大"
        : "右侧力矩较大",
    duration: engine.LEVER_MAX_RUN_SECONDS,
    sample: (seconds: number) => engine!.integrateLeverAngular(model, seconds),
  };
}
