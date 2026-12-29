import React, { useState, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import {
  Sparkles,
  ChartColumn,
  Box,
  Layers,
  BookOpen,
  Users,
  PanelTop,
  Settings,
  LogOut,
  Menu,
  Bot,
  ArrowRight,
  ChevronDown,
} from "lucide-react";
import { ConfigProvider, message } from "antd";
import {
  api,
  useData,
  Fields,
  FormBox,
  warn,
  Empty,
  task,
  SkillPick,
  Formula,
} from "./shared";
import { Students } from "./students";
import { Bank } from "./bank";
import { Manage } from "./manage";
import "./style.css";
import "./workspace.css";
const Lab = lazy(() => import("./lab"));
function Login({ enter, notice }: any) {
  const [error, setError] = useState("");
  const [form, set] = useState({});
  return (
    <div className="login">
      <form
        className="panel"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            enter(await api("/auth/login", form));
          } catch (e) {
            setError(e instanceof Error ? e.message : "登录失败");
          }
        }}
      >
        <div className="brand">
          <Layers /> EduAI
        </div>
        <h1>登录教学工作台</h1>
        {error ? (
          <p role="alert" style={{ color: "#b42318" }}>
            {error}
          </p>
        ) : (
          notice && <p role="status">{notice}</p>
        )}
        <Fields
          fields={[
            ["login", "账号", "text", 1],
            ["password", "密码", "password", 1],
          ]}
          value={form}
          set={set}
        />
        <button className="primary">
          登录 <ArrowRight size={16} />
        </button>
      </form>
    </div>
  );
}
function Home({ students, go }: any) {
  const due = useData("/reviews/due") || [],
    papers = useData("/papers") || [],
    drafts = (useData("/drafts") || []).filter((x) => x.data.items.length > 0);
  const pending = papers.filter((x) => x.status !== "已归档");
  return (
    <>
      <div className="pageTitle">
        <h1>教学工作台</h1>
        <small>
          {new Date().toLocaleDateString("zh-CN", { dateStyle: "full" })}
        </small>
      </div>
      <div className="stats">
        {[
          [
            "在读学生",
            students.filter((x) => x.status === "在读").length,
            Users,
          ],
          ["今日待复查", due.length, BookOpen],
          ["已出试卷", papers.filter((x) => !x.data.external).length, Layers],
          ["当前草稿", drafts[0]?.data.items.length || 0, BookOpen],
        ].map(([name, n, Icon]: any) => (
          <div className="panel" key={name}>
            <Icon />
            <small>{name}</small>
            <strong>{n}</strong>
          </div>
        ))}
      </div>
      <div className="homeTasks">
        <section className="panel">
          <h3>今日复查</h3>
          {!due.length && <Empty>今天没有到期的错题</Empty>}
          {due.map((m) => (
            <div className="line" key={m.id}>
              <div>
                <b>{students.find((s) => s.id === m.student)?.name}</b>
                <p>{m.data.question.stem.slice(0, 55)}</p>
                <small>
                  首次记录 {m.data.date} · 到期 {m.due}
                </small>
              </div>
              <button onClick={() => go("学生管理", m.student, "复查计划")}>
                查看
              </button>
            </div>
          ))}
        </section>
        <section className="panel">
          <h3>待处理试卷 · {pending.length}</h3>
          {!pending.length && <Empty />}
          {pending.map((x) => (
            <div className="line" key={x.id}>
              <div>
                {x.data.title}
                <p>
                  {x.data.name} · {x.status}
                </p>
              </div>
              <button onClick={() => go("学生管理", x.student, "考试记录")}>
                批改
              </button>
            </div>
          ))}
        </section>
      </div>
      <section className="panel">
        <h3>最近学生</h3>
        {students.slice(0, 5).map((s) => (
          <div className="line" key={s.id}>
            <b>{s.name}</b>
            <small>
              {s.number} · {s.grade} · {s.book}
            </small>
            <button onClick={() => go("学生管理", s.id)}>查看档案</button>
          </div>
        ))}
        {!students.length && <Empty />}
      </section>
      {drafts.length > 0 && (
        <section className="panel">
          <h3>组卷草稿 · {drafts.length}</h3>
          {drafts.map((x) => (
            <div key={x.id} className="line">
              {x.data.title} · {x.data.items.length} 题
              <button onClick={() => go("题库管理", x.id, "当前草稿")}>
                继续编辑
              </button>
            </div>
          ))}
        </section>
      )}
    </>
  );
}
function Assistant({ students }: any) {
  const [b, set] = useState<any>({}),
    [out, show] = useState(""),
    [author, setAuthor] = useState<any>(),
    [wait, busy] = useState(false);
  return (
    <div className="panel">
      <h3 className="banner">
        <Sparkles size={19} />
        物理教学问答
      </h3>
      <Fields
        value={b}
        set={set}
        fields={[
          [
            "student",
            "关联学生（可选）",
            students.map((s) => ({
              id: s.id,
              name: s.name + " · " + s.number,
            })),
          ],
          ...(!b.student ? [["stage", "学段（默认初中）", ["初中", "高中"]]] : []),
          ["prompt", "提问", "area"],
        ]}
      />
      <SkillPick
        feature="助教"
        value={b.skill}
        set={(skill) => set({ ...b, skill })}
      />
      <button
        className="primary"
        disabled={wait}
        onClick={async () => {
          busy(true);
          try {
            setAuthor(undefined);
            show("");
            const r = await task({ ...b, feature: "助教" });
            if (r.authorVersion === "0.4") setAuthor({job:r.job,...JSON.parse(r.text)});
            show(r.text);
          } catch (e) {
            warn(e);
          } finally {
            busy(false);
          }
        }}
      >
        {wait ? "思考中…" : "发送"}
      </button>
      {author ? <>
        <a href={"/api/v1/jobs/"+author.job+"/author-package"} download>下载原创候选、题图、净题和审核记录</a>
        {author.questions.map(q => <article className="panel" key={q.questionId}>
          <h3>{q.index}. {q.type} · {q.difficulty.name} · {q.points} 分</h3>
          <Formula text={q.stemText} />
          {q.images.map(url => <img key={url} src={url} style={{maxWidth:"100%",maxHeight:360}} alt="原创题图，待核对" />)}
          {q.options.map(o => <Formula key={o.label} text={o.label+". "+o.text} />)}
          <details><summary>答案、解析与审核依据</summary>
            <Formula text={q.answerText} /><Formula text={q.analysisText} />
            <p>{q.knowledgePoints.join(" · ")} ｜ {q.review.design}</p>
            <p>{q.review.rubric?.join("；")}</p>
            <p>独立解题　{q.review.blind}</p><p>{q.review.verification}</p>
            <p>{q.review.similarity.join("、")}</p>
          </details>
        </article>)}
        <details><summary>组卷网 JSON</summary><pre style={{whiteSpace:"pre-wrap"}}>{out}</pre></details>
      </> : <Formula text={out} />}
    </div>
  );
}
function Workspace({ me, exit }: any) {
  const [settings, configure] = useState(false);
  const [page, set] = useState("工作台"),
    [nav, setNav] = useState<any>({}),
    [open, toggle] = useState(false),
    [tree, expand] = useState(true),
    [v, refresh] = useState(0);
  const students = useData("/students", v) || [],
    admin = me.role === "admin";
  function go(page: string, id?: string, tab?: string) {
    set(page);
    setNav({ id, tab });
    toggle(false);
    refresh((x) => x + 1);
  }
  const props = {
    me,
    students,
    admin,
    go,
    nav,
    page,
    refresh: () => refresh((x) => x + 1),
  };
  function links(items: any[]) {
    return items.map(([label, Icon]) => (
      <button
        key={label}
        className={page === label ? "active" : ""}
        onClick={() => go(label)}
      >
        <Icon size={17} />
        {label}
      </button>
    ));
  }
  return (
    <>
      <aside className={open ? "open" : ""}>
        <div className="brand">
          <Layers /> EduAI
        </div>
        <small>个性化</small>
        {links([
          ["技能", Sparkles],
          ["知识库", BookOpen],
        ])}
        <small>教学管理</small>
        {links([
          ["工作台", PanelTop],
          ["学生管理", Users],
          ["题库管理", BookOpen],
          ["AI 助教", Bot],
          ["3D 实验室", Box],
        ])}
        {admin && (
          <>
            <button
              className="tree"
              aria-expanded={tree}
              onClick={() => expand(!tree)}
            >
              <Settings size={16} />
              管理后台
              <ChevronDown
                size={14}
                style={{ transform: tree ? "" : "rotate(-90deg)" }}
              />
            </button>
            {tree && (
              <div className="sub">
                {links([
                  ["用户管理", Users],
                  ["模型配置", Settings],
                  ["Token 检测", ChartColumn],
                ])}
              </div>
            )}
          </>
        )}
        <button
          className="logout"
          onClick={async () => {
            await api("/auth/logout", {});
            exit();
          }}
        >
          <LogOut size={16} />
          退出登录
        </button>
        <button className="account" onClick={() => configure(true)}>
          <i>{me.name.slice(0, 1)}</i>
          <span>
            {me.name}
            <small>{admin ? "管理员 · 教师" : "教师"}</small>
          </span>
        </button>
      </aside>
      <main
        onClick={(e) => {
          if (open && !(e.target as HTMLElement).closest(".mobile"))
            toggle(false);
        }}
      >
        <header>
          <button className="mobile" onClick={() => toggle(!open)}>
            <Menu />
          </button>
          <div>EduAI　/　{page}</div>
        </header>
        {settings && (
          <FormBox
            inlineErrors
            title="个人设置 · 修改密码"
            close={() => configure(false)}
            initial={{}}
            fields={[
              ["old", "当前密码", "password", 1],
              [
                "password",
                "新密码（至少 6 位，含英文字母和数字）",
                "password",
                1,
              ],
            ]}
            submit={async (b) => {
              await api("/me/password", b);
              exit(true);
            }}
          />
        )}
        <div className="content" key={page}>
          {["AI 助教", "3D 实验室"].includes(page) && <h1>{page}</h1>}
          {page === "工作台" ? (
            <Home {...props} />
          ) : page === "学生管理" ? (
            <Students {...props} />
          ) : page === "题库管理" ? (
            <Bank {...props} />
          ) : page === "AI 助教" ? (
            <>
              <Assistant {...props} />
              <Jobs />
            </>
          ) : page === "3D 实验室" ? (
            <Suspense fallback="正在加载实验">
              <Lab />
            </Suspense>
          ) : (
            <Manage {...props} passwordChanged={() => exit(true)} />
          )}
        </div>
      </main>
    </>
  );
}
function App() {
  const [me, enter] = useState<any>();
  const [notice, setNotice] = useState("");
  React.useEffect(() => {
    api("/me")
      .then(enter)
      .catch(() => enter(null));
    window.addEventListener("expired", () => enter(null));
    window.addEventListener("unhandledrejection", (e) => {
      e.preventDefault();
      warn(e.reason);
    });
  }, []);
  return (
    <ConfigProvider
      theme={{ token: { colorPrimary: "#087b70", borderRadius: 9 } }}
    >
      {me === undefined ? null : me ? (
        <Workspace
          me={me}
          exit={(changed = false) => {
            setNotice(changed ? "密码已修改，请使用新密码重新登录。" : "");
            enter(null);
          }}
        />
      ) : (
        <Login
          enter={(user) => {
            setNotice("");
            enter(user);
          }}
          notice={notice}
        />
      )}
    </ConfigProvider>
  );
}
createRoot(document.getElementById("root")!).render(<App />);

