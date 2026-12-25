import React, { useState, useEffect } from "react";
import { Modal, message } from "antd";
import { api, base, useData, warn } from "./shared";
import "./intake.css";

const levels = {
  L5: "熟练掌握",
  L4: "基本掌握",
  L3: "部分掌握",
  L2: "尚未掌握",
  L0: "证据不足",
};
const number = (n: number) => Number(n.toFixed(2));
const label = (refs) => "第 " + refs.join("、") + " 题";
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
    [source, read] = useState<any>(),
    [items, edit] = useState<any[]>([]),
    [result, show] = useState<any>(),
    [error, report] = useState(""),
    [confirmed, check] = useState(false);
  const resources = useData("/resources");
  const [chosen, selectSkill] = useState("");
  const available = (resources || [])
    .filter(
      (x) =>
        x.kind === "技能" &&
        x.data.admission &&
        x.enabled &&
        x.stage === "初中",
    )
    .map((x) => ({
      ...x,
      kb: resources.find(
        (k) =>
          k.kind === "知识库" &&
          k.id === String(x.data.knowledge) &&
          k.stage === "初中" &&
          k.enabled &&
          k.data.pointCount,
      ),
    }))
    .filter((x) => x.kb);
  const selected =
    available.find((x) => x.id === chosen) ||
    (available.length === 1 ? available[0] : undefined);
  const recent = useData("/students/" + s.id + "/intake-jobs") || [];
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
            }
            show({ ...next.result, job: next.id });
          } else {
            read({ ...next.result, job: next.id });
            edit(next.result.items);
            check(false);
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
  function field(q, i, k, title, num = false) {
    const props = {
      value: q[k] ?? "",
      onChange: (e) => {
        edit(
          items.map((v, j) => (j === i ? { ...v, [k]: e.target.value } : v)),
        );
        check(false);
      },
    };
    return (
      <label>
        {title}
        {num ? (
          <input type="number" min={0} step=".01" {...props} />
        ) : ["stem", "answer", "reason", "reference"].includes(k) ? (
          <textarea rows={2} {...props} />
        ) : (
          <input {...props} />
        )}
      </label>
    );
  }
  return (
    <Modal
      open
      title={s.name + " · 入学学情诊断"}
      width={980}
      footer={null}
      maskClosable={false}
      onCancel={close}
    >
      <div className="di-form">
        <div className="row">
          <b>
            {result
              ? "03　双版报告复核"
              : review
                ? "02　逐题核对"
                : "01　选择本次测评"}
          </b>
          <small>
            {source?.binding
              ? bindingLabel(source.binding)
              : "初中物理入学诊断"}
          </small>
        </div>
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
                暂无可用的入学诊断技能。请先在「知识库 → 初中」上传 MD 和映射
                JSON 并启用，再在「技能 → 初中」上传诊断 ZIP，绑定知识库并启用。
              </p>
            ) : null}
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
              <details>
                <summary>继续最近的诊断任务</summary>
                {recent.map((j) => (
                  <button
                    key={j.id}
                    onClick={() => {
                      note(j.prompt);
                      resume(j.id);
                    }}
                  >
                    {j.title} · {j.date} · {j.mode === "read" ? "识别" : "报告"}{" "}
                    #{j.id}
                  </button>
                ))}
              </details>
            )}
          </fieldset>
        )}
        {review && (
          <fieldset disabled={disabled}>
            <p>
              {source.title} ·
              未辨认或分值不明时请留空，待核不计零分。确认未作答时可写“空白”并评
              0 分。请核对建议分和依据，尤其是图片推导的参考答案。
            </p>
            <div className="row">
              {source.files?.map((fid, i) => (
                <a
                  key={fid}
                  target="_blank"
                  rel="noopener"
                  href={base + "/files/" + fid + "/download?student=" + s.id}
                >
                  查看材料 {i + 1} ↗
                </a>
              ))}
            </div>
            {items.map((q, i) => (
              <div key={i} className="di-item">
                {source.paper ? (
                  <>
                    <b>
                      第 {q.no} 题 · {q.chapter} · {q.total} 分
                    </b>
                    <p>{q.stem}</p>
                    <small>
                      参考：{q.reference}　{q.rubric}
                    </small>
                  </>
                ) : (
                  <>
                    <div className="fields">
                      {field(q, i, "no", "题号")}
                      {field(q, i, "chapter", "章节")}
                      {field(q, i, "total", "满分", true)}
                    </div>
                    {field(q, i, "stem", "题干")}
                    {field(q, i, "reference", "参考答案")}
                    <button
                      onClick={() => {
                        edit(items.filter((_, j) => j !== i));
                        check(false);
                      }}
                    >
                      移除误识别题
                    </button>
                  </>
                )}
                <div className="fields">
                  {field(q, i, "answer", "学生原答")}
                  {field(q, i, "reason", "评分依据与疑点")}
                </div>
                {field(q, i, "score", "核定得分（待核留空）", true)}
              </div>
            ))}
            {!source.paper && (
              <button
                onClick={() => {
                  edit([...items, {}]);
                  check(false);
                }}
              >
                补录漏题
              </button>
            )}
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => check(e.target.checked)}
              />{" "}
              已核对本卷题号、作答和评分，允许保留待核项
            </label>
            <div className="row">
              <button
                onClick={() => {
                  read(null);
                  watch(null);
                  report("");
                }}
              >
                返回选卷
              </button>
              <button
                className="primary"
                disabled={!confirmed || !items.length || disabled}
                onClick={() =>
                  run({
                    intake: "report",
                    confirmed: true,
                    source: source.job,
                    items,
                  })
                }
              >
                生成双版学情报告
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
                    show(null);
                    check(false);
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
