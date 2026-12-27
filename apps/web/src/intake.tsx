import { Reference, ReviewAll, reviewChange, noAnswer } from "./markReview";
import React, { useState, useEffect } from "react";
import { Modal, message } from "antd";
import {
  api,
  base,
  useData,
  warn,
  scoringSkill,
  boundKnowledge,
} from "./shared";
import "./intake.css";
import "./grading.css";

const levels = {
  L5: "熟练掌握",
  L4: "基本掌握",
  L3: "部分掌握",
  L2: "尚未掌握",
  L0: "证据不足",
};
const number = (n: number) => Number(n.toFixed(2));
const label = (refs) => "第 " + refs.join("、") + " 题";
function stateLabel(state: string, mode: string) {
  if (["queued", "running"].includes(state)) return "进行中";
  if (state === "failed") return "异常";
  return mode === "read" ? "待核对" : "待归档";
}
function Scores({ r }: any) {
  return (
    <>
      <div className="di-bars">
        {r.chapters.map((c) => {
          const pct = c.checked ? Math.round((100 * c.score) / c.checked) : 0;
          return (
            <div key={c.name}>
              <span>{c.name}</span>
              <i>
                <em
                  style={{
                    width: pct + "%",
                    background: pct < 70 ? "#d38a43" : "#08766d",
                  }}
                />
              </i>
              <b>
                {c.score} / {c.checked}
              </b>
              <span>{c.checked ? pct + "%" : "待核"}</span>
              {c.checked < c.total && (
                <small>另有 {number(c.total - c.checked)} 分待核</small>
              )}
            </div>
          );
        })}
      </div>
      <p className="di-note">
        {r.lossSummary} 已核 {r.totals.checked} 分，已知失分{" "}
        {number(r.totals.checked - r.totals.score)} 分，待核{" "}
        {number(r.totals.total - r.totals.checked)} 分。得分率只按已核题目计算。
      </p>
    </>
  );
}
export function IntakeReport({ r, name, date, id, student }: any) {
  const [family, choose] = useState(false);
  const { score, total, checked } = r.totals;
  const rows: any[] = Object.values(r.evidence);
  const missed = rows.filter((q) => q.score !== q.total);
  const unmatched = rows.filter(
    (q) => !r.points.some((p) => p.refs.includes(q.no)),
  );
  const ref = React.useRef<HTMLDivElement>(null);
  function print() {
    const win = window.open("", "_blank");
    if (!win) return message.error("请允许打开打印预览");
    win.document.title = family
      ? "入学诊断 · 家长阅读版"
      : "入学诊断 · 教师专业版";
    document
      .querySelectorAll("style,link[rel=stylesheet]")
      .forEach((x) => win.document.head.appendChild(x.cloneNode(true)));
    const body = ref.current.cloneNode(true) as HTMLElement;
    body.querySelectorAll("details").forEach((x) => (x.open = true));
    win.document.body.append(body);
    Promise.all(
      Array.from(win.document.querySelectorAll("link")).map((l) =>
        l.sheet
          ? Promise.resolve()
          : new Promise((resolve) => {
              l.onload = resolve;
              l.onerror = resolve;
            }),
      ),
    ).then(() => {
      win.focus();
      win.print();
    });
  }
  const section = (i: number, title: string, content: any) => (
    <section id={"di-" + (id || "preview") + "-" + i}>
      <h2>
        <span>0{i}</span>
        {title}
      </h2>
      {content}
    </section>
  );
  return (
    <div className="di-wrap">
      <div className="di-tools row">
        {["教师专业版", "家长阅读版"].map((x, i) => (
          <button
            key={x}
            className={family === !!i ? "primary" : ""}
            onClick={() => choose(!!i)}
          >
            {x}
          </button>
        ))}
        {id && (
          <>
            <a href={base + "/reports/" + id + "/exports?family=" + family}>
              导出当前版 Word ↓
            </a>
            <button onClick={print}>打印 / 存为 PDF</button>
          </>
        )}
      </div>
      {!family && student && r.materials?.length > 0 && (
        <details className="di-materials">
          <summary>核对本次原始材料及逐题评分</summary>
          <div className="row">
            {r.materials.map((fid, i) => (
              <a
                key={fid}
                href={base + "/files/" + fid + "/download?student=" + student}
                target="_blank"
                rel="noopener"
              >
                材料 {i + 1} ↗
              </a>
            ))}
          </div>
          {rows.map((q) => (
            <details key={q.no}>
              <summary>
                第 {q.no} 题 · {q.score ?? "待核"} / {q.total} 分
              </summary>
              <p>{q.stem}</p>
              <p>学生原答：{q.answer || "未辨认"}</p>
              <p>参考答案：{q.reference || "待核实"}</p>
              <p>{q.reason}</p>
            </details>
          ))}
        </details>
      )}
      <div className="di-index">
        {(family
          ? ["整体情况", "知识掌握", "主要困难", "家庭配合"]
          : [
              "诊断概览",
              "成绩表现",
              "知识掌握",
              "问题原因",
              "典型错题",
              "教学建议",
            ]
        ).map((t, i) => (
          <button
            key={t}
            onClick={() =>
              ref.current
                .querySelectorAll("section")
                [i].scrollIntoView({ block: "start" })
            }
          >
            {i + 1}　{t}
          </button>
        ))}
      </div>
      <div className="di-report" ref={ref}>
        <div className="di-cover">
          <div>
            <small>
              入学测评　/　{family ? "家长阅读版" : "教师专业版"}　·　
              {id ? date : "待复核草稿"}
            </small>
            <h1>{name}的物理学习报告</h1>
            <div>
              {r.title}　·　{rows.length} 题
            </div>
            <div>仅依据本次试卷与作答</div>
          </div>
          <div
            className="di-score"
            style={{
              background:
                "conic-gradient(#8ae5cf " +
                (checked ? (100 * score) / checked : 0) +
                "%,#ffffff30 0)",
            }}
          >
            <b>
              {checked ? score : "待核"}
              <small>
                {checked === total
                  ? "满分 " + total
                  : "已核 " + checked + " / " + total}
              </small>
            </b>
          </div>
        </div>
        {section(
          1,
          family ? "孩子目前的学习情况" : "学情诊断概览",
          <>
            <p>{family ? r.family : r.overview}</p>
            <div className="di-cols">
              <div>
                <strong>本次表现</strong>
                {r.points.find((p) => p.status === "本次较好")?.performance ||
                  "结合下方逐题证据复核，不根据总分推断长期表现。"}
              </div>
              <div>
                <strong>优先核实</strong>
                {family ? r.concerns[0] : r.issues[0].observation}
              </div>
            </div>
            {family && <Scores r={r} />}
          </>,
        )}
        {!family && section(2, "考试成绩与表现", <Scores r={r} />)}
        {section(
          family ? 2 : 3,
          "知识点掌握情况",
          <>
            <p>
              重点分析 {r.points.length}{" "}
              个知识点。证据不足不代表没有掌握，未考到的知识点不作评价。
            </p>
            <div className="di-note">
              {Object.entries(levels).map(([k, v]) => (
                <span key={k}>
                  {!family && k + " "}
                  {v} {r.points.filter((p) => p.level === k).length}　
                </span>
              ))}
              <br />
              证据不足中，
              {["本次较好", "暴露困难", "尚不明确"]
                .map(
                  (s) =>
                    s +
                    " " +
                    r.points.filter((p) => p.level === "L0" && p.status === s)
                      .length +
                    " 项",
                )
                .join("，")}
              。
            </div>
            {r.points.map((p) => (
              <details key={p.id}>
                <summary>
                  <em>{p.level === "L0" ? p.status : levels[p.level]}</em>{" "}
                  {p.name}　
                  <small>
                    {!family && p.id + " · "}
                    {label(p.refs)}
                  </small>
                </summary>
                <p>{p.performance}</p>
                <p>{p.limit}</p>
                <strong>复核方法　</strong>
                {p.probe}
                {!family &&
                  p.refs.map((n) => (
                    <p key={n}>
                      第 {n} 题 · 原答：{r.evidence[n].answer || "未辨认"}
                    </p>
                  ))}
              </details>
            ))}
            {!!unmatched.length && (
              <p>
                {label(unmatched.map((x) => x.no))}{" "}
                未建立可靠知识点对应，保留待核。
              </p>
            )}
          </>,
        )}
        {section(
          family ? 3 : 4,
          family ? "主要困难与可能原因" : "核心问题与可能原因",
          r.issues.map((x, i) => (
            <div className="di-item" key={i}>
              <b>
                {i + 1}. {label(x.refs)}
              </b>
              {family ? (
                <p>{r.concerns[i]}</p>
              ) : (
                <>
                  <p>{x.observation}</p>
                  <p>{x.cause}</p>
                  <strong>建议核实　</strong>
                  {x.action}
                </>
              )}
            </div>
          )),
        )}
        {!family &&
          section(
            5,
            "典型错题与待核作答",
            missed.length
              ? missed.map((q) => (
                  <div className="di-item" key={q.no}>
                    <b>
                      第 {q.no} 题 · {q.chapter}　{q.score ?? "待核"} /{" "}
                      {q.total} 分
                    </b>
                    <p>{q.stem}</p>
                    <div className="di-cols">
                      <div>
                        <strong>学生作答</strong>
                        {q.answer || "未辨认"}
                      </div>
                      <div>
                        <strong>参考解法</strong>
                        {q.reference || "待核实"}
                      </div>
                    </div>
                    {q.reason}
                  </div>
                ))
              : "本次无失分题，建议换题复核。",
          )}
        {section(
          family ? 4 : 6,
          family ? "后续教学与家庭配合" : "个性化教学建议",
          r.plan.map((x, i) => (
            <div className="di-item" key={i}>
              <b>{x.title}</b>
              <p>{x.teach}</p>
              <p>
                <strong>复查标准　</strong>
                {x.goal}
              </p>
              {family ? (
                <div className="di-note">家长可以这样做　{x.home}</div>
              ) : (
                <small>对应问题 {x.issues.join("、")}</small>
              )}
            </div>
          )),
        )}
        <small>
          EduAI · 本次测评用于教学安排，后续结合独立复测调整。
          {!family &&
            "　" +
              (r.binding
                ? bindingLabel(r.binding)
                : r.intake + " · 物理知识库 " + r.knowledgeVersion)}
        </small>
      </div>
    </div>
  );
}

