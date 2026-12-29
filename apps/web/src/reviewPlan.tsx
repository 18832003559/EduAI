import React, { useState } from "react";
import { Drawer, Modal, Pagination } from "antd";
import {
  CalendarDays,
  ClipboardList,
  AlarmClock,
  CircleCheck,
} from "lucide-react";
import { api, Empty, Formula, Sel, Stem, Tabs, warn } from "./shared";
import { chapterOptions, findVolume, volumes } from "./bankCatalog";
import "./reviewPlan.css";

type Mistake = {
  id: string;
  version: number;
  status: string;
  streak: number;
  due: string | null;
  reviewState?: "waiting" | "grading" | "busy";
  reviewPaper?: string;
  data: {
    question: any;
    date: string;
    stage?: number;
    paused?: boolean;
    answer?: any;
    history: any[];
  };
};
type Props = {
  info: any;
  done: () => void;
  variants: (ids: string[]) => void;
  photo: () => void;
  grade: (paper: any) => void;
  plan: boolean;
};
const stages = [
  "新增错题",
  "初步理解",
  "初步掌握",
  "基本掌握",
  "稳定掌握",
  "已掌握",
];
const scopes = ["今日待复查", "复测中", "已逾期", "已掌握"];
const icons = [CalendarDays, ClipboardList, AlarmClock, CircleCheck];
const stage = (m: Mistake) => m.data.stage ?? Math.min(5, m.streak || 0);
const label = (m: Mistake) =>
  stage(m) === 0 && m.data.history?.length ? "重新学习" : stages[stage(m)];
const available = (m: Mistake) => !!m.due && !m.reviewState && !m.data.paused;
function topic(m: Mistake) {
  const q = m.data.question;
  return (
    q.knowledgePoints?.[0] || q.chapter || q.data.chapter || "未标注知识点"
  );
}
function state(m: Mistake, day: string) {
  if (m.reviewState === "waiting") return "复测中";
  if (m.reviewState) return m.reviewState === "grading" ? "待归档" : "已出卷";
  if (m.data.paused) return "已暂停";
  if (!m.due) return "已掌握";
  if (m.due < day)
    return (
      "逾期 " +
      Math.round((Date.parse(day) - Date.parse(m.due)) / 86400000) +
      " 天"
    );
  return m.due === day ? "今天" : m.due;
}
function count(e: any) {
  return e.items.filter((a) => !a.wrong).length + " / " + e.items.length;
}
function Record({
  m,
  tab,
  student,
}: {
  m: Mistake;
  tab: string;
  student: string;
}) {
  const q = m.data.question,
    h = m.data.history || [],
    last = h.at(-1);
  if (tab === "复测历史")
    return h.length ? (
      <>
        {[...h].reverse().map((e, i) => (
          <section key={e.paper} className="rpBox">
            <b>
              第 {h.length - i} 轮 · {e.date}
            </b>
            　{count(e)}　{e.correct ? "复测正确" : "复测错误"}
            {e.afterStage != null && (
              <p>
                S{e.beforeStage} → S{e.afterStage}　
                {e.nextDue ? "排期 " + e.nextDue : "已掌握"}
              </p>
            )}
            {e.items.map((a) => (
              <div key={a.position}>
                第 {a.position} 题 · {a.score} 分 ·{" "}
                {a.wrong ? a.reason || "未满分" : "正确"}
              </div>
            ))}
          </section>
        ))}
      </>
    ) : (
      <Empty>暂无复测记录</Empty>
    );
  if (tab === "排期依据")
    return (
      <div className="rpBox">
        {last?.afterStage != null ? (
          <>
            <b>
              上次满分题数 {count(last)}　S{last.beforeStage} → S
              {last.afterStage}
            </b>
            <p>
              {last.correct
                ? last.promoted
                  ? "全对，晋升一级"
                  : "提前或同日重复全对，保持原计划"
                : last.items.filter((a) => !a.wrong).length /
                      last.items.length >=
                    0.8
                  ? "退一级，最长 3 天"
                  : last.items.filter((a) => !a.wrong).length /
                        last.items.length >=
                      0.6
                    ? "退两级，最长 2 天"
                    : "回到 S0，次日复查"}
            </p>
            <p>上次系统排期　{last.nextDue || "已掌握"}</p>
          </>
        ) : (
          <p>
            {last
              ? "沿用原复查日期，下一轮归档后按新规则排期。"
              : "首次记录错题，次日复查。"}
          </p>
        )}
        <b>当前安排　{m.data.paused ? "已暂停" : m.due || "已掌握"}</b>
        <p>
          阶段 S0 至 S4 分别间隔 1、2、4、7、15
          天。未全对时取新阶段间隔和错误上限中较短的一个。S4 到期后全对即完成。
        </p>
      </div>
    );
  return (
    <>
      <div className="rpStem">
        <Stem q={q} student={student} />
      </div>
      <div className="rpBox">
        <div>
          学生答案　
          <Formula text={m.data.answer?.answer || "未记录"} />
        </div>
        <div>
          参考答案　
          <Formula text={q.data.answer || "未记录"} />
        </div>
        {q.data.analysis && (
          <div>
            解析　
            <Formula text={q.data.analysis} />
          </div>
        )}
        {(m.data.answer?.reason || m.data.answer?.comment) && (
          <div>错因　{m.data.answer.reason || m.data.answer.comment}</div>
        )}
      </div>
    </>
  );
}
function ChapterChart({ items, book }: { items: Mistake[]; book: string }) {
  const counts = new Map<string, number>();
  for (const { data: { question: q } } of items) {
    const name = (q.chapter || q.data.chapter || "").trim() || "未标注章节";
    counts.set(name, (counts.get(name) || 0) + 1);
  }
  const bars = chapterOptions(book, [...counts.keys()]).filter(c => counts.has(c.id));
  const max = Math.max(1, ...counts.values());
  return (
    <section className="panel rpChart" aria-label="各章节错题数量">
      <div className="line"><h3>章节错题分布</h3><small>共 {items.length} 道</small></div>
      {!bars.length ? <small>当前筛选暂无错题</small> : (
        <div className="rpBars">
          {bars.map(({id}) => {
            const n = counts.get(id)!;
            return <div key={id} title={id + " · " + n + " 道"}>
              <div className="rpBar"><strong>{n}</strong><i style={{height: 88 * n / max}} /></div>
              <span>{id}</span>
            </div>;
          })}
        </div>
      )}
    </section>
  );
}

