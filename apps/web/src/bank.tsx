import {
  Eye,
  Search,
  ShoppingCart,
  RotateCw,
  Download,
  Check,
} from "lucide-react";
import "./bank.css";
import {AuthorPanel} from "./authorPanel";
import {
  bankKinds,
  BookFields,
  importedCatalog,
  initialQuery,
} from "./bankCatalog";
import {
  PointInput,
  QuestionFilters,
  matchProposal,
  rangeError,
  selectionParams,
} from "./questionFilters";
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
  Downloads,
  levels,
  defaults,
  blank,
  task,
  warn,
  base,
} from "./shared";

export const qfields = [
  ["book", "", "questionBook"],
  ["kind", "题型", bankKinds, 1],
  ["level", "难度", levels, 1],
  ["points", "建议分值", "number", 1],
  ["difficulty_value", "难度系数（0–1，可留空）", "number"],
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
        kind: q.kind === "应用题" ? "综合题" : q.kind || defaults.kind,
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
          <div className="row">
            <small>知识点</small>
            <PointInput
              edit
              value={v}
              change={(patch) => set({ ...v, ...patch })}
            />
          </div>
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
          {v.unplaced?.length > 0 && (
            <p>
              原文件未标明以下图片的位置，请将标记复制到题干或选项的对应位置。
              {v.unplaced.map((n: string) => "【题图" + n + "】").join(" ")}
            </p>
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
  const [busy, setBusy] = useState(false);
  const selected = list.filter((x) => !x.result && x.indices.length);
  async function submitSelected() {
    if (busy) return;
    setBusy(true);
    try {
      const batches = selected.map(
        ({ id, indices, grade, book, chapter, overwrite }) => ({
          id,
          indices,
          grade,
          book,
          chapter,
          overwrite,
        }),
      );
      const results = await api("/admin/imports/commit", { batches });
      set((xs) =>
        xs.map((x) => (results[x.id] ? { ...x, result: results[x.id] } : x)),
      );
      done();
    } catch (error) {
      warn(error);
    } finally {
      setBusy(false);
    }
  }
  async function add(files: FileList) {
    setBusy(true);
    try {
      for (const f of Array.from(files)) {
        const form = new FormData();
        form.append("file", f);
        const r = await api("/admin/imports", form);
        set((x) => [
          ...x,
          {
            ...r,
            name: f.name,
            ...importedCatalog(r.meta?.pageTitle),
            indices: r.items
              .filter((i) => i.state === "新增")
              .map((i) => i.index),
          },
        ]);
      }
    } catch (error) {
      warn(error);
    } finally {
      setBusy(false);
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
      <fieldset
        disabled={busy}
        style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}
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
                  已录入 {x.result.count} 道公共题，异常行{" "}
                  {x.result.errors.join(",") || "无"}
                  {x.result.pending > 0 && (
                    <span>
                      其中 {x.result.pending}{" "}
                      道含图题已加入后台下载。当前页会自动更新，下载失败可在题目卡片补图。
                    </span>
                  )}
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
                  <div className="row bookFields">
                    <BookFields
                      importing
                      value={x}
                      change={(patch) => update({ ...x, ...patch })}
                    />
                  </div>
                  <p>提交时将按学段匹配知识点，自动创建未收录的名称。</p>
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
                          {r.level} · 系数 {r.difficulty_value ?? "未知"} ·{" "}
                          {r.knowledgePoints?.join("、") || "知识点待补齐"}　
                          {r.stem?.slice(0, 32)}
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
                </>
              )}
            </section>
          );
        })}
      </fieldset>
      {selected.length > 0 && (
        <div className="actions">
          <button
            className="primary"
            disabled={
              busy || selected.some((x) => !x.book || !x.grade || !x.chapter)
            }
            onClick={submitSelected}
          >
            {busy
              ? "处理中…"
              : (selected.length > 1 ? "合并打乱提交 " : "提交 ") +
                selected.reduce((n, x) => n + x.indices.length, 0) +
                " 道"}
          </button>
        </div>
      )}
    </Modal>
  );
}
function StudentPicker({ students, choose, close }: any) {
  const [key, set] = useState("");
  const [paperName, setPaperName] = useState("");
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
      <label>
        试卷名称（选填）
        <input
          className="wide"
          placeholder="例如：八上测验"
          value={paperName}
          onChange={(e) => setPaperName(e.target.value)}
          style={{ marginBottom: 12 }}
        />
      </label>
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
          <button key={s.id} onClick={() => choose(s, paperName.trim())}>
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
function AI({ cart, apply, catalog, students, saving }: any) {
  const [prompt, setPrompt] = useState(""),
    [busy, wait] = useState(false),
    [result, show] = useState<any>();
  function edit(value: string) {
    setPrompt(value);
    show(null);
  }
  async function generate() {
    wait(true);
    show(null);
    try {
      const textbooks = catalog.filter((x) => x.kind === "教材");
      const books = Object.fromEntries(
        textbooks.map((x) => [
          x.name,
          catalog
            .filter((ch) => ch.kind === "章节" && ch.parent === x.id)
            .reverse()
            .map((ch) => ch.name),
        ]),
      );
      const fallback =
        textbooks.find(
          (x) =>
            prompt.includes(x.name) ||
            prompt.includes(x.name.replace(/^人教版/, "")),
        ) ||
        textbooks.find((x) => x.name === defaults.book) ||
        textbooks[0];
      if (!fallback) throw Error("请先在知识库维护教材和章节");
      let avoid;
      let instructions = prompt.trim();
      if (
        /排除|避开|避让|不重复/.test(prompt) &&
        /试卷|做过|近五|近5/.test(prompt)
      ) {
        const matches = students.filter(
          (x) =>
            instructions.includes(x.name) ||
            (x.number && instructions.includes(x.number)),
        );
        if (matches.length !== 1)
          throw Error("请写明唯一的学生姓名或编号，以排除该生近五份试卷");
        avoid = matches[0].id;
        instructions = instructions.replaceAll(matches[0].name, "该生");
        if (matches[0].number)
          instructions = instructions.replaceAll(matches[0].number, "该生");
        instructions += "（该生近五份试卷由系统排除。）";
      }
      const r = await task({
        feature: "组卷",
        stage: fallback.stage,
        book: fallback.name,
        directory: books[fallback.name],
        books,
        prompt: instructions,
      });
      if (r.unsupported?.length)
        throw Error("请调整暂时无法满足的要求：" + r.unsupported);
      const book = textbooks.find((x) => x.name === (r.book || fallback.name));
      if (
        !book ||
        !Array.isArray(r.chapters) ||
        r.chapters.some((x) => !books[book.name].includes(x))
      )
        throw Error("未匹配到教材章节，请在描述中写明册别和章节名称。");
      if (
        (r.level && !levels.includes(r.level)) ||
        (r.scope && !["公共", "私有"].includes(r.scope))
      )
        throw Error("请明确题库来源或难度。");
      const types = [...bankKinds, "应用题"];
      const counts = r.counts || {};
      if (
        !Object.values(counts).some((n) => Number(n) > 0) ||
        Object.entries(counts).some(
          ([k, n]) =>
            !types.includes(k) ||
            !Number.isInteger(n) ||
            Number(n) < 0 ||
            Number(n) > 100,
        )
      )
        throw Error("请说明题型和题数，每种题型最多 100 道。");
      const standard = {
        单选题: 3,
        多选题: 3,
        填空题: 4,
        实验题: 13,
        应用题: 9,
      };
      const points = Object.fromEntries(
        types.map((k) => [k, r.points?.[k] ?? standard[k] ?? 5]),
      );
      if (
        types.some(
          (k) =>
            counts[k] &&
            (!Number.isFinite(points[k]) ||
              points[k] <= 0 ||
              points[k] > 1000 ||
              !/^\d+(\.\d{1,2})?$/.test(String(points[k]))),
        )
      )
        throw Error("请写明有效的每题分值，最多保留两位小数。");
      const req = await matchProposal(
        {
          grade: book.grade,
          book: book.name,
          scope: r.scope || "",
          level: r.level || "",
          chapters: [],
          avoid,
        },
        r,
      );
      if (!req.chapters.length && !req.selectedPoints?.length)
        throw Error("请在描述中补充章节、知识点或明确指定全册。");
      const match = await api("/compose", {
        ...selectionParams(req),
        counts,
        points,
        locked: cart.filter((q) => q.locked),
      });
      show({ ...match, cart, req });
      if (Object.keys(match.missing).length)
        warn("题库数量不足，" + Object.entries(match.missing)
          .map(([k, n]) => k + "缺 " + n + " 道").join("，") + "。请调整要求后重新生成。");
    } catch (e) {
      warn(e.message || "生成失败，请重试");
    } finally {
      wait(false);
    }
  }
  const valid = result && result.cart === cart;
  return (
    <section className="panel aiCompose">
      <h3 className="banner">描述你想出的试卷</h3>
      <p>
        写明教材、章节、题型和数量，也可以指定难度和分值。只从有权限的题库选题。
      </p>
      <textarea
        aria-label="组卷要求"
        style={{ width: "100%", lineHeight: 1.7, padding: 14 }}
        rows={5}
        value={prompt}
        disabled={busy}
        onChange={(e) => edit(e.target.value)}
      />
      <button
        className="primary"
        style={{ marginBlock: 16 }}
        disabled={busy || saving || !prompt.trim()}
        onClick={generate}
      >
        {busy ? "正在解析要求并匹配题库…" : "生成选题方案"}
      </button>
      {result && !valid && <p>当前草稿已变化，请重新生成。</p>}
      {valid && (
        <>
          <h3>
            选题方案 · {result.items.length} 道 ·{" "}
            {Number(
              result.items
                .reduce((sum, q) => sum + Number(q.points), 0)
                .toFixed(2),
            )}{" "}
            分
          </h3>
          <p>
            {[
              result.req.book,
              ...result.req.chapters,
              result.req.scope,
              result.req.level,
              result.req.avoid ? "已排除该生近五份试卷" : "",
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {result.items.map((q, i) => (
            <article
              key={q.id}
              style={{ borderTop: "1px solid #dfe6ef", paddingBlock: 14 }}
            >
              <small>
                {i + 1}. {q.kind} · {q.points} 分 · {q.level} · {q.chapter}{" "}
                {q.locked ? " · 已锁定" : ""} {q.knowledgePoints?.join("、")}
              </small>
              <Stem q={q} columns />
            </article>
          ))}
          {result.items.length > 0 && !Object.keys(result.missing).length && (
            <>
              <p>
                确认后
                {cart.length
                  ? "替换当前草稿中的题目，保留锁题"
                  : "写入当前草稿"}
                。预览并定稿后才会创建考试记录。
              </p>
              <button
                className="primary"
                disabled={saving}
                onClick={() => apply(result.items).catch(warn)}
              >
                确认组卷
              </button>
            </>
          )}
        </>
      )}
    </section>
  );
}
function useBankPage(path: string, version: number) {
  const [page, setPage] = useState<any>();
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    setPage(undefined);
    async function load() {
      try {
        const result = await api(path);
        if (!active) return;
        setPage(result);
        if (result.items.some((q: any) => q.state === "importing")) {
          timer = window.setTimeout(load, 3000);
        }
      } catch (error) {
        if (active) warn(error);
      }
    }
    if (path) void load();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [path, version]);
  return page;
}

export function Bank({ nav, go, admin, students, authorWork }: any) {
  const [v, refresh] = useState(0),
    [draftRevision, refreshDrafts] = useState(0),
    [mode, switchTo] = useState(nav.tab || (!nav.id && authorWork.returnHere.current ? "AI 出题" : "手动组卷")),
    [query, filter] = useState<any>(initialQuery),
    [edit, setEdit] = useState<any>(),
    [dialog, open] = useState(""),
    [who, choose] = useState<any>(),
    [current, set] = useState<any>(),
    [saving, wait] = useState(false),
    [removed, restore] = useState<any[]>([]);
  useEffect(() => {
    authorWork.returnHere.current = mode === "AI 出题" && !!(authorWork.busy || authorWork.progress || authorWork.rows.length);
  }, [mode, authorWork.busy, authorWork.progress, authorWork.rows.length]);
  const [search, setSearch] = useState(false);
  const params = new URLSearchParams(selectionParams(query));
  const data = useBankPage(rangeError(query) ? "" : "/questions?" + params, v),
    catalog = useData("/catalog", v) || [],
    drafts = useData("/drafts", v + draftRevision),
    papers = useData("/papers", v) || [];
  useEffect(() => {
    if (drafts && !current) {
      const selected = nav.id ? drafts.find((d) => d.id === nav.id) : drafts[0];
      if (!nav.id || selected) set(selected || { data: blank });
    }
  }, [drafts]);
  const d = current?.data || blank,
    items = d.items,
    total = Number(items.reduce((a, q) => a + Number(q.points), 0).toFixed(2));
  if (nav.id && !current)
    return <Empty>{drafts ? "指定草稿已关闭或不可用" : "正在加载草稿…"}</Empty>;
  const reviewDraft = items.some(q => q.data?.mistake);
  const previewName = who?.paperName ? who.name + " · " + who.paperName : d.title;
  const colors = ["#37b59c", "#eeb459", "#e37d74"],
    counts = levels.map(
      (level) => items.filter((q) => q.level === level).length,
    );
  const done = () => refresh((x) => x + 1);
  async function save(changes: any, undoItems: any[] = []) {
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
      if (changes.items) restore(undoItems);
      // Keep the question list mounted while updating the manual selection.
      if (mode === "手动组卷" && changes.items) refreshDrafts((x) => x + 1);
      else done();
    } finally {
      wait(false);
    }
  }
  function updateItems(items) {
    save({ items });
  }
  function move(from: number, to: number) {
    if (
      saving ||
      !items[to] ||
      items[from].kind !== items[to].kind ||
      items[from].locked ||
      items[to].locked
    )
      return;
    const next = [...items];
    next.splice(to, 0, next.splice(from, 1)[0]);
    updateItems(next);
  }
  function change(q) {
    filter({ ...query, ...q, page: q.page || 1 });
  }
  function close() {
    open("");
    choose(null);
  }
  return (
    <>
      <div className="line bankTitle">
        <h1>题库管理</h1>
        <div className="row">
          {admin && (
            <button className="active" onClick={() => open("import")}>
              <Download size={16} />
              管理员录入题
            </button>
          )}
          <button onClick={() => setEdit({})}>录入私有题</button>
        </div>
      </div>
      <Tabs
        tabs={["手动组卷", "AI 组卷", "AI 出题", "我的试卷", "当前草稿"]}
        value={mode}
        set={switchTo}
      />
      {mode === "AI 出题" ? (
        <AuthorPanel work={authorWork} admin={admin} current={current} done={(draft)=>{
          if(draft){set(draft);restore([])}
          done();
        }}/>
      ) : mode === "我的试卷" ? (
        <section className="panel">
          <h3>草稿</h3>
          {drafts?.map((x) => (
            <div className="line" key={x.id}>
              {x.data.title} · {x.data.items.length} 道
              <button
                onClick={() => {
                  set(x);
                  restore([]);
                  switchTo("手动组卷");
                }}
              >
                继续编辑
              </button>
            </div>
          ))}
          {drafts && !drafts.length && <Empty>暂无草稿</Empty>}
          <h3>已出试卷</h3>
          {papers.map((x) => (
            <div className="line" key={x.id}>
              <b>
                {x.data.title}{!x.data.paperName && " · " + x.data.name}
                <small>
                  　{x.data.date} · {x.data.items?.length ?? 0} 道
                </small>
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
                      title: (x.data.paperName || x.data.title) + " 副本",
                      student: x.data.student,
                      minutes: x.data.minutes,
                    });
                    set(draft);
                    restore([]);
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
        <div className="layout bankLayout">
          <div>
            {mode === "当前草稿" ? (
              <section className="panel draftEditor">
                <h3>排序与分值</h3>
                <p>同题型内拖动题目排序，修改分值后移开焦点自动保存。</p>
                <input
                  className="wide"
                  key={d.title}
                  defaultValue={d.title}
                  onBlur={(e) => {
                    if (e.target.value !== d.title)
                      save({ title: e.target.value });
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
                {items.map((q, i) => (
                  <div
                    key={q.id}
                    className="cartItem"
                    id={"draft-" + q.id}
                    draggable={!q.locked}
                    onDragStart={(e) =>
                      e.dataTransfer.setData("text/plain", q.id)
                    }
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      const id = e.dataTransfer.getData("text/plain"),
                        from = items.findIndex(
                          (x) =>
                            String(x.id) === id &&
                            x.kind === q.kind &&
                            !x.locked,
                        );
                      if (from >= 0) move(from, i);
                    }}
                  >
                    <div>
                      <em>{q.kind}</em> 第 {i + 1} 题　{q.stem}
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
                      {[-1, 1].map((offset) => (
                        <button
                          key={offset}
                          aria-label={offset < 0 ? "上移" : "下移"}
                          disabled={
                            saving ||
                            q.locked ||
                            items[i + offset]?.kind !== q.kind ||
                            items[i + offset]?.locked
                          }
                          onClick={() => move(i, i + offset)}
                        >
                          {offset < 0 ? "↑" : "↓"}
                        </button>
                      ))}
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
                        onClick={() =>
                          updateItems(items.filter((x) => x !== q))
                        }
                      >
                        移除
                      </button>
                    </div>
                  </div>
                ))}

                {!items.length && <Empty>暂无已选题目</Empty>}
                <button onClick={() => switchTo("手动组卷")}>继续选题</button>
              </section>
            ) : mode === "AI 组卷" ? (
              <AI
                students={students}
                cart={items}
                catalog={catalog}
                saving={saving || !current}
                apply={async (x) => {
                  await save({ items: x });
                  switchTo("当前草稿");
                }}
              />
            ) : (
              <>
                <section className="panel bankFilters">
                  <div className="row bookFields">
                    <BookFields
                      value={query}
                      change={(patch) =>
                        change({ ...patch, selectedPoints: [] })
                      }
                    />
                    <button
                      onClick={() => {
                        filter(initialQuery);
                        setSearch(false);
                      }}
                    >
                      <RotateCw size={15} />
                      重置
                    </button>
                    <div className="row bankPointSearch">
                      <span>知识点</span>
                      <PointInput value={query} change={change} />
                    </div>
                  </div>
                  {Object.entries({
                    kind: ["题型", bankKinds],
                    level: ["难度", levels],
                    scope: ["来源", ["公共", "私有"]],
                  } as Record<string, [string, string[]]>).map(
                    ([key, [label, values]]) => (
                      <div className="row" key={key}>
                        <small>{label}</small>
                        {["", ...values].map((value) => (
                          <button
                            key={value}
                            aria-pressed={(query[key] || "") === value}
                            onClick={() => change({ [key]: value })}
                          >
                            {value === "公共"
                              ? "公共题库"
                              : value === "私有"
                                ? "我的题库"
                                : value || "全部"}
                          </button>
                        ))}
                      </div>
                    ),
                  )}
                  <QuestionFilters value={query} change={change} />
                </section>
                <div className="line bankTools">
                  <small>
                    共 <b>{data?.total ?? 0}</b> 道题目
                  </small>
                  <div className="row">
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
                    <button
                      onClick={() => {
                        if (search && query.q) change({ q: "" });
                        setSearch(!search);
                      }}
                      aria-expanded={search}
                    >
                      <Search size={15} />
                      搜索题干
                    </button>
                  </div>
                </div>
                {search && (
                  <div className="row">
                    <input
                      placeholder="搜索题干"
                      value={query.q || ""}
                      onChange={(e) => change({ q: e.target.value })}
                    />
                  </div>
                )}
                {data?.items.map((q) => {
                  const chosen = items.some((x) => x.id === q.id);
                  return (
                    <article className="panel bankCard" key={q.id}>
                      <div className="row">
                        <em>{q.kind || "待判型"}</em>
                        <em data-level={q.level}>{q.level || "难度待补齐"}</em>
                        {q.difficulty_value != null && (
                          <small>系数 {q.difficulty_value}</small>
                        )}
                        <small>
                          {[q.grade, q.chapter, q.public ? "公共" : "私有"]
                            .filter(Boolean)
                            .join(" · ")}
                        </small>
                        <small style={{ marginLeft: "auto" }}>Q{q.id}</small>
                      </div>
                      {q.knowledgePoints?.length > 0 && (
                        <div className="row pointTags">
                          {q.knowledgePoints.map((name) => (
                            <span key={name}>{name}</span>
                          ))}
                        </div>
                      )}
                      <Stem q={q} columns />
                      <div className="actions">
                        {admin && q.public && q.state === "importing" && (
                          <small>题图下载中，完成后自动显示</small>
                        )}
                        {admin &&
                          q.public &&
                          q.state === "draft" &&
                          q.data?.imageUrls?.length > 0 && (
                            <button onClick={() => setEdit(q)}>
                              补齐题图 / 重试
                            </button>
                          )}
                        {!q.public && (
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
                          className={chosen ? "active" : "primary"}
                          title={chosen ? "移出试卷" : undefined}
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
                          {chosen ? (
                            <>
                              <Check size={15} />
                              已加入
                            </>
                          ) : (
                            "加入试卷"
                          )}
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
            <div className="line cartHead">
              <h3>
                <ShoppingCart size={17} />
                已选题目
              </h3>
              <div className="row">
                <button
                  disabled={saving || !items.some((q) => !q.locked)}
                  onClick={() => {
                    save({ items: items.filter((q) => q.locked) }, items);
                  }}
                >
                  {items.some((q) => q.locked) ? "清除未锁定" : "清空"}
                </button>
                {!!removed.length && (
                  <button
                    onClick={() => {
                      updateItems(removed);
                    }}
                  >
                    撤销清除
                  </button>
                )}
              </div>
            </div>
            <div className="line cartTotals">
              <div>
                <small>题目总数</small>
                <br />
                <strong>{items.length}</strong> 道
              </div>
              <div>
                <small>试卷总分</small>
                <br />
                <strong>{total}</strong> 分
              </div>
            </div>
            {[...bankKinds, "应用题"].map((kind) => {
              const group = items.filter((q) => q.kind === kind);
              return group.length ? (
                <div className="cartGroup" key={kind}>
                  <div className="line">
                    <b>{kind}</b>
                    <small>
                      {group.length} 道 ·{" "}
                      {Number(
                        group
                          .reduce((sum, q) => sum + Number(q.points), 0)
                          .toFixed(2),
                      )}{" "}
                      分
                    </small>
                  </div>
                  <div className="row">
                    {group.map((q) => (
                      <button
                        key={q.id}
                        title={q.stem}
                        onClick={() => {
                          switchTo("当前草稿");
                          requestAnimationFrame(() =>
                            document
                              .getElementById("draft-" + q.id)
                              ?.scrollIntoView({ block: "center" }),
                          );
                        }}
                      >
                        {items.indexOf(q) + 1}
                      </button>
                    ))}
                  </div>
                </div>
              ) : null;
            })}
            {!items.length && <Empty>请选择题目</Empty>}
            <div className="distribution">
              <small>难度分布</small>
              <div>
                {counts.map((n, i) => (
                  <span
                    key={i}
                    style={{
                      width: (100 * n) / (items.length || 1) + "%",
                      background: colors[i],
                    }}
                  />
                ))}
              </div>
              <div className="line">
                {levels.map((l, i) => (
                  <small key={l}>
                    <span style={{ color: colors[i] }}>● </span>
                    {l} {counts[i]}
                  </small>
                ))}
              </div>
            </div>
            <button className="wide" onClick={() => switchTo("当前草稿")}>
              排序与分值
            </button>
            <button
              className="primary wide"
              disabled={!items.length || saving || (reviewDraft && !students.some(s=>s.id===d.student))}
              onClick={() => {
                if (d.student) {
                  choose(students.find((x) => x.id === d.student));
                  open("preview");
                } else open("select");
              }}
            >
              <Eye size={16} />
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
          choose={(s, paperName) => {
            choose({ ...s, paperName });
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
                    paperName: who.paperName || undefined,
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
            <h2>{reviewDraft && !previewName.startsWith("错题复查") ? "错题复查 · " + previewName : previewName}</h2>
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
