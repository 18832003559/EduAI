import React, { useState, useEffect } from "react";
import { Modal, Pagination, message } from "antd";
import {
  api,
  useData,
  Fields,
  FormBox,
  Sel,
  Tabs,
  FileInput,
  Empty,
  Stem,
  SkillPick,
  Downloads,
  grades,
  kinds,
  levels,
  defaults,
  blank,
  task,
  warn,
  base,
} from "./shared";

const common = [
  ["grade", "年级", grades, 1],
  ["book", "教材版本及册别", "text", 1],
  ["chapter", "章节", "text", 1],
];
export const qfields = [
  ...common,
  ["kind", "题型", kinds, 1],
  ["level", "难度", levels, 1],
  ["points", "建议分值", "number", 1],
  ["knowledge", "知识点"],
  ["stem", "题干（公式可用 $ 包围）", "area", 1],
  ["options", "选项", "area"],
  ["answer", "答案", "area"],
  ["analysis", "答案解析", "area"],
  ["rubric", "采分点", "area"],
];
function Edit({ q, close, done }: any) {
  const [pending, setPending] = useState(false);
  return (
    <FormBox
      title={q.id ? "编辑题目" : "录入私有题"}
      initial={{
        ...defaults,
        ...q,
        ...q.data,
        id: q.id,
        version: q.version,
        public: false,
        points: q.data?.points || 3,
      }}
      fields={qfields}
      close={close}
      submit={async (b) => {
        await api("/questions", b);
        done();
      }}
    >
      {(v, set) => (
        <>
          <FileInput
            onFile={(f) =>
              set({
                ...v,
                file: f.id,
                pages: f.pages,
                stem: f.pages.join("\n").trim() || v.stem,
              })
            }
          />
          {v.pages?.length > 0 && (
            <label>
              选择原页提取文字
              <Sel
                options={v.pages.map((_, i) => ({
                  id: String(i + 1),
                  name: "第 " + (i + 1) + " 页",
                }))}
                value={v.page}
                onChange={(page) =>
                  set({ ...v, page, stem: v.pages[Number(page) - 1] || "" })
                }
              />
            </label>
          )}
          {v.file && (
            <a target="_blank" href={base + "/files/" + v.file + "/download"}>
              查看原件 · 图片及扫描件请识题或手工补录
            </a>
          )}
          <div className="row">
            {["识题", "生成答案"].map((feature) => (
              <button
                key={feature}
                type="button"
                disabled={pending}
                onClick={async () => {
                  setPending(true);
                  try {
                    const r = await task({
                      feature,
                      files: v.file ? [v.file] : [],
                      page: v.page || 1,
                      prompt: [v.stem, v.options].join("\n"),
                    });
                    set({
                      ...v,
                      stem: r.stem || v.stem,
                      options: r.options || v.options,
                      answer: r.answer,
                      analysis: r.analysis,
                      rubric: r.rubric,
                      verified: false,
                    });
                  } catch (e) {
                    warn(e);
                  } finally {
                    setPending(false);
                  }
                }}
              >
                AI {feature}
              </button>
            ))}
          </div>
          {v.source?.images?.length > 0 && (
            <details>
              <summary>原始图片资源清单</summary>
              <pre>{v.source.images.join("\n")}</pre>
            </details>
          )}
          {v.imageUrls?.length > 0 && (
            <section>
              {q.public && (
                <button
                  type="button"
                  disabled={pending}
                  onClick={async () => {
                    setPending(true);
                    try {
                      const result = await api(
                        "/admin/questions/" + q.id + "/images",
                        {},
                      );
                      set({ ...v, images: { ...result, ...v.images } });
                      message.info(
                        "成功读取 " +
                          Object.keys(result).length +
                          " 张，缺失项请手工上传并核对",
                      );
                    } finally {
                      setPending(false);
                    }
                  }}
                >
                  从组卷网转存题图
                </button>
              )}
              {v.imageUrls.map((_, i) => (
                <div key={i} className="line">
                  <FileInput
                    label={"题图 " + (i + 1)}
                    onFile={(f) =>
                      set({ ...v, images: { ...v.images, [i + 1]: f.id } })
                    }
                  />
                  {v.images?.[i + 1] && (
                    <img
                      style={{ maxWidth: 180 }}
                      alt="题图"
                      src={base + "/files/" + v.images[i + 1] + "/download"}
                    />
                  )}
                </div>
              ))}
            </section>
          )}
          {v.needsImage && <p>请补齐题图与公式，确认原始题图位置。</p>}
          <label className="row">
            <input
              type="checkbox"
              checked={!!v.verified}
              onChange={(e) => set({ ...v, verified: e.target.checked })}
            />
            已核验题目和答案，允许正式出卷
          </label>
        </>
      )}
    </FormBox>
  );
}
function Importer({ close, done }: any) {
  const [list, set] = useState<any[]>([]);
  async function add(files: FileList) {
    for (const f of Array.from(files)) {
      const form = new FormData();
      form.append("file", f);
      const r = await api("/admin/imports", form);
      set((x) => [
        ...x,
        {
          ...r,
          name: f.name,
          book: "",
          grade: "",
          chapter: "",
          indices: r.items
            .filter((i) => i.state === "新增")
            .map((i) => i.index),
        },
      ]);
    }
  }
  return (
    <Modal
      title="管理员录入题 · 组卷网 JSON"
      open
      onCancel={close}
      footer={null}
      width={920}
    >
      <input
        type="file"
        multiple
        accept=".json"
        onChange={(e) => add(e.target.files)}
      />
      {list.map((x, i) => {
        let update = (v: any) =>
          set((xs) => xs.map((item, j) => (i === j ? v : item)));
        return (
          <section className="panel" key={x.id}>
            <b>{x.name}</b> · 声明 {x.meta?.questionCount ?? "未知"} 道 / 实际{" "}
            {x.items.length} 道<p>{x.meta?.pageTitle}</p>
            {x.result ? (
              <div className="row">
                已录入 {x.result.count} 道公共草稿，异常行{" "}
                {x.result.errors.join(",") || "无"}
                <button
                  disabled={x.undone}
                  onClick={async () => {
                    await api("/admin/imports/" + x.id + "/undo", {});
                    update({ ...x, undone: true });
                    done();
                  }}
                >
                  {x.undone ? "已撤销" : "撤销本批"}
                </button>
              </div>
            ) : (
              <>
                <Fields value={x} set={update} fields={common} />
                <div className="scroll">
                  {x.items.map((r) => (
                    <details key={r.index}>
                      <summary>
                        <input
                          type="checkbox"
                          disabled={["异常", "重复"].includes(r.state)}
                          checked={x.indices.includes(r.index)}
                          onChange={(e) =>
                            update({
                              ...x,
                              indices: e.target.checked
                                ? [...x.indices, r.index]
                                : x.indices.filter((n) => n !== r.index),
                            })
                          }
                        />{" "}
                        {r.index + 1} · {r.state} · {r.kind || "待补齐"}{" "}
                        {r.level} {r.stem?.slice(0, 32)}
                      </summary>
                      <Stem q={{ stem: r.stem, data: r }} />
                      <p>
                        原答案 {r.previous?.data.answer}　导入答案{" "}
                        {r.answer || "缺失"}
                      </p>
                      <p>{r.analysis}</p>
                    </details>
                  ))}
                </div>
                <label>
                  <input
                    type="checkbox"
                    checked={!!x.overwrite}
                    onChange={(e) =>
                      update({ ...x, overwrite: e.target.checked })
                    }
                  />
                  允许所选变更题生成新版本
                </label>
                <button
                  className="primary"
                  onClick={async () => {
                    const result = await api(
                      "/admin/imports/" + x.id + "/commit",
                      { ...x, items: undefined, meta: undefined },
                    );
                    update({ ...x, result });
                    done();
                  }}
                >
                  提交 {x.indices.length} 道
                </button>
              </>
            )}
          </section>
        );
      })}
    </Modal>
  );
}
function StudentPicker({ students, choose, close }: any) {
  const [key, set] = useState("");
  const matches = students.filter((s) =>
    (s.name + s.number).toLowerCase().includes(key.trim().toLowerCase()),
  );
  return (
    <Modal
      open
      title="要给哪个学生出卷？"
      footer={null}
      onCancel={close}
      width={430}
    >
      <input
        className="wide"
        autoFocus
        placeholder="搜索学生姓名或编号"
        value={key}
        onChange={(e) => set(e.target.value)}
      />
      <div className="names">
        {!matches.length && <Empty>没有匹配的学生</Empty>}
        {matches.map((s) => (
          <button key={s.id} onClick={() => choose(s)}>
            {s.name}
            <small>
              {s.number} · {s.grade}
            </small>
          </button>
        ))}
      </div>
    </Modal>
  );
}
function AI({ cart, apply, catalog, students }: any) {
  const [req, set] = useState<any>({
    grade: defaults.grade,
    book: defaults.book,
    prompt:
      "八年级上册第一章到第五章，10 道单选题、3 道填空题、1 道实验题、5 道应用题",
    counts: [10, 0, 3, 1, 5],
    points: [3, 3, 4, 13, 9],
    chapters: [],
  });
  const [busy, wait] = useState(false),
    [result, show] = useState<any>();
  const directory = catalog
    .filter(
      (x) =>
        x.kind === "章节" &&
        catalog.find((c) => c.id === x.parent)?.name === req.book,
    )
    .reverse()
    .map((x) => x.name);
  async function parse() {
    wait(true);
    try {
      let r = await task({
        ...req,
        stage: req.grade.startsWith("高") ? "高中" : "初中",
        feature: "组卷",
        directory,
      });
      if (
        !Array.isArray(r.chapters) ||
        !r.chapters.length ||
        r.chapters.some((x) => !directory.includes(x))
      )
        throw Error("请确认教材及章节范围");
      set({
        ...req,
        counts: kinds.map((k) => r.counts[k] || 0),
        chapters: r.chapters,
      });
      show(null);
    } finally {
      wait(false);
    }
  }
  return (
    <section className="panel">
      <h3>用一句话描述试卷</h3>
      <Fields
        fields={[...common.slice(0, 2), ["prompt", "组卷要求", "area"]]}
        value={req}
        set={(x) => {
          set({ ...x, chapters: x.book === req.book ? req.chapters : [] });
          show(null);
        }}
      />
      <div className="row">
        <SkillPick
          value={req.skill}
          feature="组卷"
          set={(skill) => set({ ...req, skill })}
        />
        <button onClick={parse} disabled={busy}>
          {busy ? "解析中…" : "AI 解析要求"}
        </button>
      </div>
      <h3>确认选题范围</h3>
      <div className="row">
        {[
          ["scope", "全部题库", ["公共", "私有"]],
          ["level", "难度自动搭配", levels],
          [
            "avoid",
            "排除该生近五份试卷",
            students.map((x) => ({
              id: x.id,
              name: x.name + " · " + x.number,
            })),
          ],
        ].map(([key, label, options]: any) => (
          <Sel
            key={key}
            options={options}
            placeholder={label}
            value={req[key]}
            onChange={(value) => {
              set({ ...req, [key]: value });
              show(null);
            }}
          />
        ))}
      </div>
      <div className="row">
        {directory.map((ch) => (
          <button
            key={ch}
            className={req.chapters.includes(ch) ? "active" : ""}
            onClick={() => {
              show(null);
              set({
                ...req,
                chapters: req.chapters.includes(ch)
                  ? req.chapters.filter((x) => x !== ch)
                  : [...req.chapters, ch],
              });
            }}
          >
            {ch}
          </button>
        ))}
      </div>
      {kinds.map((k, i) => (
        <div className="line" key={k}>
          {k}
          <div>
            {["counts", "points"].map((key, j) => (
              <span key={key}>
                <input
                  className="num"
                  type="number"
                  min={0}
                  value={req[key][i]}
                  onChange={(e) => {
                    show(null);
                    set({
                      ...req,
                      [key]: req[key].map((v, n) =>
                        n === i ? Number(e.target.value) : v,
                      ),
                    });
                  }}
                />
                {j ? " 分 / 题" : " 道　"}
              </span>
            ))}
          </div>
        </div>
      ))}
      <div className="line">
        <b>
          共 {req.counts.reduce((a, b) => a + b, 0)} 题 ·{" "}
          {req.counts.reduce((a, b, i) => a + b * req.points[i], 0)} 分
        </b>
        <button
          className="primary"
          disabled={!req.chapters.length}
          onClick={async () =>
            show(
              await api("/compose", {
                ...req,
                counts: Object.fromEntries(
                  kinds.map((k, i) => [k, req.counts[i]]),
                ),
                points: Object.fromEntries(
                  kinds.map((k, i) => [k, req.points[i]]),
                ),
                locked: cart.filter((q) => q.locked),
              }),
            )
          }
        >
          按范围匹配题库
        </button>
      </div>
      {result && (
        <>
          <p>
            {Object.entries(result.distribution || {})
              .map(([k, v]) => k + " " + v + " 道")
              .join(" · ")}
            　匹配 {result.items.length} 道。
            {Object.entries(result.missing)
              .map(([k, n]) => k + " 缺 " + n + " 道")
              .join("，")}
          </p>
          {result.items.map((q) => (
            <p key={q.id}>
              {cart.some((x) => x.id === q.id) ? "保留" : "新增"} ·{" "}
              {q.stem.slice(0, 45)}
            </p>
          ))}
          <button
            disabled={!!Object.keys(result.missing).length}
            onClick={() => apply(result.items)}
          >
            确认替换已选栏
          </button>
        </>
      )}
    </section>
  );
}
export function Bank({ nav, go, admin, students }: any) {
  const [v, refresh] = useState(0),
    [mode, switchTo] = useState("手动组卷"),
    [query, filter] = useState<any>({ page: 1 }),
    [edit, setEdit] = useState<any>(),
    [dialog, open] = useState(""),
    [who, choose] = useState<any>(),
    [current, set] = useState<any>(),
    [saving, wait] = useState(false),
    [removed, restore] = useState<any[]>([]);
  const params = new URLSearchParams(query);
  const data = useData("/questions?" + params, v),
    catalog = useData("/catalog", v) || [],
    drafts = useData("/drafts", v),
    papers = useData("/papers", v) || [];
  useEffect(() => {
    if (drafts && !current)
      set(drafts.find((d) => d.id === nav.id) || drafts[0] || { data: blank });
  }, [drafts]);
  const d = current?.data || blank,
    items = d.items,
    total = Number(items.reduce((a, q) => a + Number(q.points), 0).toFixed(2));
  const done = () => refresh((x) => x + 1);
  async function save(changes: any) {
    if (saving) return;
    wait(true);
    try {
      const next = await api("/drafts", {
        ...d,
        ...changes,
        id: current?.id,
        version: current?.version,
      });
      set(next);
      done();
    } finally {
      wait(false);
    }
  }
  function updateItems(items) {
    save({ items });
  }
  function change(q) {
    filter({ ...query, ...q, page: q.page || 1 });
  }
  function close() {
    open("");
    choose(null);
  }
  const books = catalog.filter(
    (x) => x.kind === "教材" && (!query.grade || x.grade === query.grade),
  );
  const chapters = catalog.filter(
    (x) =>
      x.kind === "章节" &&
      (!query.book ||
        catalog.find((c) => c.id === x.parent)?.name === query.book),
  );
  return (
    <>
      <div className="line">
        <Tabs
          tabs={["手动组卷", "AI 组卷", "我的试卷"]}
          value={mode}
          set={switchTo}
        />
        <div className="row">
          {admin && (
            <button onClick={() => open("import")}>管理员录入题</button>
          )}
          <button className="primary" onClick={() => setEdit({})}>
            ＋ 录入题目
          </button>
        </div>
      </div>
      {mode === "我的试卷" ? (
        <section className="panel">
          <h3>草稿</h3>
          {drafts?.map((x) => (
            <div className="line" key={x.id}>
              {x.data.title} · {x.data.items.length} 道
              <button
                onClick={() => {
                  set(x);
                  switchTo("手动组卷");
                }}
              >
                继续编辑
              </button>
            </div>
          ))}
          <h3>已出试卷</h3>
          {papers.map((x) => (
            <div className="line" key={x.id}>
              <b>
                {x.data.title} · {x.data.name}
              </b>
              <Downloads id={x.id} />
              <button onClick={() => go("学生管理", x.student, "考试记录")}>
                {x.status}
              </button>
              {!x.data.external && (
                <button
                  onClick={async () => {
                    const draft = await api("/drafts", {
                      items: x.data.items,
                      title: x.data.title + " 副本",
                      student: x.data.student,
                      minutes: x.data.minutes,
                    });
                    set(draft);
                    switchTo("手动组卷");
                    done();
                  }}
                >
                  复制为草稿
                </button>
              )}
            </div>
          ))}
          {!papers.length && <Empty />}
        </section>
      ) : (
        <div className="layout">
          <div>
            {mode === "AI 组卷" ? (
              <AI
                students={students}
                cart={items}
                catalog={catalog}
                apply={(x) => {
                  updateItems(x);
                  switchTo("手动组卷");
                }}
              />
            ) : (
              <>
                <section className="panel row">
                  <input
                    placeholder="搜索题干"
                    value={query.q || ""}
                    onChange={(e) => change({ q: e.target.value })}
                  />
                  {Object.entries({
                    grade: ["年级", grades],
                    book: ["教材", books.map((x) => x.name)],
                    chapter: [
                      "章节",
                      Array.from(new Set(chapters.map((x) => x.name))),
                    ],
                    level: ["难度", levels],
                    kind: ["题型", kinds],
                    scope: ["来源", ["公共", "私有"]],
                    state: [
                      "状态",
                      [
                        { id: "published", name: "已核验" },
                        { id: "draft", name: "待核验" },
                      ],
                    ],
                  }).map(([key, [label, options]]) => (
                    <Sel
                      key={key}
                      options={options}
                      placeholder={label}
                      value={query[key]}
                      onChange={(x) =>
                        change({
                          ...(key === "grade"
                            ? { book: "", chapter: "" }
                            : key === "book"
                              ? { chapter: "" }
                              : {}),
                          [key]: x,
                        })
                      }
                    />
                  ))}
                  <input
                    placeholder="搜索知识点"
                    value={query.knowledge || ""}
                    onChange={(e) => change({ knowledge: e.target.value })}
                  />
                  <button onClick={() => filter({ page: 1 })}>重置</button>
                  <button
                    disabled={saving || !data?.items.length}
                    onClick={() =>
                      updateItems([
                        ...items,
                        ...data.items
                          .filter(
                            (q) =>
                              q.state === "published" &&
                              !q.data.mistake &&
                              !items.some((x) => x.id === q.id),
                          )
                          .map((q) => ({ ...q, points: q.data.points || 3 })),
                      ])
                    }
                  >
                    全选当前页可用题
                  </button>
                </section>
                <p>共 {data?.total || 0} 道题</p>
                {data?.items.map((q) => {
                  const chosen = items.some((x) => x.id === q.id);
                  return (
                    <article className="panel" key={q.id}>
                      <div className="row">
                        <em>{q.kind || "待判型"}</em>
                        <small>
                          {q.level} · {q.grade} · {q.chapter} ·{" "}
                          {q.public ? "公共" : "私有"}{" "}
                          {q.state !== "published" ? "· 待核验" : ""}
                        </small>
                      </div>
                      <Stem q={q} />
                      <details>
                        <summary>答案与解析</summary>
                        <div className="prose">
                          {q.data.answer}
                          <br />
                          {q.data.analysis}
                        </div>
                      </details>
                      <div className="actions">
                        {q.public && q.state === "published" && (
                          <button
                            onClick={async () => {
                              await api("/questions/" + q.id + "/copy", {});
                              done();
                            }}
                          >
                            复制到私有
                          </button>
                        )}
                        {(!q.public || admin) && (
                          <>
                            <button onClick={() => setEdit(q)}>编辑</button>
                            <button
                              onClick={async () => {
                                if (confirm("确认停用本题？")) {
                                  await api(
                                    "/questions/" + q.id,
                                    undefined,
                                    "DELETE",
                                  );
                                  done();
                                }
                              }}
                            >
                              停用
                            </button>
                          </>
                        )}
                        <button
                          disabled={
                            saving ||
                            q.state !== "published" ||
                            !!q.data.mistake
                          }
                          className={chosen ? "" : "primary"}
                          onClick={() =>
                            updateItems(
                              chosen
                                ? items.filter((x) => x.id !== q.id)
                                : [
                                    ...items,
                                    { ...q, points: q.data.points || 3 },
                                  ],
                            )
                          }
                        >
                          {chosen ? "移出" : "＋ 加入已选"}
                        </button>
                      </div>
                    </article>
                  );
                })}
                {!data?.items.length && <Empty>没有匹配的题目</Empty>}
                <Pagination
                  current={query.page}
                  total={data?.total}
                  pageSize={20}
                  showSizeChanger={false}
                  onChange={(page) => change({ page })}
                />
              </>
            )}
          </div>
          <section className="panel cart">
            <div className="line">
              <h3>已选栏 · {items.length}</h3>
              <b>{total} 分</b>
            </div>
            <input
              className="wide"
              key={d.title}
              defaultValue={d.title}
              onBlur={(e) => {
                if (e.target.value !== d.title) save({ title: e.target.value });
              }}
            />
            <label>
              考试时长（分钟）
              <input
                className="num"
                type="number"
                min={1}
                key={d.minutes}
                defaultValue={d.minutes}
                onBlur={(e) => {
                  if (+e.target.value > 0 && +e.target.value !== d.minutes)
                    save({ minutes: +e.target.value });
                }}
              />
            </label>
            <div className="row">
              <button
                disabled={!items.length}
                onClick={() => {
                  restore(items);
                  updateItems(items.filter((q) => q.locked));
                }}
              >
                清除未锁定
              </button>
              {!!removed.length && (
                <button
                  onClick={() => {
                    updateItems(removed);
                    restore([]);
                  }}
                >
                  撤销清除
                </button>
              )}
            </div>
            {items.map((q, i) => (
              <div
                key={q.id}
                className="cartItem"
                draggable={!q.locked}
                onDragStart={(e) => e.dataTransfer.setData("text/plain", q.id)}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const id = e.dataTransfer.getData("text/plain"),
                    from = items.findIndex(
                      (x) => x.id === id && x.kind === q.kind && !x.locked,
                    );
                  if (from < 0 || q.locked) return;
                  const next = [...items];
                  next.splice(i, 0, next.splice(from, 1)[0]);
                  updateItems(next);
                }}
              >
                <div>
                  {i + 1}. {q.stem.slice(0, 25)}
                </div>
                <div className="row">
                  <input
                    className="num"
                    type="number"
                    key={q.points}
                    defaultValue={q.points}
                    onBlur={(e) => {
                      if (+e.target.value !== q.points)
                        updateItems(
                          items.map((x) =>
                            x.id === q.id
                              ? { ...x, points: e.target.value }
                              : x,
                          ),
                        );
                    }}
                  />
                  分
                  <button
                    onClick={() =>
                      updateItems(
                        items.map((x) =>
                          x.id === q.id ? { ...x, locked: !x.locked } : x,
                        ),
                      )
                    }
                  >
                    {q.locked ? "解锁" : "锁题"}
                  </button>
                  <button
                    disabled={q.locked}
                    onClick={() => updateItems(items.filter((x) => x !== q))}
                  >
                    移除
                  </button>
                </div>
              </div>
            ))}
            {!items.length && <Empty>从左侧选择题目</Empty>}
            <button
              className="primary wide"
              disabled={!items.length || saving}
              onClick={() => {
                if (d.student) {
                  choose(students.find((x) => x.id === d.student));
                  open("preview");
                } else open("select");
              }}
            >
              预览与出卷
            </button>
          </section>
        </div>
      )}
      {edit && <Edit q={edit} close={() => setEdit(null)} done={done} />}
      {dialog === "import" && <Importer close={close} done={done} />}
      {dialog === "select" && (
        <StudentPicker
          students={students}
          choose={(s) => {
            choose(s);
            open("preview");
          }}
          close={close}
        />
      )}
      {dialog === "preview" && who && (
        <Modal
          width={850}
          open
          title="试卷预览"
          onCancel={close}
          footer={
            <button
              className="primary"
              disabled={saving}
              onClick={async () => {
                wait(true);
                try {
                  await api("/drafts/" + current.id + "/finalize", {
                    studentSubjectId: who.id,
                    expectedVersion: current.version,
                  });
                  close();
                  set({ data: blank });
                  switchTo("我的试卷");
                  done();
                } finally {
                  wait(false);
                }
              }}
            >
              确认出卷
            </button>
          }
        >
          <div className="sheet">
            <h2>{d.title}</h2>
            <center>
              姓名 {who.name}　{d.minutes} 分钟　满分 {total} 分
            </center>
            {items.map((q, i) => (
              <div key={q.id}>
                {items[i - 1]?.kind !== q.kind && <h3>{q.kind}</h3>}
                {i + 1}.（{q.points} 分）
                <Stem q={q} />
              </div>
            ))}
          </div>
        </Modal>
      )}
    </>
  );
}
