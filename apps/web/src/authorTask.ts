import { api, useData } from "./shared";
export function useAuthor(stage: string, id?: string) {
  const resources = useData("/resources");
  const list = resources || [];
  const bound = (r: any) => {
    const k = r.data.knowledge;
    return list.find(
      (x) =>
        x.kind === "知识库" &&
        x.enabled &&
        x.stage === stage &&
        x.id === String(typeof k === "object" ? k?.[stage] : k),
    );
  };
  const skills = list
    .filter(
      (r) => r.enabled && r.kind === "技能" && r.data.physicsAuthor && bound(r),
    )
    .sort((x, y) => rank(x) - rank(y));
  function rank(x) {
    return (
      (x.name.replaceAll(" ", "").toLowerCase() === "ai出题" ? 0 : 2) +
      (x.data.fullAuthor ? 0 : 1)
    );
  }
  const skill = skills.find((r) => r.id === id) || skills[0];
  return { skills, skill, kb: skill && bound(skill), loading: !resources };
}
export async function follow(
  id: string,
  progress: (r: any) => void,
  active = () => true,
) {
  while (active()) {
    const r = await api("/jobs/" + id);
    if (!active()) return;
    progress(r);
    if (r.state === "succeeded") return { ...r.result, job: id };
    if (["failed", "cancelled"].includes(r.state))
      throw Error(r.error || "命题任务已取消");
    await new Promise((r) => setTimeout(r, 1600));
  }
}
export function status(r: any) {
  if (!r || r.state === "queued") return "等待命题任务";
  if (r.state === "failed") return r.error;
  if (r.state === "cancelled") return "任务已取消";
  if (r.state === "succeeded") return "已完成";
  const n = r.partial?.length || 0;
  if (!r.completed?.length) return "正在分析命题要求";
  if (r.completed.length < r.steps?.length) return "正在设计命题蓝图";
  return (
    "已核验 " + n + " / " + r.total + " 道，正在生成与核验第 " + (n + 1) + " 道"
  );
}