function Upload({ title, files, set, disabled, student, lock }: any) {
  return (
    <div>
      <label>
        {title}
        <input
          disabled={disabled}
          type="file"
          multiple
          accept="image/*,application/pdf"
          onChange={async (e) => {
            const list = Array.from(e.target.files || []);
            e.target.value = "";
            lock(true);
            const next = [...files];
            try {
              for (const file of list) {
                const form = new FormData();
                form.append("file", file);
                const f = await api("/files?student=" + student, form);
                next.push({ id: f.id, name: file.name });
                set([...next]);
              }
            } catch (e) {
              warn(e);
            } finally {
              lock(false);
            }
          }}
        />
      </label>
      {files.map((f) => (
        <div key={f.id} className="row">
          <a
            target="_blank"
            rel="noopener"
            href={base + "/files/" + f.id + "/download?student=" + student}
          >
            {f.name}
          </a>
          <button
            disabled={disabled}
            onClick={() => set(files.filter((x) => x.id !== f.id))}
          >
            移除
          </button>
        </div>
      ))}
    </div>
  );
}
export function Intake({ s, exams, close, done, legacy }: any) {
  const [paper, pick] = useState(exams[0]?.id || "external"),
    [original, setOriginal] = useState<any[]>([]),
    [answers, setAnswers] = useState<any[]>([]),
    [busy, lock] = useState(false),
    [prompt, note] = useState(""),
    [job, watch] = useState<any>(),
    [closing, setClosing] = useState(""),
    [historyVersion, refreshHistory] = useState(0),
    [historyOpen, openHistory] = useState(false),
    [source, read] = useState<any>(),
    [items, edit] = useState<any[]>([]),
    [result, show] = useState<any>(),
    [error, report] = useState(""),
    [hint, showHint] = useState(""),
    [index, jump] = useState(0);
  const box = React.useRef<HTMLDivElement>(null);
  const resources = useData("/resources");
  const [chosen, selectSkill] = useState("");
  const grading = scoringSkill(resources);
  const available = (resources || [])
    .filter((x) => x.kind === "技能" && x.data.admission && x.enabled)
    .map((x) => ({
      ...x,
      kb: resources.find(
        (k) =>
          k.kind === "知识库" &&
          k.id === String(boundKnowledge(x.data.knowledge, s.stage)) &&
          k.stage === s.stage &&
          k.enabled &&
          k.data.pointCount,
      ),
    }))
    .filter((x) => x.kb);
  const selected =
    available.find((x) => x.id === chosen) ||
    (available.length === 1 ? available[0] : undefined);
  const recent =
    useData("/students/" + s.id + "/intake-jobs", historyVersion) || [];
  const external = paper === "external";
  const pending = job && ["queued", "running"].includes(job.state);
  const review = !!source && !result;
  const disabled = busy || pending;
  useEffect(() => {
    if (!pending) return;
    let live = true,
      timer;
    async function poll() {
      try {
        const next = await api("/jobs/" + job.id);
        if (!live) return;
        watch(next);
        if (next.state === "succeeded") {
          if (next.result.intake) {
            if (!source) {
              read({
                job: next.result.source,
                binding: next.result.binding,
                files: next.result.materials,
                paper: next.result.paper,
                title: next.result.title,
              });
              edit(Object.values(next.result.evidence));
              jump(0);
            }
            show({ ...next.result, job: next.id });
          } else {
            read({ ...next.result, job: next.id });
            edit(next.result.items.map((x) => ({ ...x, reviewed: false })));
            showHint("");
            jump(0);
          }
        } else if (next.state === "failed" || next.state === "cancelled")
          report(next.error || "任务已停止");
        else timer = setTimeout(poll, 1600);
      } catch (e) {
        if (live) {
          report(e.message);
          watch(null);
        }
      }
    }
    poll();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [job?.id, pending]);
  function resume(id) {
    report("");
    watch({ id, state: "queued" });
  }
  async function dismissJob(item) {
    setClosing(item.id);
    try {
      await api("/jobs/" + item.id + "/dismiss", {});
      if (job?.id === item.id) {
        watch(null);
        report("");
      }
      refreshHistory((n) => n + 1);
    } catch (e) {
      report(e.message);
    } finally {
      setClosing("");
    }
  }
  async function run(body) {
    lock(true);
    report("");
    try {
      const j = await api("/jobs", {
        student: s.id,
        type: "入学",
        feature: "诊断",
        prompt,
        ...body,
      });
      resume(j.id);
    } catch (e) {
      report(e.message);
    } finally {
      lock(false);
    }
  }
  const at = items.length ? Math.min(index, items.length - 1) : 0;
  const q = items[at];
  function top() {
    const body = box.current?.closest(".ant-modal-body");
    if (body) body.scrollTop = 0;
  }
  useEffect(top, [review, at]);
  const num = (v) => {
    if (v == null || (typeof v === "string" && !v.trim())) return undefined;
    const n = Number(v);
    return Number.isFinite(n) ? n : undefined;
  };
  const amount = (v) => num(v) ?? 0;
  const scored = (x) => num(x?.score) != null;
  const lost = (x) => {
    const full = num(x?.total);
    const got = num(x?.score);
    return got != null && full != null && full > 0 && got < full;
  };
  const doubt = (x) => !!x?.needsReview && !x?.reviewed;
  const validAmount = (v) => /^\d+(\.\d{1,2})?$/.test(String(v ?? "").trim());
  const reviewedCount = items.filter((x) => x?.reviewed).length;
  const scoreSum = +items
    .reduce((n, x) => n + (scored(x) ? amount(x.score) : 0), 0)
    .toFixed(2);
  const totalSum = +items.reduce((n, x) => n + amount(x.total), 0).toFixed(2);
  function patch(i, v) {
    showHint("");
    edit(items.map((x, j) => (j === i ? { ...x, ...v } : x)));
  }
  function field(i, k, title, numField = false) {
    const props = {
      value: items[i]?.[k] ?? "",
      onChange: (e) => {
        patch(i, { [k]: e.target.value, reviewed: false });
      },
    };
    return (
      <label>
        {title}
        {numField ? (
          <input type="number" min={0} step=".01" {...props} />
        ) : ["stem", "answer", "reason", "reference"].includes(k) ? (
          <textarea rows={2} {...props} />
        ) : (
          <input {...props} />
        )}
      </label>
    );
  }
  function back() {
    showHint("");
    read(null);
    watch(null);
    report("");
  }
  function addItem() {
    if (items.length >= 150) {
      showHint("最多核对 150 道题");
      top();
      return;
    }
    showHint("");
    edit([...items, {}]);
    jump(items.length);
  }
  function removeItem(i) {
    showHint("");
    const next = items.filter((_, j) => j !== i);
    edit(next);
    jump(Math.min(i, Math.max(0, next.length - 1)));
  }
  function issueOf(x, i) {
    if (!x) return "";
    const no = String(x.no ?? "").trim();
    if (!no) return "请填写第 " + (i + 1) + " 题题号";
    if (no.length > 24) return "第 " + no.slice(0, 10) + " 题题号过长";
    if (items.findIndex((y) => String(y?.no ?? "").trim() === no) !== i)
      return "题号 " + no + " 重复，请核对";
    if (!source.paper) {
      if (!String(x.chapter ?? "").trim()) return "请补全第 " + no + " 题章节";
      if (!String(x.stem ?? "").trim()) return "请补全第 " + no + " 题题干";
      if (
        !validAmount(x.total) ||
        amount(x.total) <= 0 ||
        amount(x.total) > 1000
      )
        return "请为第 " + no + " 题补充满分（0–1000，最多两位小数）";
    }
    if (x.score != null && String(x.score).trim() !== "" && !scored(x))
      return "第 " + no + " 题得分格式不正确，请重新填写或留空待核";
    if (scored(x)) {
      if (
        !validAmount(x.score) ||
        amount(x.score) < 0 ||
        amount(x.score) > amount(x.total)
      )
        return (
          "第 " + no + " 题得分需在 0 到 " + x.total + " 分之间，且最多两位小数"
        );
      if (
        +x.score > 0 &&
        (!String(x.answer ?? "").trim() || noAnswer(x.answer))
      )
        return "第 " + no + " 题空白不能得分";
    }
    if (!x.reviewed) return "请核对第 " + no + " 题作答与评分，并勾选“已复核”";
    return "";
  }
  function submitReport() {
    showHint("");
    if (!items.length) {
      showHint("请至少保留一道题");
      top();
      return;
    }
    for (let i = 0; i < items.length; i++) {
      const problem = issueOf(items[i], i);
      if (problem) {
        jump(i);
        showHint(problem);
        top();
        return;
      }
    }
    if (!items.some((x) => scored(x) || String(x?.answer ?? "").trim())) {
      showHint("没有可用的作答证据，请核对至少一道题的作答或得分");
      top();
      return;
    }
    run({
      intake: "report",
      confirmed: true,
      source: source.job,
      items: items.map((x) => ({ ...x, score: num(x.score) ?? "" })),
    });
  }
  return (
    <Modal
      open
      className={review ? "eduMark" : undefined}
      title={
        review
          ? "核对 · " + s.name + " / " + (source?.title || "入学诊断")
          : s.name + " · 入学学情诊断"
      }
      width={review ? 1060 : 980}
      footer={null}
      maskClosable={false}
      onCancel={close}
    >
      <div className="di-form" ref={box}>
        {!review && (
          <div className="row">
            <b>{result ? "03　双版报告复核" : "01　选择本次测评"}</b>
            <small>
              {source?.binding
                ? bindingLabel(source.binding)
                : "初中物理入学诊断"}
            </small>
          </div>
        )}
        {!source && !result && (
          <fieldset disabled={disabled}>
            <p>
              仅使用本次材料，不引用历史成绩或课堂记录。请先去除身份信息，确认有权发送给已配置的模型。
            </p>
            <label>
              入学诊断技能
              <select
                value={selected?.id || ""}
                onChange={(e) => selectSkill(e.target.value)}
              >
                <option disabled value="">
                  请选择已启用的诊断技能
                </option>
                {available.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name} · v{x.version} · {x.public ? "公共" : "个人"}
                  </option>
                ))}
              </select>
            </label>
            {selected ? (
              <p>
                绑定知识库　{selected.kb.name} · v{selected.kb.version} ·{" "}
                {selected.kb.data.pointCount} 个知识点
              </p>
            ) : resources && !available.length ? (
              <p role="alert">
                暂无可用的入学诊断技能。请先在「知识库 → {s.stage}」上传 MD
                和映射 JSON 并启用，再在「技能」上传诊断
                ZIP，绑定该学段知识库并启用。
              </p>
            ) : null}
            {grading && (
              <p>
                阅卷评分　{grading.name} · v{grading.version}
              </p>
            )}
            <small>
              保留题号和小问编号，独立写“不会”或明确留空计 0
              分。缺失题号请复核。
            </small>
            <label>
              本次试卷
              <select value={paper} onChange={(e) => pick(e.target.value)}>
                {exams.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.data.title} · {p.data.date} · #{p.id}
                  </option>
                ))}
                <option value="external">上传外部试卷（图片或 PDF）</option>
              </select>
            </label>
            {external ? (
              <Upload
                title="试卷原题（可附评分标准）"
                files={original}
                set={setOriginal}
                student={s.id}
                lock={lock}
                disabled={disabled}
              />
            ) : (
              <small>
                自动关联定稿题号、标准答案与采分点。无需重新上传 Word。
              </small>
            )}
            <Upload
              title="学生手写答卷 · 按页上传照片或 PDF"
              files={answers}
              set={setAnswers}
              student={s.id}
              lock={lock}
              disabled={disabled}
            />
            <label>
              测评范围与补充说明（可选）
              <textarea
                rows={2}
                maxLength={1500}
                value={prompt}
                placeholder="例如：八年级上册，答卷只写题号和答案。"
                onChange={(e) => note(e.target.value)}
              />
            </label>
            <p>
              每份 PDF 最多 10
              页。识别使用「诊断（图片）」，核对后使用「诊断」分析并生成报告，真实调用可能产生费用。
            </p>
            <div className="row">
              <button
                className="primary"
                disabled={
                  disabled ||
                  !selected ||
                  !answers.length ||
                  (external && !original.length)
                }
                onClick={() => {
                  const paperFiles = external ? original.map((x) => x.id) : [];
                  run({
                    intake: "read",
                    skill: selected.id,
                    expected: [selected.version, selected.kb.version],
                    paper: external ? undefined : paper,
                    paperFiles,
                    files: [...paperFiles, ...answers.map((x) => x.id)],
                  });
                }}
              >
                识别答卷并建议评分
              </button>
              <button onClick={legacy}>其他诊断 / 自选技能</button>
            </div>
            {!!recent.length && (
              <details
                open={historyOpen}
                onToggle={(e) => openHistory(e.currentTarget.open)}
              >
                <summary>继续最近的诊断任务</summary>
                {recent.map((j) => (
                  <div className="row" key={j.id}>
                    <button
                      onClick={() => {
                        note(j.prompt);
                        resume(j.id);
                      }}
                    >
                      {j.title} · {j.date} ·{" "}
                      {j.mode === "read" ? "识别" : "报告"} ·{" "}
                      {stateLabel(j.state, j.mode)} #{j.id}
                    </button>
                    <button
                      className="linkBtn"
                      aria-label={
                        ["queued", "running"].includes(j.state)
                          ? "取消并关闭任务"
                          : "关闭任务"
                      }
                      title={
                        ["queued", "running"].includes(j.state)
                          ? "取消并关闭任务"
                          : "关闭任务"
                      }
                      disabled={closing === j.id}
                      onClick={() => dismissJob(j)}
                    >
                      ×
                    </button>
                  </div>
                ))}
              </details>
            )}
          </fieldset>
        )}
        {review && (
          <fieldset disabled={disabled}>
            {!!items.length && (
              <div className="markNav">
                <div>
                  {items.map((x, i) => (
                    <button
                      key={i}
                      aria-current={i === at ? "step" : undefined}
                      className={
                        doubt(x)
                          ? "doubt"
                          : lost(x)
                            ? "loss"
                            : x?.reviewed
                              ? "checked"
                              : ""
                      }
                      onClick={() => {
                        showHint("");
                        jump(i);
                      }}
                    >
                      {x?.no || i + 1}
                    </button>
                  ))}
                </div>

                <small>
                  绿色为正确，红色为失分题，黄色需要人工复核
                  <br />
                  已复核 {reviewedCount} / {items.length}
                </small>
              </div>
            )}
            {hint && (
              <p className="di-hint" role="alert">
                {hint}
              </p>
            )}
            {!!items.length ? (
              <div className="markGrid">
                <section>
                  <h3>第 {q?.no || at + 1} 题 · 学生答卷</h3>
                  {source.paper ? (
                    <div className="markStem">{q?.stem}</div>
                  ) : (
                    <>
                      <div className="fields">
                        {field(at, "no", "题号")}
                        {field(at, "chapter", "章节")}
                        {field(at, "total", "满分", true)}
                      </div>
                      {field(at, "stem", "题干")}
                    </>
                  )}
                  <div className="markBox">
                    <label>
                      学生作答
                      <textarea
                        rows={Math.min(
                          18,
                          Math.max(
                            3,
                            String(q?.answer || "").split("\n").length + 1,
                          ),
                        )}
                        style={{ resize: "vertical", whiteSpace: "pre-wrap" }}
                        value={q?.answer ?? ""}
                        onChange={(e) =>
                          patch(at, {
                            answer: e.target.value,
                            needsReview: true,
                            reviewed: false,
                          })
                        }
                      />
                    </label>
                  </div>
                  {!q?.answer?.trim() && (
                    <button
                      disabled={disabled}
                      onClick={() =>
                        patch(at, { answer: "空白", score: 0, reviewed: true })
                      }
                    >
                      确认未作答（0 分）
                    </button>
                  )}
                  {!!source.files?.length && (
                    <div className="markFiles">
                      {source.files.map((fid, i) => (
                        <a
                          key={fid}
                          target="_blank"
                          rel="noopener"
                          href={
                            base + "/files/" + fid + "/download?student=" + s.id
                          }
                        >
                          查看材料 {i + 1} ↗
                        </a>
                      ))}
                    </div>
                  )}
                  {!source.paper && (
                    <button
                      className="linkBtn"
                      disabled={disabled}
                      onClick={() => removeItem(at)}
                    >
                      移除误识别题
                    </button>
                  )}
                  <button
                    className="linkBtn"
                    disabled={disabled}
                    onClick={back}
                  >
                    返回选卷
                  </button>
                </section>
                <section>
                  <div className="row">
                    <em>{source.paper ? "系统试卷" : "外部试卷"}</em>
                    <em>满分 {q?.total || "待定"} 分</em>
                    <small>
                      {q?.chapter || "待归类"}
                      {q?.tags ? " · " + q.tags : ""}
                    </small>
                  </div>
                  <div className="markBox">
                    {source.paper ? (
                      <>
                        <Reference text={q?.reference} />
                        {q?.rubric && <div>采分点　{q.rubric}</div>}
                      </>
                    ) : (
                      <label>
                        参考答案（可修正）
                        <textarea
                          rows={2}
                          value={q?.reference ?? ""}
                          onChange={(e) =>
                            patch(at, {
                              reference: e.target.value,
                              reviewed: false,
                            })
                          }
                        />
                      </label>
                    )}
                  </div>
                  <label>
                    教师确认得分 · 满分 {q?.total || "待定"} 分
                    <input
                      type="number"
                      min="0"
                      max={q?.total || undefined}
                      step="0.01"
                      placeholder="待核留空"
                      value={q?.score ?? ""}
                      onChange={(e) =>
                        patch(at, {
                          score: e.target.value,
                          reviewed: false,
                        })
                      }
                    />
                  </label>
                  <small>
                    作答留空或独立写“不会”复核后按 0
                    分计，请先检查缺页和漏识别。请核对建议分和依据，尤其是图片推导的参考答案。
                  </small>
                  <div className="row">
                    <button
                      className="checked"
                      disabled={
                        disabled ||
                        !(amount(q?.total) > 0) ||
                        !q.answer?.trim() ||
                        noAnswer(q.answer)
                      }
                      onClick={() =>
                        patch(at, {
                          score: amount(q.total),
                          reviewed: true,
                        })
                      }
                    >
                      判全对
                    </button>
                    <button
                      className="loss"
                      disabled={disabled}
                      onClick={() => patch(at, { score: 0, reviewed: true })}
                    >
                      判错
                    </button>
                    <button
                      disabled={disabled || at === items.length - 1}
                      onClick={() => {
                        showHint("");
                        jump(at + 1);
                      }}
                    >
                      下一题
                    </button>
                    <label>
                      <input
                        type="checkbox"
                        disabled={disabled}
                        checked={!!q?.reviewed}
                        onChange={(e) =>
                          patch(
                            at,
                            reviewChange(q, "reviewed", e.target.checked),
                          )
                        }
                      />{" "}
                      已复核
                    </label>
                  </div>
                  <label>
                    评分依据与疑点
                    <textarea
                      rows={Math.min(
                        12,
                        Math.max(2, String(q?.reason || "").split("\n").length),
                      )}
                      value={q?.reason ?? ""}
                      onChange={(e) =>
                        patch(at, {
                          reason: e.target.value,
                          reviewed: false,
                        })
                      }
                    />
                  </label>
                </section>
              </div>
            ) : (
              <div className="row">
                <p>暂无可核对的题目，请返回选卷重新识别，或补录漏题。</p>
                <button className="linkBtn" disabled={disabled} onClick={back}>
                  返回选卷
                </button>
              </div>
            )}
            <div className="markSummary">
              <strong>
                得分 {scoreSum} / {totalSum} · {items.filter(lost).length}{" "}
                道失分
              </strong>
              {!source.paper && (
                <button disabled={disabled} onClick={addItem}>
                  补录漏题
                </button>
              )}
              <ReviewAll
                answers={items}
                flag="reviewed"
                update={edit}
                disabled={disabled}
              />
              <button
                className="primary"
                disabled={disabled || !items.length}
                onClick={submitReport}
              >
                {pending ? "处理中…" : "确认并生成双版学情报告"}
              </button>
            </div>
          </fieldset>
        )}
        {pending && (
          <div role="status">
            正在
            {job.completed?.includes("analysis")
              ? "生成双版报告"
              : review
                ? "分析知识点与作答证据"
                : "处理测评材料"}
            … 可关窗后从最近任务继续。{" "}
            <button
              onClick={() => api("/jobs/" + job.id + "/cancel", {}).catch(warn)}
            >
              取消任务
            </button>
          </div>
        )}
        {error && (
          <p role="alert">
            {error}{" "}
            {job?.state === "failed" && (
              <button
                onClick={() =>
                  api("/jobs/" + job.id + "/retry", {})
                    .then(() => resume(job.id))
                    .catch(warn)
                }
              >
                重试原任务
              </button>
            )}
          </p>
        )}
        {result && (
          <>
            <IntakeReport r={result} name={s.name} student={s.id} />
            <p>
              请核对两版结论与原答。归档只写入学情报告，不更新考试成绩、错题或复查计划。
            </p>
            <div className="row">
              {source && (
                <button
                  onClick={() => {
                    edit(items.map((x) => ({ ...x, reviewed: false })));
                    show(null);
                  }}
                >
                  返回复核
                </button>
              )}
              <button
                className="primary"
                disabled={busy}
                onClick={async () => {
                  lock(true);
                  try {
                    await api("/jobs/" + result.job + "/archive", {});
                    done();
                    close();
                  } catch (e) {
                    warn(e);
                  } finally {
                    lock(false);
                  }
                }}
              >
                确认两版并归档
              </button>
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}

function bindingLabel(binding: any) {
  return (
    binding.skill.name +
    " v" +
    binding.skill.version +
    " · " +
    binding.knowledge.name +
    " v" +
    binding.knowledge.version
  );
}
