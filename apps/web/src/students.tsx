import React, { useState } from "react";
import { Modal, message } from "antd";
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
  defaults,
  kinds,
  levels,
  task,
  today,
  base,
} from "./shared";

import { chapterOptions, volumes } from "./bankCatalog";
const tabs = [
  "学情诊断",
  "课堂表现",
  "考试记录",
  "错题本",
  "复查计划",
  "重点巩固",
];
const studentFields = [
  ["name", "学生姓名", "text", 1],
  ["number", "学生编号", "text", 1],
  ["book", "", "studentBook"],
  ["status", "状态", ["在读", "暂停", "结课"], 1],
  ["school", "学校"],
  ["enrolled", "入学日期", "date"],
  ["score", "入学成绩", "number"],
  ["total", "满分", "number"],
  ["target", "目标分", "number"],
  ["memo", "备注", "area"],
];
function Grade({ paper: p, close, done }: any) {
  const archived = p.status === "已归档";
  const versions =
    useData(archived ? "/attempts/" + p.id + "/revisions" : "") || [];
  const [review, set] = useState<any>(
    p.review || {
      date: today(),
      files: [],
      answers: p.data.items.map(() => ({ score: "", confirmed: false })),
    },
  );
  const [pending, wait] = useState(false);
  function patch(i, v) {
    set((r) => ({
      ...r,
      answers: r.answers.map((a, n) => (i === n ? { ...a, ...v } : a)),
    }));
  }
  async function read() {
    wait(true);
    try {
      const r = await task({
        student: p.student,
        paper: p.id,
        feature: "阅卷",
        files: review.files,
        skill: review.skill,
        prompt: review.prompt,
      });
      const answers = review.answers.map((a, i) => {
        const found = r.answers.filter((x) => x.position === i + 1);
        const value = found.length === 1 ? found[0] : {};
        return {
          ...a,
          score: value.score ?? "",
          answer: value.answer || "",
          reason: value.reason || "题号未匹配或待人工确认",
          confirmed: false,
        };
      });
      set({ ...review, answers });
    } finally {
      wait(false);
    }
  }
  async function save(action) {
    wait(true);
    try {
      await api("/attempts/" + p.id + "/" + action, {
        ...review,
        version: p.version,
      });
      done();
      close();
    } finally {
      wait(false);
    }
  }
  return (
    <Modal
      open
      width={960}
      title={p.data.title + " · " + p.data.name}
      onCancel={close}
      footer={null}
      maskClosable={false}
    >
      {p.data.external &&
        [p.data.paperFile, p.data.keyFile].map(
          (id, i) =>
            id && (
              <a
                key={id}
                target="_blank"
                href={base + "/files/" + id + "/download?student=" + p.student}
              >
                {i ? "参考标准" : "原题卷"} ↗　
              </a>
            ),
        )}
      {archived && (
        <details>
          <summary>评分修订记录</summary>
          {versions.map((x) => (
            <p key={x.id}>
              {x.created.slice(0, 16)} · {x.data.reason || "初次归档"} ·{" "}
              {x.data.answers.map((a) => a.score).join(" / ")}
            </p>
          ))}
        </details>
      )}
      <Fields
        value={review}
        set={set}
        fields={[
          ["date", "实际作答日期", "date"],
          ...(archived
            ? [["reason", "更正原因"]]
            : [["prompt", "作答说明或文字答案", "area"]]),
        ]}
      />
      {!archived && (
        <>
          <FileInput
            student={p.student}
            label="上传答题照片或 PDF（可多选）"
            multiple
            onFile={(f) => set((r) => ({ ...r, files: [...r.files, f.id] }))}
          />
          <div className="row">
            <SkillPick
              feature="阅卷"
              value={review.skill}
              set={(skill) => set({ ...review, skill })}
            />
            <button disabled={pending} onClick={read}>
              {pending ? "处理中…" : "AI 批改"}
            </button>
          </div>
        </>
      )}
      {review.files?.map((fid) => (
        <a
          key={fid}
          target="_blank"
          href={base + "/files/" + fid + "/download?student=" + p.student}
        >
          {" "}
          查看答卷 {fid} ↗{" "}
        </a>
      ))}
      <div className="row gradeNumbers">
        {p.data.items.map((q, i) => (
          <button
            key={i}
            className={review.answers[i].confirmed ? "active" : ""}
            onClick={() =>
              document
                .getElementById("grade-" + i)
                ?.scrollIntoView({ block: "center" })
            }
          >
            {i + 1}
          </button>
        ))}
      </div>
      {p.data.items.map((q, i) => {
        const a = review.answers[i];
        return (
          <div className="panel" key={i} id={"grade-" + i}>
            <div className="line">
              <b>
                第 {i + 1} 题 · {q.points} 分
              </b>
              <em>
                {a.score === ""
                  ? "待判"
                  : +a.score === q.points
                    ? "正确"
                    : "失分"}
              </em>
            </div>
            <div className="columns">
              <div>
                <Stem q={q} />
                <p>参考答案　{q.data.answer}</p>
              </div>
              <Fields
                value={a}
                set={(v) => patch(i, { ...v, confirmed: false })}
                fields={[
                  ["answer", "学生答案"],
                  ["score", "得分", "number"],
                  ["reason", "批改说明或疑点", "area"],
                  ...(q.data.mistake
                    ? [["retestErrorReason", "复测错误原因", "area"]]
                    : []),
                ]}
              />
            </div>
            <div className="line">
              <label>
                <input
                  type="checkbox"
                  checked={!!a.confirmed}
                  onChange={(e) => patch(i, { confirmed: e.target.checked })}
                />{" "}
                已复核
              </label>
              <button
                className={a.focusSelected ? "active" : ""}
                onClick={() => patch(i, { focusSelected: !a.focusSelected })}
              >
                {a.focusSelected ? "已添加巩固" : "添加巩固"}
              </button>
            </div>
          </div>
        );
      })}
      <div className="actions">
        {!archived && (
          <button disabled={pending} onClick={() => save("save")}>
            保存草稿
          </button>
        )}
        <button
          className="primary"
          disabled={pending}
          onClick={() => save(archived ? "correct" : "confirm")}
        >
          {archived ? "提交更正" : "确认归档"}
        </button>
      </div>
    </Modal>
  );
}
function Diagnosis({ s, close, done }: any) {
  const [b, set] = useState<any>({
      type: "入学",
      feature: "诊断",
      student: s.id,
      files: [],
    }),
    [r, show] = useState<any>(),
    [busy, wait] = useState(false);
  return (
    <Modal open title={"学情诊断 · " + s.name} onCancel={close} footer={null}>
      <Fields
        value={b}
        set={set}
        fields={[
          ["type", "诊断范围", ["入学", "阶段", "单元", "考试", "综合"]],
          ["prompt", "材料说明与观察", "area"],
        ]}
      />
      <FileInput
        student={s.id}
        label="补充材料图片"
        multiple
        onFile={(f) => set((x) => ({ ...x, files: [...x.files, f.id] }))}
      />
      <p>
        将参考最近 8 条课堂记录、4 次归档考试及已上传的 {b.files.length}{" "}
        份材料。请先去除个人信息。
      </p>
      <div className="row">
        <SkillPick
          stage={s.stage}
          feature="诊断"
          value={b.skill}
          set={(skill) => set({ ...b, skill })}
        />
        <button
          disabled={busy || !b.skill}
          onClick={async () => {
            wait(true);
            try {
              show(await task(b));
            } finally {
              wait(false);
            }
          }}
        >
          {busy ? "分析中…" : "生成诊断报告"}
        </button>
      </div>
      {r && (
        <>
          <Report r={r} />
          <button
            className="primary"
            onClick={async () => {
              await api("/jobs/" + r.job + "/archive", {});
              close();
              done();
            }}
          >
            确认归档
          </button>
        </>
      )}
    </Modal>
  );
}
function Report({ r }: any) {
  return (
    <div>
      <p className="prose">{r.text}</p>
      {r.findings?.map((x, i) => (
        <div key={i}>
          <b>{x.observation}</b>
          <p>{x.action}</p>
          <small>依据 {x.evidence?.join("、")}</small>
        </div>
      ))}
      <small>
        技能 v{r.skill?.version} · 知识库 v{r.knowledge?.version}
      </small>
      {r.evidence && (
        <details>
          <summary>查看证据</summary>
          <pre>{JSON.stringify(r.evidence, null, 2)}</pre>
        </details>
      )}
    </div>
  );
}
function Variants({ s, selection, close, go }: any) {
  const [b, set] = useState<any>({
      feature: "变式",
      student: s.id,
      mistakes: selection,
      prompt: "每道错题出 5 道变式，保留原知识点，改变情境和数值。",
    }),
    [items, show] = useState<any[]>([]),
    [busy, wait] = useState(false);
  return (
    <Modal
      width={760}
      open
      title={"错题变式 · " + s.name}
      onCancel={close}
      footer={null}
    >
      <Fields value={b} set={set} fields={[["prompt", "生成要求", "area"]]} />
      <SkillPick
        value={b.skill}
        feature="变式"
        stage={s.stage}
        set={(skill) => set({ ...b, skill })}
      />
      <button
        disabled={busy}
        onClick={async () => {
          wait(true);
          try {
            const r = await task(b);
            show(r.items.map((x) => ({ ...x, mistake: String(x.mistake) })));
          } finally {
            wait(false);
          }
        }}
      >
        {busy ? "生成中…" : "生成变式题"}
      </button>
      {items.map((q, i) => (
        <div className="panel" key={i}>
          <h3>原错题 #{q.mistake}</h3>
          <Fields
            fields={[
              ["stem", "题干", "area"],
              ["options", "选项", "area"],
              ["kind", "题型", kinds],
              ["level", "难度", levels],
              ["chapter", "章节", chapterOptions(s.book, [q.chapter]), 1],
              ["points", "分值", "number"],
              ["answer", "答案", "area"],
              ["analysis", "解析", "area"],
            ]}
            value={q}
            set={(x) => show(items.map((v, j) => (i === j ? x : v)))}
          />
          <button onClick={() => show(items.filter((_, j) => j !== i))}>
            移除本题
          </button>
        </div>
      ))}
      {!!items.length && (
        <button
          className="primary"
          disabled={busy}
          onClick={async () => {
            if (items.some((x) => !selection.includes(x.mistake)))
              throw Error("原错题关联不一致");
            wait(true);
            try {
              const r = await api("/profiles/" + s.id + "/variant-drafts", {
                items,
              });
              go("题库管理", r.id);
            } finally {
              wait(false);
            }
          }}
        >
          已核验，生成复测卷草稿
        </button>
      )}
    </Modal>
  );
}
export function Students({ nav, go, students, refresh }: any) {
  const [sid, select] = useState(nav.id),
    [tab, change] = useState(nav.tab || tabs[0]),
    [q, search] = useState(""),
    [edit, open] = useState<any>(),
    [v, bump] = useState(0),
    [status, filter] = useState(""),
    [selection, pick] = useState<string[]>([]);
  const info = useData(sid ? "/students/" + sid : "", v);
  const s = info?.student;
  function done() {
    refresh();
    bump((x) => x + 1);
  }
  const close = () => open(null);
  const list = students.filter((x) => (x.name + x.number).includes(q));
  const mistakes = info?.mistakes || [];
  const chapters = Array.from(
    new Set(mistakes.map((m) => m.data.question.chapter).filter(Boolean)),
  );
  const ms = mistakes
    .filter((m) => {
      if (tab !== tabs[4]) return !status || m.status === status;
      if (status === "阶段掌握") return m.streak >= 3;
      if (!m.due) return false;
      if (status === "今日到期") return m.due <= today();
      return !status || m.data.question.chapter === status;
    })
    .sort((a, b) => String(a.due).localeCompare(String(b.due)));
  return (
    <>
      {!sid ? (
        <>
          <div className="pageTitle">
            <h1>学生管理</h1>
            <button
              className="primary"
              onClick={() => open({ type: "student" })}
            >
              ＋ 新建学生
            </button>
          </div>
          <div className="stats">
            {[
              [
                "在读学生",
                students.filter((x) => x.status === "在读").length,
                "人",
              ],
              [
                "今日待复查",
                students.filter((x) => x.dueCount > 0).length,
                "人",
              ],
              [
                "错题记录",
                students.reduce((sum, x) => sum + (x.mistakeCount || 0), 0),
                "道",
              ],
              [
                "学情报告",
                students.reduce((sum, x) => sum + (x.reportCount || 0), 0),
                "份",
              ],
            ].map(([name, value, unit]) => (
              <div className="panel" key={name}>
                <small>{name}</small>
                <div>
                  <strong>{value}</strong> {unit}
                </div>
              </div>
            ))}
          </div>
          <section className="panel">
            <div className="row">
              <input
                placeholder="搜索学生姓名或编号"
                value={q}
                onChange={(e) => search(e.target.value)}
              />
              <small>点击姓名查看完整档案</small>
            </div>
            <div className="studentScroll">
              <table>
                <thead>
                  <tr>
                    {[
                      "学生",
                      "年级 / 教材",
                      "最近成绩",
                      "错题",
                      "待复查",
                      "最近诊断",
                      "操作",
                    ].map((t) => (
                      <th key={t}>{t}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {list.map((x) => {
                    function view(next = tabs[0]) {
                      select(x.id);
                      change(next);
                      pick([]);
                      filter("");
                    }
                    return (
                      <tr key={x.id}>
                        <td>
                          <button className="person" onClick={() => view()}>
                            <i>{x.name[0]}</i>
                            <span>
                              <b>{x.name}</b>
                              <small>{x.number}</small>
                            </span>
                          </button>
                        </td>
                        <td>
                          {x.grade} · {x.book}
                          <small>{x.status}</small>
                        </td>
                        <td>
                          {x.lastScore == null ? "—" : x.lastScore + " 分"}
                        </td>
                        <td>{x.mistakeCount}</td>
                        <td>
                          <em className={x.dueCount ? "due" : ""}>
                            {x.dueCount} 道
                          </em>
                        </td>
                        <td>{x.lastReport || "待诊断"}</td>
                        <td>
                          <button className="linkBtn" onClick={() => view()}>
                            查看档案
                          </button>
                          <button onClick={() => view(tabs[2])}>批改</button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {!list.length && <Empty>暂无匹配学生</Empty>}
          </section>
        </>
      ) : (
        s && (
          <>
            <div className="pageTitle">
              <button className="linkBtn" onClick={() => select(null)}>
                ← 学生列表
              </button>
              <div className="row">
                <button onClick={() => open({ type: "student", s })}>
                  编辑档案
                </button>
                <button
                  className="primary"
                  onClick={() => open({ type: "note" })}
                >
                  ＋ 记课堂
                </button>
              </div>
            </div>
            <div className="pageTitle">
              <div className="row">
                <i>{s.name[0]}</i>
                <h2>{s.name}</h2>
                <small>{s.number}</small>
                <em>
                  {s.grade} · {s.book}
                </em>
                <em>{s.status}</em>
              </div>
              <small>
                {s.info?.enrolled && "入学 " + s.info.enrolled}　
                {s.info?.target && "目标 " + s.info.target + " 分"}
              </small>
            </div>
            <Tabs
              tabs={tabs}
              value={tab}
              set={(t) => {
                pick([]);
                filter("");
                change(t);
              }}
            />
            {tab === tabs[0] && (
              <>
                <div className="line">
                  <h2>学情报告</h2>
                  <button
                    className="primary"
                    onClick={() => open({ type: "diagnose" })}
                  >
                    新建诊断
                  </button>
                </div>
                {info.reports.map((r) => (
                  <section className="panel" key={r.id}>
                    <h3>
                      {r.baseline ? "入学基线" : "诊断报告"} ·{" "}
                      {r.created.slice(0, 10)}
                    </h3>
                    <details>
                      <summary>查看报告</summary>
                      <Report r={r.data} />
                    </details>
                    <a href={base + "/reports/" + r.id + "/exports"}>
                      下载诊断报告 Word ↓
                    </a>
                    {!r.baseline && r.data.type === "入学" && (
                      <button
                        onClick={async () => {
                          if (confirm("替换当前入学基线？")) {
                            await api(
                              "/profiles/" + sid + "/baseline/" + r.id,
                              {},
                            );
                            done();
                          }
                        }}
                      >
                        设为基线
                      </button>
                    )}
                  </section>
                ))}
                {!info.reports.length && <Empty />}
              </>
            )}
            {tab === tabs[1] && (
              <>
                <div className="line">
                  <h2>课堂记录</h2>
                  <small>共 {info.notes.length} 条</small>
                </div>
                {!info.notes.length && <Empty>暂无课堂记录</Empty>}{" "}
                {info.notes.map((n) => (
                  <section className="panel" key={n.id}>
                    <div className="line">
                      <b>
                        {n.data.date} · {n.data.content}
                      </b>
                      <button onClick={() => open({ type: "note", n })}>
                        修订
                      </button>
                    </div>
                    <p>
                      {n.data.performance}　{n.data.homework}
                    </p>
                    <p>{n.data.memo}</p>
                    <small>下次计划　{n.data.plan}</small>
                  </section>
                ))}
              </>
            )}
            {tab === tabs[2] && (
              <div className="panel">
                <div className="line">
                  <h2>考试记录</h2>
                  <button
                    className="primary"
                    onClick={() => open({ type: "external" })}
                  >
                    录入外部试卷
                  </button>
                </div>
                {info.exams.map((p) => (
                  <div className="line" key={p.id}>
                    <div>
                      <b>{p.data.title}</b>
                      <p>
                        {p.data.date} · {p.status}{" "}
                        {p.score != null ? p.score + " 分" : ""}
                      </p>
                    </div>
                    <Downloads id={p.id} />
                    <button
                      className={p.status === "已归档" ? "linkBtn" : "primary"}
                      onClick={() => open({ type: "grade", p })}
                    >
                      {p.status === "已归档" ? "批改详情" : "批改"}
                    </button>
                  </div>
                ))}
                {!info.exams.length && (
                  <Empty>确认出卷后，试卷会出现在这里</Empty>
                )}
              </div>
            )}
            {[tabs[3], tabs[4]].includes(tab) && (
              <>
                <div className="line">
                  <h2>
                    {tab === tabs[3] ? "个人错题本" : tab} · {ms.length}
                  </h2>
                  {tab === tabs[3] && (
                    <button onClick={() => open({ type: "photo" })}>
                      ＋ 拍照录错题
                    </button>
                  )}
                </div>
                <div className="panel line">
                  <div className="row">
                    {tab === tabs[3] ? "复测进度" : "复查范围"}
                    <Sel
                      value={status}
                      onChange={(value) => {
                        filter(value);
                        pick([]);
                      }}
                      options={
                        tab === tabs[3]
                          ? ["待复测", "复测正确", "复测错误"]
                          : [
                              "今日到期",
                              "阶段掌握",
                              ...chapterOptions(s?.book, chapters as string[]),
                            ]
                      }
                      placeholder="全部"
                    />
                    <button
                      className="linkBtn"
                      disabled={!ms.length}
                      onClick={() =>
                        pick(
                          selection.length === ms.length
                            ? []
                            : ms.map((m) => m.id),
                        )
                      }
                    >
                      {selection.length && selection.length === ms.length
                        ? "取消全选"
                        : "全选当前"}
                    </button>
                  </div>
                  <button
                    className="primary"
                    disabled={!selection.length}
                    onClick={() => open({ type: "variants" })}
                  >
                    AI 变式组卷（{selection.length}）
                  </button>
                </div>
                {ms.map((m) => (
                  <article className="panel" key={m.id}>
                    <div className="line">
                      <label>
                        <input
                          type="checkbox"
                          checked={selection.includes(m.id)}
                          onChange={(e) =>
                            pick(
                              e.target.checked
                                ? [...selection, m.id]
                                : selection.filter((x) => x !== m.id),
                            )
                          }
                        />{" "}
                        #{m.id} · {m.data.date}
                      </label>
                      <em>{m.status}</em>
                      <small>
                        {[
                          m.data.question.kind,
                          m.data.question.level,
                          m.data.question.chapter,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </small>
                      <small>
                        {m.streak >= 3 ? "阶段掌握 · " : ""}
                        {m.due ? "复查 " + m.due : "已完成"}
                      </small>
                      {m.due && (
                        <button onClick={() => open({ type: "snooze", m })}>
                          延后
                        </button>
                      )}
                    </div>
                    <Stem q={m.data.question} student={s.id} />
                    <details>
                      <summary>答案与复测记录</summary>
                      <p>{m.data.question.data.answer}</p>
                      {m.data.history?.map((x) => (
                        <div key={x.paper}>
                          {x.date} · {x.correct ? "全部正确" : "未全对"}{" "}
                          {x.items
                            .map((a) => a.reason)
                            .filter(Boolean)
                            .join("、")}
                        </div>
                      ))}
                    </details>
                  </article>
                ))}
                {!ms.length && <Empty />}
              </>
            )}
            {tab === tabs[5] && (
              <>
                <h2>重点巩固 · {info.focus.length}</h2>
                {info.focus.map((x) => (
                  <article className="panel" key={x.id}>
                    <small>
                      试卷 #{x.paper} · 第 {x.position + 1} 题 · {x.data.earned}{" "}
                      / {x.data.points} 分
                    </small>
                    <Stem q={x.data} />
                    <details>
                      <summary>查看解析</summary>
                      <p>答案　{x.data.data.answer}</p>
                      <p>{x.data.data.analysis}</p>
                    </details>
                  </article>
                ))}
                {!info.focus.length && (
                  <Empty>阅卷时可将任意题加入重点巩固</Empty>
                )}
              </>
            )}
          </>
        )
      )}
      {edit?.type === "student" && (
        <FormBox
          title={edit.s ? "编辑学生" : "新建学生"}
          initial={{
            stage: volumes[0].stage,
            grade: defaults.grade,
            book: defaults.book,
            status: "在读",
            enrolled: today(),
            ...edit.s,
            ...edit.s?.info,
          }}
          fields={studentFields}
          close={close}
          submit={async (b) => {
            const { school, enrolled, score, total, target, memo } = b;
            if (
              !b.id &&
              students.some((x) => x.name === b.name) &&
              !confirm("已有同名学生，请确认编号后继续")
            )
              throw Error("已取消");
            await api("/students", {
              ...b,
              info: { school, enrolled, score, total, target, memo },
            });
            done();
          }}
        />
      )}
      {edit?.type === "note" && (
        <FormBox
          title="课堂表现"
          initial={{
            date: today(),
            ...edit.n?.data,
            id: edit.n?.id,
            version: edit.n?.version,
          }}
          fields={[
            ["date", "日期", "date", 1],
            ["content", "教学内容及知识点", "text", 1],
            ["performance", "课堂参与"],
            ["homework", "作业完成"],
            ["memo", "观察与评语", "area"],
            ["plan", "下次计划", "area"],
          ]}
          close={close}
          submit={async (b) => {
            await api("/students/" + sid + "/notes", b);
            done();
          }}
        />
      )}
      {edit?.type === "photo" && (
        <FormBox
          title="录入错题"
          initial={{ date: today(), kind: kinds[0] }}
          fields={[
            ["date", "日期", "date", 1],
            ["kind", "题型", kinds],
            ["stem", "题干", "area", 1],
            ["answer", "参考答案", "area"],
          ]}
          close={close}
          submit={async (b) => {
            await api("/profiles/" + sid + "/mistakes", b);
            done();
          }}
        >
          {(b, set) => (
            <>
              <FileInput
                student={sid}
                onFile={(f) =>
                  set({ ...b, file: f.id, stem: f.pages.join("\n") || b.stem })
                }
              />
              {b.file && (
                <button
                  type="button"
                  onClick={async () => {
                    let r = await task({
                      feature: "识题",
                      student: sid,
                      files: [b.file],
                    });
                    set({ ...b, stem: r.stem, answer: r.answer });
                  }}
                >
                  识别已上传图片
                </button>
              )}
            </>
          )}
        </FormBox>
      )}
      {edit?.type === "snooze" && (
        <FormBox
          title="延后复查"
          initial={{ due: edit.m.due }}
          fields={[["due", "复查日期", "date", 1]]}
          close={close}
          submit={async (b) => {
            await api("/reviews/" + edit.m.id + "/snooze", b);
            done();
          }}
        />
      )}
      {edit?.type === "external" && (
        <External sid={sid} close={close} done={done} />
      )}
      {edit?.type === "grade" && (
        <Grade paper={edit.p} close={close} done={done} />
      )}
      {edit?.type === "diagnose" && (
        <Diagnosis s={s} close={close} done={done} />
      )}
      {edit?.type === "variants" && (
        <Variants s={s} selection={selection} close={close} go={go} />
      )}
    </>
  );
}

function External({ sid, done, close }: any) {
  const row = { kind: "应用题", points: 5 };
  return (
    <FormBox
      title="外部试卷 · 确认原题和评分标准"
      wide
      initial={{ items: [row] }}
      fields={[["title", "试卷名称", "text", 1]]}
      close={close}
      submit={async (b) => {
        await api("/profiles/" + sid + "/attempts", b);
        done();
      }}
      ok="确认后进入考试记录"
    >
      {(b, set) => (
        <>
          <FileInput
            student={sid}
            label="原题卷"
            onFile={(f) => {
              const lines = f.pages
                .join("\n")
                .split(/\n(?=\s*\d+[.．、])/)
                .filter(Boolean);
              set({
                ...b,
                paperFile: f.id,
                items: lines.length
                  ? lines.map((stem) => ({ ...row, stem }))
                  : b.items,
              });
            }}
          />
          <FileInput
            student={sid}
            label="参考答案或评分标准（可选）"
            onFile={(f) =>
              set({ ...b, keyFile: f.id, keyText: f.pages.join("\n") })
            }
          />
          {[b.paperFile, b.keyFile].map(
            (id, i) =>
              id && (
                <a
                  key={id}
                  href={base + "/files/" + id + "/download?student=" + sid}
                  target="_blank"
                >
                  {i ? "查看参考答案" : "查看题卷"}　
                </a>
              ),
          )}
          <pre>{b.keyText}</pre>
          {b.items.map((x, i) => (
            <section className="panel" key={i}>
              <b>第 {i + 1} 题</b>
              <Fields
                fields={[
                  ["kind", "题型", kinds, 1],
                  ["points", "分值", "number", 1],
                  ["stem", "题干", "area", 1],
                  ["answer", "参考答案", "area", 1],
                  ["rubric", "采分点", "area"],
                ]}
                value={x}
                set={(y) =>
                  set({ ...b, items: b.items.map((z, j) => (i === j ? y : z)) })
                }
              />
              <button
                type="button"
                onClick={async () => {
                  const r = await task({
                    feature: "生成答案",
                    student: sid,
                    prompt: x.stem,
                  });
                  set({
                    ...b,
                    verified: false,
                    items: b.items.map((z, j) =>
                      i === j
                        ? {
                            ...x,
                            answer: r.answer,
                            rubric: r.rubric,
                            analysis: r.analysis,
                          }
                        : z,
                    ),
                  });
                }}
              >
                AI 拟答案
              </button>
              <button
                type="button"
                onClick={() =>
                  set({ ...b, items: b.items.filter((_, j) => j !== i) })
                }
              >
                删除此题
              </button>
            </section>
          ))}
          <button
            type="button"
            onClick={() => set({ ...b, items: [...b.items, row] })}
          >
            ＋ 添加一题
          </button>
          <label className="row">
            <input
              type="checkbox"
              required
              checked={!!b.verified}
              onChange={(e) => set({ ...b, verified: e.target.checked })}
            />
            已确认每道题的答案与评分标准
          </label>
        </>
      )}
    </FormBox>
  );
}
