import {
  catalog,
  buildScene,
  run,
} from "../../../packages/physics_adapter/catalog.js";
const fields = (node: any, path: string[] = [], list: any[] = []): any[] => {
  if (!node || typeof node !== "object") return list;
  if (node.unit && typeof node.value === "number")
    list.push({ path: [...path, "value"], value: node.value, unit: node.unit });
  else if (node.unit && node.vector)
    for (const k of ["x", "y", "z"]) {
      if (typeof node.vector[k] === "number")
        list.push({
          path: [...path, "vector", k],
          value: node.vector[k],
          unit: node.unit,
        });
    }
  else
    for (const [key, v] of Object.entries(node))
      if (
        ![
          "timeline",
          "coordinateSystem",
          "metadata",
          "observableDefinitions",
          "measurementDefinitions",
          "annotations",
        ].includes(key)
      )
        fields(v, [...path, key], list);
  return list;
};
function frame(s: any) {
  const values: any[] = [];
  function add(name: string, q: any, formula = "") {
    if (typeof q?.value === "number")
      values.push({ name, value: q.value, unit: q.unit, formula });
    if (q?.vector)
      for (const [k, value] of Object.entries(q.vector))
        values.push({ name: name + " · " + k, value, unit: q.unit, formula });
  }
  for (const d of s.derived || [])
    add(
      [d.targetId, d.key].filter(Boolean).join(" · "),
      d.value,
      d.formula?.expression,
    );
  const points = [];
  for (const o of s.objects || []) {
    if (o.position?.vector) points.push(o.position.vector);
    for (const [key, value] of Object.entries(o.values || o))
      add(o.id + " · " + key, value);
  }
  return { time: s.time?.value || 0, values, points };
}
self.postMessage({
  menu: catalog.map(({ id, title, domain, description, stage }) => ({
    id,
    title,
    domain,
    description,
    stage,
  })),
});
self.onmessage = ({ data }) => {
  try {
    const scene = buildScene(catalog.find((x) => x.id === data.id));
    const inputs = fields(scene);
    for (const [i, v] of Object.entries(data.changes || {})) {
      const input = inputs[Number(i)];
      const target = input.path.slice(0, -1).reduce((o, k) => o[k], scene);
      target[input.path.at(-1)] = v;
      input.value = v;
    }
    const result = run(scene);
    const states = result.simulation.states;
    const frames = states
      .filter(
        (_, i) =>
          i % Math.ceil(states.length / 300) === 0 || i === states.length - 1,
      )
      .map(frame);
    if (!frames.length) throw Error("没有可用的实验状态");
    self.postMessage({
      id: data.id,
      engine: result.engineId,
      frames,
      inputs,
      events: result.simulation.events.length,
    });
  } catch (e) {
    self.postMessage({ id: data.id, error: String(e.message).slice(0, 260) });
  }
};