function Jobs() {
  const [v, bump] = useState(0),
    list = useData("/jobs", v) || [],
    [out, set] = useState<any>();
  return (
    <div className="panel">
      <div className="line">
        <h3>最近任务</h3>
        <button onClick={() => bump(v + 1)}>刷新</button>
      </div>
      {list.map((j) => (
        <div className="line" key={j.id}>
          <span>
            #{j.id} · {j.feature} · {j.created.slice(0, 16)}
          </span>
          <small>
            {j.error ||
              { queued: "排队中", running: "执行中", succeeded: "已完成" }[
                j.state
              ]}
          </small>
          {["queued", "running"].includes(j.state) && (
            <button
              onClick={async () => {
                await api("/jobs/" + j.id + "/cancel", {});
                bump(v + 1);
              }}
            >
              取消任务
            </button>
          )}
          {j.state === "failed" && (
            <button
              onClick={async () => {
                await api("/jobs/" + j.id + "/retry", {});
                bump(v + 1);
              }}
            >
              重试
            </button>
          )}
          {j.state === "succeeded" && (
            <button onClick={async () => set(await api("/jobs/" + j.id))}>
              结果
            </button>
          )}
        </div>
      ))}
      {out && (
        <>
          {out.completed?.length > 0 && (
            <p>已执行子技能　{out.completed.join(" → ")}</p>
          )}
          <pre>{JSON.stringify(out.result, null, 2)}</pre>
          {out.student && out.feature === "诊断" && (
            <button
              onClick={async () => {
                await api("/jobs/" + out.id + "/archive", {});
                message.success("报告已归档");
              }}
            >
              确认归档到关联学生
            </button>
          )}
          <button onClick={() => set(null)}>收起</button>
        </>
      )}
      {!list.length && <Empty />}
    </div>
  );
}
