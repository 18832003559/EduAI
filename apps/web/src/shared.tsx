import { BookFields, volumes } from "./bankCatalog";
import React, { useState, useEffect } from "react";
import { Modal } from "antd";
import katex from "katex";
import "katex/dist/katex.min.css";
export const base = "/api/v1";
export const kinds = ["单选题", "多选题", "填空题", "实验题", "应用题"],
  levels = ["简单", "中等", "困难"],
  stages = ["初中", "高中"],
  features = ["助教", "诊断", "组卷", "识题", "阅卷", "变式", "生成答案"];
export const today = () =>
  new Date(Date.now() - new Date().getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
export const blank = { id: null, items: [], title: "物理练习卷", minutes: 60 };
export const defaults = {
  grade: volumes[0].grade,
  book: volumes[0].book,
  chapter: volumes[0].chapters[0].name,
  kind: kinds[0],
  level: "中等",
  points: 3,
};
export async function api(
  path: string,
  body?: any,
  method?: string,
  key?: string,
) {
  const r = await fetch(base + path, {
    method: method || (body === undefined ? "GET" : "POST"),
    headers: {
      "X-EduAI": "1",
      "Idempotency-Key": key || crypto.randomUUID(),
      ...(body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
    },
    body: body instanceof FormData ? body : JSON.stringify(body),
  });
  const result = await r.json();
  if (!r.ok) {
    if (r.status === 401 && path != "/auth/login")
      window.dispatchEvent(new Event("expired"));
    throw Error(
      typeof result.detail === "string" ? result.detail : "请核对提交内容",
    );
  }
  return result;
}
export function warn(e: any) {
  const text = typeof e === "string" ? e : e?.message;
  window.dispatchEvent(new CustomEvent("eduai-error", { detail: text || "请求失败" }));
}
export function ErrorDialogs() {
  const [modal, holder] = Modal.useModal();
  React.useLayoutEffect(() => {
    const active = new Set<string>();
    function show(event: CustomEvent<string>) {
      const text = event.detail;
      if (active.has(text)) return;
      active.add(text);
      modal.error({
        title: "错误提示",
        content: <div style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{text}</div>,
        okText: "确定",
        centered: true,
        zIndex: 2000,
        afterClose: () => active.delete(text),
      });
    }
    window.addEventListener("eduai-error", show);
    return () => window.removeEventListener("eduai-error", show);
  }, [modal]);
  return holder;
}
export function useData(path: string, version = 0) {
  const [data, set] = useState<any>();
  useEffect(() => {
    let valid = true;
    set(undefined);
    if (path)
      api(path)
        .then((x) => {
          if (valid) set(x);
        })
        .catch(warn);
    return () => {
      valid = false;
    };
  }, [path, version]);
  return data;
}
export async function task(body: any) {
  const j = await api("/jobs", body);
  for (let i = 0; i < (['变式','助教'].includes(body.feature) ? 600 : 150); i++) {
    await new Promise((r) => setTimeout(r, 1200));
    const r = await api("/jobs/" + j.id);
    if (r.state === "succeeded") return { ...r.result, job: j.id };
    if (["failed", "cancelled"].includes(r.state)) throw Error(r.error);
  }
  throw Error("任务仍在等待，请检查 Worker 运行状态");
}
export function FileInput({
  onFile,
  student,
  label = "上传图片或 PDF",
  multiple = false,
}: any) {
  return (
    <label>
      {label}
      <input
        type="file"
        multiple={multiple}
        accept="image/*,application/pdf"
        onChange={async (e) => {
          try {
            for (const f of Array.from(e.target.files || [])) {
              let form = new FormData();
              form.append("file", f);
              const a = await api(
                "/files" + (student ? "?student=" + student : ""),
                form,
              );
              onFile(a);
            }
          } catch (e) {
            warn(e);
          }
        }}
      />
    </label>
  );
}
export function Sel({
  value,
  options,
  onChange,
  placeholder = "请选择",
  required = false,
}: any) {
  return (
    <select
      required={required}
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value)}
    >
      <option value="">{placeholder}</option>
      {options.map((x: any) => (
        <option key={x.id ?? x} value={x.id ?? x}>
          {x.name ?? x}
        </option>
      ))}
    </select>
  );
}
export function Fields({ fields, value, set }: any) {
  return (
    <div className="fields">
      {fields.map(([key, label, type, required]: any) => {
        if (type === "studentBook" || type === "questionBook") {
          return (
            <BookFields
              key={key}
              value={value}
              withStage={type === "studentBook"}
              withChapter={type === "questionBook"}
              required
              change={(patch) => set({ ...value, ...patch })}
            />
          );
        }
        const props = {
          value: value[key] ?? "",
          required: !!required,
          onChange: (e: any) => set({ ...value, [key]: e.target.value }),
        };
        return (
          <label key={key} className={type === "area" ? "full" : ""}>
            {label}
            {required ? " *" : ""}
            {Array.isArray(type) ? (
              <Sel
                {...props}
                options={type}
                onChange={(v: any) => set({ ...value, [key]: v })}
              />
            ) : type === "area" ? (
              <textarea rows={3} {...props} />
            ) : type === "check" ? (
              <input
                type="checkbox"
                checked={!!value[key]}
                onChange={(e) => set({ ...value, [key]: e.target.checked })}
              />
            ) : (
              <input type={type || "text"} step="any" {...props} />
            )}
          </label>
        );
      })}
    </div>
  );
}
export function FormBox({
  title,
  initial,
  fields,
  close,
  submit,
  children,
  ok = "保存",
  wide = false,
  inlineErrors = false,
}: any) {
  const [value, set] = useState<any>(initial || {}),
    [busy, wait] = useState(false);
  return (
    <Modal
      open
      title={title}
      width={wide ? 920 : 640}
      footer={null}
      onCancel={close}
      maskClosable={false}
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (busy) return;
          wait(true);
          try {
            await submit(value);
            close();
          } catch (e) {
            if (inlineErrors)
              warn(e instanceof Error ? e.message : "保存失败，请重试");
            else warn(e);
          } finally {
            wait(false);
          }
        }}
      >
        <Fields fields={fields} value={value} set={set} />
        {children?.(value, set)}
        <div className="actions">
          <button type="button" onClick={close}>
            取消
          </button>
          <button className="primary" disabled={busy}>
            {busy ? "处理中…" : ok}
          </button>
        </div>
      </form>
    </Modal>
  );
}
export function Empty({ children = "暂无记录" }: any) {
  return <div className="empty">{children}</div>;
}
export function Tabs({ tabs, value, set }: any) {
  return (
    <div className="tabs">
      {tabs.map((x: string) => (
        <button
          key={x}
          className={x === value ? "active" : ""}
          onClick={() => set(x)}
        >
          {x}
        </button>
      ))}
    </div>
  );
}
export function Formula({ text }: any) {
  return (
    <div className="prose">
      {String(text ?? "")
        .split("$")
        .map((part, i) =>
          i % 2 ? (
            <span
              key={i}
              dangerouslySetInnerHTML={{
                __html: katex.renderToString(part, {
                  throwOnError: false,
                  trust: false,
                }),
              }}
            />
          ) : (
            part
          ),
        )}
    </div>
  );
}
export function Stem({ q, student, columns }: any) {
  const options =
    columns && typeof q.data?.options === "string"
      ? q.data.options.trim().split(/\r?\n(?=[A-H][.．、])/)
      : [];
  function rich(text: string) {
    return String(text || "")
      .split(/(【题图[0-9]+】)/)
      .map((part, i) => {
        const fid = q.data?.images?.[part.slice(3, -1)];
        return i % 2 === 1 && fid ? (
          <img
            key={i}
            alt={part}
            style={{
              maxWidth: "100%",
              maxHeight: 340,
              verticalAlign: "middle",
            }}
            src={base + "/files/" + fid + "/download"}
          />
        ) : (
          <Formula key={i} text={part} />
        );
      });
  }
  return (
    <>
      {rich(q.stem)}
      {q.data?.file && (
        <a
          target="_blank"
          rel="noreferrer"
          href={
            base +
            "/files/" +
            q.data.file +
            "/download" +
            (student ? "?student=" + student : "")
          }
        >
          查看附件
        </a>
      )}
      {options.length > 1 ? (
        <div className="bankOptions">
          {options.map((option, index) => (
            <div key={index}>{rich(option)}</div>
          ))}
        </div>
      ) : (
        rich(q.data?.options)
      )}
    </>
  );
}
export function boundKnowledge(knowledge: any, stage: string) {
  return (
    (typeof knowledge === "object" && knowledge
      ? knowledge[stage]
      : knowledge) || ""
  );
}
export function scoringSkill(list) {
  return (list || [])
    .filter((x) => x.data?.science && x.enabled)
    .sort(
      (a, b) =>
        Number(a.public) - Number(b.public) || Number(b.id) - Number(a.id),
    )[0];
}
export function SkillPick({ feature, value, set }: any) {
  const list = useData("/resources") || [];
  const grading = feature === "阅卷" && scoringSkill(list);
  return (
    <Sel
      options={list.filter(
        (s: any) =>
          s.enabled &&
          s.kind === "技能" &&
          !s.data?.admission &&
          (s.feature === feature ||
            (s.data?.physicsAuthor && ["助教", "变式"].includes(feature))),
      )}
      placeholder={
        feature === "诊断"
          ? "选择诊断技能"
          : feature === "阅卷"
            ? grading
              ? "自动评分 · " + grading.name + " v" + grading.version
              : "自动使用已启用的阅卷评分技能，未配置时按参考答案评分"
            : "自动匹配技能"
      }
      value={value}
      onChange={set}
    />
  );
}
export function Downloads({ id }: any) {
  return (
    <div className="row">
      <a href={base + "/paper-versions/" + id + "/exports"}>学生卷 Word ↓</a>
      <a
        target="_blank"
        href={base + "/paper-versions/" + id + "/exports?pdf=true"}
      >
        学生卷 PDF
      </a>
    </div>
  );
}
