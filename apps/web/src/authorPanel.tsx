import React, { useEffect, useState, useRef, useMemo } from "react";
import { Drawer, Modal, Select, message } from "antd";
import { History, Sparkles } from "lucide-react";
import { api, levels, stages, Stem, warn } from "./shared";
import { bankKinds, volumes } from "./bankCatalog";
import { useAuthor, follow, status } from "./authorTask";
import "./authorPanel.css";

const defaults = () => ({
  stage: "初中",
  grade: "八年级",
  book: volumes[0].book,
  chapters: [] as string[],
  codes: [] as string[],
  skill: "",
  drawing: "自动判断",
  prompt: "",
  specs: [
    { kind: "单选题", level: "中等", count: 3, points: 3 },
    { kind: "计算题", level: "中等", count: 1, points: 8 },
  ],
});
const options = (a: string[]) => a.map((x) => <option key={x}>{x}</option>);
function catalog(kb: any) {
  try {
    const data = JSON.parse(kb.data.mappingText.replace(/^\uFEFF/, ""));
    return Object.entries(data).map(([value, v]: any) => {
      const [book, chapter] = v[2].split("·");
      return {
        value,
        label: v[0],
        book:
          "人教版" + book.replace(/[\s-]/g, "").replace(/^选修/, "选择性必修"),
        chapter: chapter.trim(),
      };
    });
  } catch {
    return [];
  }
}
// Keep only this signed-in workspace's state across menu and tab changes.
export function useAuthorWork() {
  const [form, set] = useState(defaults),
    [rows, show] = useState<any[]>([]),
    [busy, wait] = useState(false),
    [progress, report] = useState<any>(),
    [saving, save] = useState(false);
  const returnHere = useRef(false);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  return {
    form,
    set,
    rows,
    show,
    busy,
    wait,
    progress,
    report,
    saving,
    save,
    active,
    returnHere,
  };
}
export function AuthorPanel({ admin, current, done, work }: any) {
  const {
    form,
    set,
    rows,
    show,
    busy,
    wait,
    progress,
    report,
    saving,
    save,
    active,
  } = work;
  const [history, list] = useState<any[]>(),
    [edit, editRow] = useState<any>();
  const [modal, modalHolder] = Modal.useModal();
  const [notice, noticeHolder] = message.useMessage();
  const { skills, skill, kb, loading } = useAuthor(form.stage, form.skill);
  const pool = useMemo(() => catalog(kb), [kb]).filter(
    (x) => x.book === form.book,
  );
  const points = pool.filter((x) => form.chapters.includes(x.chapter));
  const books = volumes.filter((x) => x.stage === form.stage);
  const grades = [...new Set(books.map((x) => x.grade))];
  const total = form.specs.reduce((n, x) => n + x.count, 0);
  const selected = rows.filter((x) => x.selected);
  const scope = admin ? "公共题库" : "我的私有题库";
  const disabled = busy || saving;
  function patch(p: any) {
    set({ ...form, ...p });
  }
  function changeRange(stage: string, grade?: string, book?: string) {
    const v = volumes.find(
      (x) =>
        x.stage === stage &&
        (!grade || x.grade === grade) &&
        (!book || x.book === book),
    );
    patch({
      stage,
      grade: v.grade,
      book: v.book,
      skill: stage === form.stage ? form.skill : "",
      chapters: [],
      codes: [],
    });
  }
  function modify(i: number, p: any) {
    show((old) => old.map((x, j) => (j === i ? { ...x, ...p } : x)));
  }
  function config() {
    return {
      feature: "助教",
      skill: skill?.id,
      stage: form.stage,
      prompt: form.prompt,
      bankPlan: { codes: form.codes, drawing: form.drawing, specs: form.specs },
    };
  }
  async function run(body: any, id?: string, replace = -1) {
    if (disabled) return;
    wait(true);
    report(undefined);
    list(undefined);
    try {
      if (!id) id = (await api("/jobs", body)).id;
      report({ id, body, replace, state: "queued" });
      function display(items: any[]) {
        const next = items.map((q, index) => ({
          ...q,
          index,
          job: id,
          body,
          selected: false,
        }));
        if (replace < 0) show(next);
        else if (next.length)
          show((old) => old.map((q, i) => (i === replace ? next[0] : q)));
      }
      if (replace < 0) show([]);
      let count = 0;
      const result = await follow(
        id,
        (r) => {
          report({ ...r, id, body, replace });
          if (r.partial?.length > count) {
            count = r.partial.length;
            display(r.partial);
          }
        },
        () => active.current,
      );
      if (result) display(result.items);
    } catch (e) {
      if (active.current) warn(e);
    } finally {
      wait(false);
    }
  }
  function start() {
    if (!skill || !form.codes.length)
      return warn(Error("请先选择已绑定的命题技能、章节及知识点"));
    if (
      total > 10 ||
      form.specs.some(
        (s) =>
          !Number.isInteger(s.count) ||
          s.count < 1 ||
          !Number.isInteger(s.points) ||
          s.points < 1 ||
          s.points > 100,
      )
    )
      return warn(Error("总数须为1至10道，每题分值须为1至100的整数"));
    run(config());
  }
  function redo(q, i) {
    const body = q.body;
    run(
      {
        ...body,
        prompt:
          (body.prompt || "") +
          "\n重新命题，避免重复以下题干和解题结构：" +
          rows.map((x) => x.stem.slice(0, 120)).join("；"),
        bankPlan: {
          ...body.bankPlan,
          codes: body.bankPlan.codes,
          specs: [{ kind: q.kind, level: q.level, points: q.points, count: 1 }],
        },
      },
      undefined,
      i,
    );
  }
  async function retry() {
    const { id, body, replace } = progress;
    try {
      await api("/jobs/" + id + "/retry", {});
      await run(body, id, replace);
    } catch (e) {
      warn(e);
    }
  }
  async function openHistory() {
    try {
      list(await api("/author-jobs"));
    } catch (e) {
      warn(e);
    }
  }
  function publish(toDraft: boolean) {
    modal.confirm({
      title: toDraft ? "加入当前草稿" : "确认加入" + scope,
      content:
        "已选 " +
        selected.length +
        " 道。未入库的题目将保存到" +
        scope +
        (admin ? "，本机构教师均可使用" : "") +
        (toDraft ? "，并加入当前草稿" : "") +
        "。请确认题干、配图和答案无误。",
      okText: "确认加入",
      cancelText: "取消",
      async onOk() {
        save(true);
        try {
          const result = await api("/author-questions", {
            items: selected.map(
              ({ job, index, stem, options, answer, analysis }) => ({
                job,
                index,
                stem,
                options,
                answer,
                analysis,
              }),
            ),
            ...(toDraft
              ? { draft: { id: current.id, version: current.version } }
              : {}),
          });
          done(result.draft);
          show((old) =>
            old.map((x) =>
              x.selected ? { ...x, selected: false, saved: true } : x,
            ),
          );
          notice.success(toDraft ? "已加入当前草稿" : "已加入" + scope);
        } catch (e) {
          warn(e);
        } finally {
          save(false);
        }
      },
    });
  }
  const unresolved = progress?.state === "failed" && progress.replace < 0;
  const locked = disabled || unresolved || progress?.state === "cancelled";
  return (
    <div className="authorGrid">
      {modalHolder}
      {noticeHolder}
      <section className="panel">
        <div className="line">
          <h3>命题设置</h3>
          <small>人教版 · 物理</small>
        </div>
        <fieldset disabled={disabled} className="authorScroll">
          <div className="authorPair">
            <label>
              学段
              <select
                value={form.stage}
                onChange={(e) => changeRange(e.target.value)}
              >
                {options(stages)}
              </select>
            </label>
            <label>
              年级
              <select
                value={form.grade}
                onChange={(e) => changeRange(form.stage, e.target.value)}
              >
                {options(grades)}
              </select>
            </label>
          </div>
          <label>
            教材
            <select
              value={form.book}
              onChange={(e) =>
                changeRange(form.stage, form.grade, e.target.value)
              }
            >
              {options(
                books.filter((v) => v.grade === form.grade).map((v) => v.book),
              )}
            </select>
          </label>
          <label>
            章节范围
            <Select
              aria-label="章节范围"
              mode="multiple"
              placeholder="选择章节，可多选"
              value={form.chapters}
              options={[...new Set(pool.map((x) => x.chapter))].map(
                (value) => ({ value, label: value }),
              )}
              onChange={(chapters) =>
                patch({
                  chapters,
                  codes: form.codes.filter((c) =>
                    pool.some(
                      (x) => x.value === c && chapters.includes(x.chapter),
                    ),
                  ),
                })
              }
            />
          </label>
          <div className="line">
            <small>知识点</small>
            <button
              className="link"
              disabled={!points.length || points.length > 60}
              onClick={() => patch({ codes: points.map((x) => x.value) })}
            >
              全选
            </button>
          </div>
          <Select
            mode="multiple"
            aria-label="知识点"
            maxCount={60}
            maxTagCount={4}
            optionFilterProp="label"
            placeholder="搜索并选择知识点"
            value={form.codes}
            options={points}
            onChange={(codes) => patch({ codes })}
          />
          <div className="line">
            <b>题型配置</b>
            <button
              className="link"
              disabled={total >= 10 || form.specs.length >= 10}
              onClick={() =>
                patch({
                  specs: [...form.specs, { ...defaults().specs[0], count: 1 }],
                })
              }
            >
              ＋ 添加题型
            </button>
          </div>
          <div className="authorSpec">
            {["题型", "难度", "数量", "分值"].map((x) => (
              <small key={x}>{x}</small>
            ))}
          </div>
          {form.specs.map((s, i) => {
            const change = (p) =>
              patch({
                specs: form.specs.map((x, j) => (i === j ? { ...x, ...p } : x)),
              });
            return (
              <div key={i} className="authorSpec">
                <select
                  aria-label="题型"
                  value={s.kind}
                  onChange={(e) =>
                    change({
                      kind: e.target.value,
                      points: [3, 4, 2, 2, 6, 8, 4, 5, 10][
                        bankKinds.indexOf(e.target.value)
                      ],
                    })
                  }
                >
                  {options(bankKinds)}
                </select>
                <select
                  aria-label="难度"
                  value={s.level}
                  onChange={(e) => change({ level: e.target.value })}
                >
                  {options(levels)}
                </select>
                {["count", "points"].map((k) => (
                  <input
                    key={k}
                    aria-label={k === "count" ? "数量" : "分值"}
                    type="number"
                    min="1"
                    max={k === "count" ? 10 : 100}
                    value={s[k] || ""}
                    onChange={(e) => change({ [k]: +e.target.value })}
                  />
                ))}
                <button
                  aria-label="删除题型"
                  disabled={form.specs.length === 1}
                  className="link"
                  onClick={() =>
                    patch({ specs: form.specs.filter((_, j) => j !== i) })
                  }
                >
                  ×
                </button>
              </div>
            );
          })}
          <div className="authorSum">
            共 {total} 道题　合计{" "}
            {form.specs.reduce((a, x) => a + x.count * x.points, 0)}{" "}
            分　每批最多 10 道
          </div>
          <div className="authorPair">
            <label>
              配图要求
              <select
                value={form.drawing}
                onChange={(e) => patch({ drawing: e.target.value })}
              >
                {options(["自动判断", "必须配图", "无需配图"])}
              </select>
            </label>
            <label>
              命题技能
              <select
                value={skill?.id || ""}
                onChange={(e) =>
                  patch({ skill: e.target.value, chapters: [], codes: [] })
                }
              >
                {!skill && <option value="">暂无可用技能</option>}
                {skills.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {!loading && !pool.length && (
            <p>请确认 AI 出题 V0.4 已启用并绑定本册物理知识库。</p>
          )}
          <label>
            补充要求
            <textarea
              rows={3}
              value={form.prompt}
              placeholder="例如，结合生活实际，避免直接套用公式。"
              onChange={(e) => patch({ prompt: e.target.value })}
            />
          </label>
        </fieldset>
        <div className="row">
          <button disabled={disabled} onClick={() => set(defaults())}>
            重置
          </button>
          <button
            className="active"
            style={{ flex: 1 }}
            disabled={disabled || !skill}
            onClick={start}
          >
            <Sparkles size={16} /> {busy ? "生成中…" : "开始出题"}
          </button>
        </div>
      </section>
      <section className="panel">
        <div className="line">
          <h3>
            生成结果 <small>共 {rows.length} 道</small>
          </h3>
          <div className="row">
            <button disabled={disabled} onClick={openHistory}>
              <History size={15} /> 生成历史
            </button>
            <button
              disabled={disabled || !rows.length}
              onClick={() =>
                modal.confirm({
                  title: "清空当前结果？",
                  content: "历史任务仍可查看，未保存的编辑将丢失。",
                  okText: "清空",
                  cancelText: "取消",
                  onOk() {
                    show([]);
                    report(undefined);
                  },
                })
              }
            >
              清空结果
            </button>
          </div>
        </div>
        {progress && progress.state !== "succeeded" && (
          <div className="authorSum">
            {status(progress)}{" "}
            {busy && <small>可切换页面，任务将在后台继续</small>}
            {progress.state === "failed" && (
              <button disabled={disabled} onClick={retry}>
                继续生成
              </button>
            )}
            {busy && (
              <progress
                max={progress.total || 1}
                value={progress.partial?.length || 0}
              />
            )}
          </div>
        )}
        <div className="authorScroll">
          {!rows.length && !busy && (
            <div className="authorEmpty">
              <Sparkles size={32} />
              <h3>暂无候选题</h3>选择命题范围后开始出题，或从生成历史恢复结果。
              <p>确认后保存到{scope}</p>
            </div>
          )}
          {rows.map((q, i) => (
            <article key={q.job + "-" + q.index}>
              <div className="row">
                <label>
                  <input
                    type="checkbox"
                    disabled={locked}
                    checked={q.selected}
                    onChange={(e) => modify(i, { selected: e.target.checked })}
                  />{" "}
                  第 {i + 1} 题
                </label>
                <b>{q.kind}</b>
                <small>
                  {q.level} · {q.points} 分
                </small>
                <span className="authorTag">
                  {q.saved ? "已入库" : q.edited ? "已编辑 · 待复核" : "已核验"}
                </span>
              </div>
              <small>
                {q.chapter} · {q.knowledgePoints.join("、")}
              </small>
              <div className="authorStem">
                <Stem q={{ stem: q.stem, data: q }} columns={2} />
              </div>
              <div className="row">
                <button
                  className="link"
                  onClick={() => modify(i, { open: !q.open })}
                >
                  {q.open ? "收起解析" : "查看解析"}
                </button>
                <button
                  className="link"
                  disabled={locked || q.saved}
                  onClick={() => editRow({ ...q, i })}
                >
                  编辑
                </button>
                <button
                  className="link"
                  disabled={locked}
                  onClick={() => redo(q, i)}
                >
                  重新生成
                </button>
                <button
                  className="link"
                  disabled={locked}
                  onClick={() => show(rows.filter((x) => x !== q))}
                >
                  删除
                </button>
              </div>
              {q.open && (
                <div className="authorSum">
                  {[
                    ["参考答案", q.answer],
                    ["解析", q.analysis],
                    ["命题意图", q.design],
                    ["独立解题记录", !q.edited && q.blindAnalysis],
                    ["核验结果", !q.edited && q.verification],
                  ].map(
                    ([title, text]) =>
                      text && (
                        <p key={title}>
                          <b>{title}　</b>
                          <Stem q={{ stem: text }} />
                        </p>
                      ),
                  )}
                </div>
              )}
            </article>
          ))}
        </div>
        <div className="row">
          <label>
            <input
              type="checkbox"
              disabled={locked || !rows.length}
              checked={!!rows.length && rows.length === selected.length}
              onChange={(e) =>
                show(rows.map((x) => ({ ...x, selected: e.target.checked })))
              }
            />{" "}
            全选
          </label>
          <small style={{ flex: 1 }}>已选 {selected.length} 道</small>
          <button
            disabled={locked || !selected.length || !current}
            onClick={() => publish(true)}
          >
            加入当前草稿
          </button>
          <button
            className="active"
            disabled={locked || !selected.some((x) => !x.saved)}
            onClick={() => publish(false)}
          >
            加入题库
          </button>
        </div>
      </section>
      <Modal
        open={!!edit}
        title="编辑候选题"
        onCancel={() => editRow(null)}
        okText="保存修改"
        cancelText="取消"
        onOk={() => {
          if (!edit.stem.trim() || !edit.answer.trim() || !edit.analysis.trim())
            return warn(Error("请补齐题干、答案及解析"));
          modify(edit.i, { ...edit, edited: true });
          editRow(null);
        }}
      >
        {edit && (
          <div className="authorEdit">
            {[
              ["stem", "题干"],
              ["options", "选项"],
              ["answer", "参考答案"],
              ["analysis", "解题分析"],
            ].map(([k, t]) => (
              <label key={k}>
                {t}
                <textarea
                  rows={3}
                  value={edit[k]}
                  onChange={(e) => editRow({ ...edit, [k]: e.target.value })}
                />
              </label>
            ))}
          </div>
        )}
      </Modal>
      <Drawer
        title="生成历史 · 最近 50 次"
        open={!!history}
        onClose={() => list(undefined)}
      >
        {!history?.length && "暂无命题任务"}
        {history?.map((h) => (
          <div className="authorRecord" key={h.id}>
            <small>
              {h.created.replace("T", " ").slice(0, 19)} · {h.config.stage}
            </small>
            <p>
              {h.config.bankPlan.specs
                .map((x) => x.kind + " × " + x.count)
                .join("、")}
            </p>
            <div className="line">
              <small>
                {
                  {
                    queued: "排队中",
                    running: "生成中",
                    failed: "失败",
                    succeeded: "已完成",
                    cancelled: "已取消",
                  }[h.state]
                }
              </small>
              <button
                disabled={h.state === "cancelled"}
                onClick={() => run(h.config, h.id)}
              >
                {h.state === "succeeded" ? "恢复结果" : "查看任务"}
              </button>
            </div>
          </div>
        ))}
      </Drawer>
    </div>
  );
}