export function ReviewPlan({
  info,
  done,
  variants,
  photo,
  grade,
  plan,
}: Props) {
  const all: Mistake[] = info.mistakes,
    day = info.reviewDate;
  const previewRef = React.useRef<HTMLDivElement>(null);
  const [scope, setScope] = useState(0),
    [phase, setPhase] = useState(""),
    [term, search] = useState("");
  const [book, setBook] = useState(() => plan ? "" : (
    findVolume(info.student.book)?.book ||
    volumes.find(v => v.grade === info.student.grade)?.book || ""
  )),
    [page, setPage] = useState(1),
    [size, setSize] = useState(10),
    [chapter, setChapter] = useState("");
  const [ids, pick] = useState<string[]>([]),
    [current, choose] = useState(""),
    [tab, switchTab] = useState("完整原题");
  const [action, setAction] = useState(""),
    [date, setDate] = useState(""),
    [busy, wait] = useState(false);
  const [targets, target] = useState<Mistake[]>([]);
  const inScope = (m: Mistake, i: number) =>
    [
      available(m) && m.due! <= day,
      m.reviewState === "waiting",
      available(m) && m.due! < day,
      stage(m) === 5,
    ][i];
  const filtered = all
    .filter((m) => {
      const q = m.data.question;
      if (phase && stages[stage(m)] !== phase) return false;
      if (plan)
        return (
          inScope(m, scope) &&
          [q.stem, topic(m), ...(q.knowledgePoints || [])]
            .join(" ")
            .includes(term.trim())
        );
      const raw = q.book || q.data.book;
      return (
        (!book || (findVolume(raw)?.book || raw) === book) &&
        (!chapter || (q.chapter || q.data.chapter) === chapter)
      );
    })
    .sort((a, b) => (a.due || "9999").localeCompare(b.due || "9999"));
  const pageNo = Math.min(page, Math.max(1, Math.ceil(filtered.length / size)));
  const groups = new Map<string, Mistake[]>();
  filtered.forEach((m) => {
    const key = topic(m);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(m);
  });
  const ordered = [...groups.values()].flat(),
    m = ordered.find((x) => x.id === current);
  const index = ordered.findIndex((x) => x.id === current);
  const selectable = filtered.filter(available),
    selected = selectable.filter((x) => ids.includes(x.id));
  function selectGroup(group: Mistake[], on: boolean) {
    const keys = group.filter(available).map((x) => x.id);
    pick(
      on
        ? [...new Set([...ids, ...keys])]
        : ids.filter((id) => !keys.includes(id)),
    );
  }
  function check(group: Mistake[], name: string) {
    const list = group.filter(available),
      n = list.filter((x) => ids.includes(x.id)).length;
    return (
      <input
        type="checkbox"
        aria-label={name}
        disabled={!list.length}
        checked={!!n && n === list.length}
        ref={(el) => {
          if (el) el.indeterminate = n > 0 && n < list.length;
        }}
        onChange={(e) => selectGroup(list, e.target.checked)}
      />
    );
  }
  function change(i: number) {
    setScope(i);
    setPhase("");
    search("");
    pick([]);
  }
  React.useLayoutEffect(() => {
    if (previewRef.current?.parentElement)
      previewRef.current.parentElement.scrollTop = 0;
  }, [current, tab]);
  function open(x: Mistake) {
    choose(x.id);
    switchTab("完整原题");
  }
  function request(kind: string, list: Mistake[]) {
    target(list);
    setAction(kind);
    setDate("");
  }
  async function adjust() {
    wait(true);
    try {
      if (action === "withdraw") {
        const paper = paperFor(targets[0]);
        await api("/reviews/papers/" + paper.id + "/withdraw", {
          version: paper.version,
        });
      } else
        await api("/reviews/adjust", {
          action,
          ids: targets.map((x) => x.id),
          versions: Object.fromEntries(targets.map((x) => [x.id, x.version])),
          due: date,
        });
      setAction("");
      choose("");
      pick([]);
      done();
    } catch (e) {
      warn(e);
    } finally {
      wait(false);
    }
  }
  const dayAfter = new Date(
    Date.parse(
      targets.reduce((d, x) => (x.due && x.due > d ? x.due : d), day),
    ) + 86400000,
  )
    .toISOString()
    .slice(0, 10);
  const stageFilter = (
    <Sel
      value={phase}
      placeholder="全部阶段"
      options={stages}
      onChange={(x) => {
        setPhase(x);
        setPage(1);
        pick([]);
      }}
    />
  );
  const launch = (
    <button
      className="primary"
      disabled={!selected.length}
      onClick={() => variants(selected.map((x) => x.id))}
    >
      生成复测卷（{selected.length}）
    </button>
  );
  const paperFor = (x: Mistake) =>
    info.exams.find((p) => p.id === x.reviewPaper);
  const linked = all.filter((x) => x.reviewState === "grading");
  return (
    <div className="reviewPlan">
      {plan ? (
        <>
          <div className="rpStats">
            {scopes.map((name, i) => {
              const Icon = icons[i];
              return (
                <button
                  key={name}
                  aria-pressed={scope === i}
                  onClick={() => change(i)}
                >
                  <Icon size={17} />
                  {name}
                  <strong>{all.filter((x) => inScope(x, i)).length}</strong>
                  <small>
                    {
                      [
                        "含已逾期",
                        "已出卷，待交卷",
                        "优先安排",
                        "停止自动复查",
                      ][i]
                    }
                  </small>
                </button>
              );
            })}
          </div>
          <section className="panel rpPanel">
            <div className="row rpTools">
              <h3>复查清单</h3>
              <select
                aria-label="复查范围"
                value={scope}
                onChange={(e) => change(+e.target.value)}
              >
                {scopes.map((x, i) => (
                  <option key={x} value={i}>
                    {x}
                  </option>
                ))}
              </select>
              <span className="rpSpace" />
              {stageFilter}
              <input
                type="search"
                placeholder="搜索题目、知识点"
                value={term}
                onChange={(e) => {
                  search(e.target.value);
                  pick([]);
                }}
              />
            </div>
            <div className="row rpTools">
              <b>
                {groups.size} 个知识点 · {filtered.length} 道原题
              </b>
              <span className="rpSpace" />
              {scope === 1 ? (
                <small>等待学生交卷，尚未批改</small>
              ) : scope === 3 ? (
                <small>已停止自动复查</small>
              ) : (
                <>
                  <small>已选 {selected.length} 道</small>
                  <button
                    disabled={!selected.length}
                    onClick={() => request("delay", selected)}
                  >
                    延后复查
                  </button>
                  {launch}
                </>
              )}
            </div>
            <div className="rpTable">
              <table>
                <thead>
                  <tr>
                    <th>
                      {!!selectable.length && check(selectable, "全选当前筛选")}
                    </th>
                    <th>知识点</th>
                    <th>原题数</th>
                    <th>掌握阶段分布</th>
                    <th>
                      {scope === 1
                        ? "关联试卷"
                        : scope === 3
                          ? "复查状态"
                          : "最早复查"}
                    </th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {[...groups].map(([name, g]) => {
                    const first = g[0],
                      n = g.filter((x) => ids.includes(x.id)).length;
                    return (
                      <tr key={name} className={n ? "rpPicked" : ""}>
                        <td>{available(first) && check(g, "选择" + name)}</td>
                        <td>
                          <b>{name}</b>
                          {!!n && <small>　已选 {n} 道</small>}
                        </td>
                        <td>{g.length} 道</td>
                        <td>
                          {[...new Set(g.map(label))].map((l) => (
                            <span
                              className="rpBadge"
                              key={l}
                              data-stage={stage(g.find((x) => label(x) === l)!)}
                            >
                              {l} · {g.filter((x) => label(x) === l).length}
                            </span>
                          ))}
                        </td>
                        <td>
                          {scope === 1 ? (
                            [
                              ...new Set(g.map((x) => paperFor(x)?.data.title)),
                            ].join("、")
                          ) : (
                            <>
                              <b
                                className={
                                  first.due && first.due < day ? "rpLate" : ""
                                }
                              >
                                {state(first, day)}
                              </b>
                              <br />
                              <small>{first.due}</small>
                            </>
                          )}
                        </td>
                        <td>
                          <button onClick={() => open(first)}>
                            查看原题　›
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {!filtered.length && <Empty>当前范围暂无复查任务</Empty>}
          </section>
          <div className="row">
            {[...new Set(linked.map(paperFor))].filter(Boolean).map((p) => (
              <button
                key={p.id}
                disabled={p.status === "批改中"}
                onClick={() => grade(p)}
              >
                {p.data.title} · {p.status === "批改中" ? "批改中" : "继续批改"}
              </button>
            ))}
            {all
              .filter((x) => x.data.paused)
              .map((x) => (
                <button key={x.id} onClick={() => request("resume", [x])}>
                  {topic(x)} #{x.id} · 恢复复查
                </button>
              ))}
          </div>
        </>
      ) : (
        <>
          <div className="line">
            <h2>个人错题本 · {filtered.length}</h2>
            <button onClick={photo}>＋ 拍照录错题</button>
          </div>
          <div className="panel row rpTools">
            {stageFilter}
            <label>
              年级{" "}
              <Sel
                value={book}
                placeholder="全部年级"
                options={volumes.map((v) => ({ id: v.book, name: v.label }))}
                onChange={(x) => {
                  setBook(x);
                  setPage(1);
                  setChapter("");
                  pick([]);
                }}
              />
            </label>
            <label>
              章节{" "}
              <Sel
                value={chapter}
                placeholder="全部章节"
                options={chapterOptions(
                  book,
                  all
                    .filter(
                      (x) =>
                        !book ||
                        findVolume(x.data.question.book)?.book === book,
                    )
                    .map((x) => x.data.question.chapter)
                    .filter(Boolean),
                )}
                onChange={(x) => {
                  setChapter(x);
                  setPage(1);
                  pick([]);
                }}
              />
            </label>
          </div>
          <ChapterChart items={filtered} book={book} />
          {filtered.slice((pageNo - 1) * size, pageNo * size).map((x) => (
            <article className="panel" key={x.id}>
              <div className="line">
                <span>#{x.id} · {x.data.date}</span>
                <em>{x.status}</em>
                <span>{label(x)}</span>
                <small>
                  {[
                    x.data.question.kind,
                    x.data.question.level,
                    x.data.question.chapter,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </small>
                <small>{available(x) ? "复查 " + x.due : state(x, day)}</small>
                {available(x) && (
                  <button onClick={() => request("delay", [x])}>延后</button>
                )}
              </div>
              <Stem q={x.data.question} student={info.student.id} />
              <details>
                <summary>答案与复测记录</summary>
                <Formula text={x.data.question.data.answer || ""} />
                <Record m={x} tab="复测历史" student={info.student.id} />
              </details>
            </article>
          ))}
          {!filtered.length ? <Empty /> : (
            <Pagination className="rpPages" current={pageNo} pageSize={size}
              total={filtered.length} showSizeChanger pageSizeOptions={[10,20,50]}
              showTotal={n => "共 " + n + " 道"}
              onChange={(next, limit) => {
                setPage(limit === size ? next : 1);
                setSize(limit);
              }} />
          )}
        </>
      )}
      <Drawer
        open={!!m}
        title="原题预览"
        width={620}
        onClose={() => choose("")}
        footer={
          m && (
            <div className="row rpNav">
              <button
                disabled={!index}
                onClick={() => open(ordered[index - 1])}
              >
                上一题
              </button>
              <button
                disabled={index === ordered.length - 1}
                onClick={() => open(ordered[index + 1])}
              >
                下一题
              </button>
              <span className="rpSpace" />
              {available(m) && (
                <>
                  <small>已选 {selected.length} 道</small>
                  <button
                    className="primary"
                    onClick={() => selectGroup([m], !ids.includes(m.id))}
                  >
                    {ids.includes(m.id) ? "取消勾选" : "勾选此题"}
                  </button>
                </>
              )}
              <button onClick={() => choose("")}>完成</button>
            </div>
          )
        }
      >
        {m && (
          <div className="rpPreview" key={m.id} ref={previewRef}>
            <div className="row">
              <h2>{topic(m)}</h2>
              <span className="rpBadge">{label(m)}</span>
              <span className="rpSpace" />
              <b>{state(m, day)}</b>
            </div>
            <p>
              首错 {m.data.date}　·　复测 {m.data.history?.length || 0} 轮　·　
              {m.data.history?.length
                ? "上次 " + count(m.data.history.at(-1))
                : "待复测"}
            </p>
            <div className="row rpJump">
              <small>本知识点 {groups.get(topic(m))!.length} 道</small>
              {groups.get(topic(m))!.map((x, j) => (
                <button
                  key={x.id}
                  className={x === m ? "primary" : ""}
                  onClick={() => open(x)}
                >
                  {ids.includes(x.id) ? "✓ " : ""}
                  {j + 1}
                </button>
              ))}
            </div>
            <Tabs
              tabs={["完整原题", "复测历史", "排期依据"]}
              value={tab}
              set={switchTab}
            />
            <Record m={m} tab={tab} student={info.student.id} />
            <div className="row rpNav">
              {available(m) ? (
                <>
                  <button onClick={() => request("pause", [m])}>
                    暂停复查
                  </button>
                  <button onClick={() => request("delay", [m])}>
                    延后复查
                  </button>
                  <button
                    onClick={() => {
                      choose("");
                      variants([m.id]);
                    }}
                  >
                    单题复测
                  </button>
                </>
              ) : paperFor(m) ? (
                <>
                  {m.reviewState === "waiting" && (
                    <button onClick={() => request("withdraw", [m])}>
                      撤销复测卷
                    </button>
                  )}
                  <button
                    disabled={paperFor(m).status === "批改中"}
                    onClick={() => {
                      choose("");
                      grade(paperFor(m));
                    }}
                  >
                    {paperFor(m).data.title} · 批改
                  </button>
                </>
              ) : (
                <button onClick={() => request("resume", [m])}>恢复复查</button>
              )}
            </div>
          </div>
        )}
      </Drawer>
      <Modal
        open={!!action}
        title={
          {
            withdraw: "撤销复测卷",
            pause: "暂停复查",
            resume: "恢复复查",
            delay: "延后复查",
          }[action]
        }
        zIndex={1200}
        onCancel={() => setAction("")}
        onOk={adjust}
        confirmLoading={busy}
        okText="确定"
        cancelText="取消"
        okButtonProps={{ disabled: action === "delay" && date < dayAfter }}
      >
        {action === "withdraw" ? (
          "撤销整张复测卷并恢复卷内所有原题的排期。考试记录将保留为已撤销。"
        ) : action === "delay" ? (
          <label>
            将 {targets.length} 道原题延后至{" "}
            <input
              type="date"
              min={dayAfter}
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </label>
        ) : action === "pause" ? (
          "保留原题及阶段，暂停到期提醒。"
        ) : targets[0]?.due ? (
          "保留阶段，已到期的安排今天复查。"
        ) : (
          "从 S0 重新开始，明天复查，保留原有历史。"
        )}
      </Modal>
    </div>
  );
}
