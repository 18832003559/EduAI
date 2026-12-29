import "./modelEditor.css";
import { BookFields, findVolume } from "./bankCatalog";
import { Modal } from "antd";
import React, { useState } from "react";
import {
  api,
  useData,
  FormBox,
  Sel,
  warn,
  Tabs,
  Empty,
  features,
  stages,
  task,
} from "./shared";

function kbIds(knowledge: any) {
  const values =
    typeof knowledge === "object" && knowledge
      ? Object.values(knowledge)
      : [knowledge];
  return values.filter(Boolean).map(String);
}
function kbMap(knowledge: any, entries: any[]) {
  if (typeof knowledge === "object" && knowledge)
    return Object.fromEntries(
      Object.entries(knowledge).map(([stage, id]) => [
        stage,
        id ? String(id) : "",
      ]),
    );
  if (!knowledge) return {};
  const kb = entries.find((x) => x.id === String(knowledge));
  return kb ? { [kb.stage]: String(knowledge) } : {};
}
const skillIntros: Record<string, string> = {
  助教: "物理教学问答助手",
  诊断: "学情诊断分析",
  组卷: "按条件智能组卷",
  识题: "识别题目内容",
  阅卷: "AI 阅卷批改",
  阅卷评分: "理科通用阅卷评分",
  变式: "生成错题变式练习",
  生成答案: "生成参考答案与解析",
};
function skillIntro(x: any) {
  if (x.data?.admission) return "入学学情诊断";
  return skillIntros[x.feature] || x.feature || "通用技能";
}

function KnowledgeDetail({ entry, entries, close }: any) {
  const [query, setQuery] = useState(""),
    [hits, setHits] = useState<any[]>(),
    [busy, setBusy] = useState(false);
  const headings = entry.data.text
    .split(/\r?\n/)
    .filter((line) => /^#{1,6}\s/.test(line));
  const skills = entries
    .filter((x) => kbIds(x.data.knowledge).includes(entry.id))
    .map((x) => x.name);
  return (
    <Modal open title={entry.name} footer={null} onCancel={close}>
      <p>
        {entry.stage}物理 · v{entry.version} · 关联技能　
        {skills.join("、") || "无"}
      </p>
      <details>
        <summary>知识点目录 · {headings.length} 个标题</summary>
        <pre>{headings.join("\n") || "暂无标题"}</pre>
      </details>
      <form
        className="row"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            const result = await api("/resources/" + entry.id + "/search", {
              query,
            });
            setHits(result.hits);
          } catch (e) {
            warn(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        <input
          disabled={busy}
          placeholder="检索当前版本"
          value={query}
          onChange={(e) => {
            setHits(undefined);
            setQuery(e.target.value);
          }}
        />
        <button className="primary" disabled={!query.trim() || busy}>
          {busy ? "检索中…" : "检索"}
        </button>
      </form>
      {hits && (
        <div className="searchHits">
          {hits.map((hit) => (
            <div className="excerpt" key={hit.section}>
              段落 {hit.section}　{hit.text}
            </div>
          ))}
          {!hits.length && <Empty>没有匹配的段落</Empty>}
        </div>
      )}
    </Modal>
  );
}
function Resources({ admin, me, page }: any) {
  const [v, bump] = useState(0),
    [edit, open] = useState<any>(),
    [term, search] = useState("");
  const entries = useData("/resources", v) || [],
    catalog = useData("/catalog", v) || [];
  const [detail, view] = useState<any>();
  const [stage, chooseStage] = useState("");
  const skill = page === "技能";
  const list = entries.filter(
    (x) =>
      x.kind === page &&
      x.name.includes(term) &&
      (skill || !stage || x.stage === stage),
  );
  const close = () => open(null);
  const done = () => bump((x) => x + 1);
  const [modal, holder] = Modal.useModal();
  function deleteButton(x: any) {
    if (!admin) return null;
    return (
      <button style={{color:"#b42318"}} onClick={() => {
        const bound = entries.filter(r => r.kind === "技能" && kbIds(r.data.knowledge).includes(x.id));
        if (!skill && bound.length) {
          warn("知识库仍绑定以下技能，请先解除或迁移绑定：" + bound.map(r => r.name).join("、"));
          return;
        }
        modal.confirm({
          title: "删除" + x.kind,
          content: <>确定删除「{x.name}」吗？删除后{x.public ? "所有使用者" : "你"}将无法再选择该{x.kind}，已生成的历史记录保留。</>,
          okText: "确认删除",
          okButtonProps: { danger: true },
          cancelText: "取消",
          async onOk() {
            try {
              await api("/resources/" + x.id + "/delete", {version:x.version});
              done();
            } catch (error) {
              warn(error);
            }
          },
        });
      }}>删除</button>
    );
  }
  return (
    <>
      {holder}
      <div className="pageTitle">
        <h1>{page}</h1>{" "}
        <div className="row">
          <button
            className="primary"
            onClick={() =>
              open(
                skill
                  ? { kind: page, feature: "诊断", knowledge: {} }
                  : { stage: stage || "初中", kind: page, feature: "" },
              )
            }
          >
            ＋ {skill ? "添加技能" : "新建知识库"}
          </button>
        </div>
      </div>
      <div className="line">
        {skill ? (
          <small>支持导入 Markdown、完整 ZIP 技能包或在线编辑</small>
        ) : (
          <div className="row">
            {["", ...stages].map((s) => (
              <button
                key={s}
                className={stage === s ? "active" : "linkBtn"}
                onClick={() => chooseStage(s)}
              >
                {s || "全部"}
              </button>
            ))}
          </div>
        )}
        <input
          placeholder={"搜索" + page}
          value={term}
          onChange={(e) => search(e.target.value)}
        />
      </div>
      {!list.length && (
        <Empty>
          暂无{page}，支持在线编辑或上传{skill ? " MD / ZIP" : " Markdown"}
        </Empty>
      )}
      <div className={skill ? "skills" : "knowledgeGrid"}>
        {list.map((x) =>
          skill ? (
            <section className="panel skillCard" key={x.id}>
              <div className="line">
                <h2>{x.name}</h2>
                <em>v{x.version}</em>
              </div>
              <p className="skillIntro">{skillIntro(x)}</p>
              <div className="line">
                <small>
                  {x.public ? "公共" : "个人"} ·{" "}
                  {x.enabled ? "已启用" : "未启用"}
                </small>
                <div className="row">
                  {me.id === x.owner && (
                    <button
                      onClick={async () =>
                        open({
                          ...x,
                          ...x.data,
                          knowledge: kbMap(x.data.knowledge, entries),
                          versions: await api(
                            "/resources/" + x.id + "/versions",
                          ),
                        })
                      }
                    >
                      编辑与版本
                    </button>
                  )}
                  {!x.data.admission &&
                    ["诊断", "助教", "识题", "生成答案", "组卷"].includes(
                      x.feature,
                    ) && (
                      <button
                        onClick={async () => {
                          const promptText = prompt(
                            "输入脱敏试跑材料。将调用模型并记录用量，不写入学生档案。",
                          );
                          if (promptText) {
                            const sampleStage = x.stage || "初中";
                            const result = await task({
                              feature: x.feature,
                              trial: true,
                              prompt: promptText,
                              stage: sampleStage,
                              skill: x.id,
                              directory: catalog
                                .filter(
                                  (c) =>
                                    c.stage === sampleStage &&
                                    c.kind === "章节",
                                )
                                .map((c) => c.name),
                              book: "测试教材",
                            });
                            alert(JSON.stringify(result, null, 2));
                          }
                        }}
                      >
                        技能试跑
                      </button>
                    )}
                  {deleteButton(x)}
                </div>
              </div>
            </section>
          ) : (
            <section className="panel" key={x.id}>
              <div className="line">
                <div className="row">
                  <h2>{x.name}</h2>
                  <em className="blueTag">
                    {x.stage}
                    {x.data.science ? "数理化生" : "物理"}
                  </em>
                  {x.data.pointCount > 0 && (
                    <em>入学诊断 · {x.data.pointCount} 个知识点</em>
                  )}
                  <em>{x.public ? "公共" : "个人"}</em>
                  <em>v{x.version}</em>
                  <em className={x.enabled ? "" : "mutedTag"}>
                    {x.enabled ? "已启用" : "未启用"}
                  </em>
                </div>
                <div className="row">
                {me.id === x.owner && (
                  <button
                    onClick={async () =>
                      open({
                        ...x,
                        ...x.data,
                        versions: await api("/resources/" + x.id + "/versions"),
                      })
                    }
                  >
                    编辑与版本
                  </button>
                )}
                {deleteButton(x)}
                </div>
              </div>
              <div className="line">
                <small>
                  {entries.filter((r) =>
                    kbIds(r.data.knowledge).includes(x.id),
                  ).length + " 个关联技能"}
                </small>
                <button className="active" onClick={() => view(x)}>
                  查看与检索
                </button>
              </div>
            </section>
          ),
        )}
      </div>
      {detail && (
        <KnowledgeDetail
          entry={detail}
          entries={entries}
          close={() => view(null)}
        />
      )}
      {edit?.catalog ? (
        <FormBox
          title="新增教材目录项"
          fields={[["kind", "类型", ["教材", "章节", "知识点"], 1]]}
          close={close}
          submit={async (b) => {
            const book = catalog.find(
              (c) => c.kind === "教材" && findVolume(c.name)?.book === b.book,
            );
            const chapter = catalog.find(
              (c) =>
                c.kind === "章节" &&
                c.parent === book?.id &&
                c.name === b.chapter,
            );
            if (b.kind === "教材" && book) throw Error("该教材已存在");
            if (b.kind !== "教材" && !book)
              throw Error("请先在目录中添加该教材");
            if (b.kind === "章节" && chapter) throw Error("该章节已存在");
            if (b.kind === "知识点" && !chapter)
              throw Error("请先在目录中添加该章节");
            await api("/catalog", {
              kind: b.kind,
              grade: b.grade,
              stage: b.stage,
              name:
                b.kind === "教材"
                  ? b.book
                  : b.kind === "章节"
                    ? b.chapter
                    : b.name,
              parent:
                b.kind === "教材"
                  ? undefined
                  : b.kind === "章节"
                    ? book.id
                    : chapter.id,
            });
            done();
          }}
        >
          {(value, set) => (
            <div className="fields">
              <BookFields
                value={value}
                withStage
                required
                withChapter={value.kind === "章节" || value.kind === "知识点"}
                change={(patch) => set({ ...value, ...patch })}
              />
              {value.kind === "知识点" && (
                <label>
                  名称
                  <input
                    required
                    value={value.name || ""}
                    onChange={(e) => set({ ...value, name: e.target.value })}
                  />
                </label>
              )}
            </div>
          )}
        </FormBox>
      ) : (
        edit && (
          <FormBox
            title={page + "配置"}
            inlineErrors={!skill}
            initial={edit}
            fields={[
              ["name", "名称", "text", 1],
              ...(skill
                ? [["feature", "应用功能", [...features, "阅卷评分"], 1]]
                : [["stage", "学段", stages, 1]]),
              ["enabled", "启用", "check"],
              ...(admin ? [["public", "全平台公共", "check"]] : []),
            ]}
            close={close}
            submit={async (b) => {
              if (b.reading) throw Error("请等待文件读取完成");
              await api("/resources", {
                ...b,
                versions: undefined,
                scoringStatus: undefined,
                data: undefined,
                ...(skill
                  ? {
                      stage: "",
                      knowledge: Object.fromEntries(
                        Object.entries(kbMap(b.knowledge, entries)).filter(
                          ([, v]) => v,
                        ),
                      ),
                    }
                  : {}),
              });
              if (!skill && stage && stage !== b.stage) chooseStage(b.stage);
              done();
            }}
          >
            {(b, set) => (
              <>
                {skill && b.feature !== "阅卷评分" && (
                  <>
                    {stages.map((st: string) => {
                      const bound = kbMap(b.knowledge, entries);
                      return (
                        <label key={st}>
                          {st}知识库
                          <Sel
                            options={entries.filter(
                              (x) =>
                                x.kind === "知识库" &&
                                x.stage === st &&
                                (!intakePackage(b) ||
                                  (x.data.pointCount &&
                                    (!b.public || x.public))) &&
                                (x.enabled ||
                                  (intakePackage(b) && x.id === bound[st])),
                            )}
                            value={bound[st] || ""}
                            onChange={(id) =>
                              set({ ...b, knowledge: { ...bound, [st]: id } })
                            }
                          />
                        </label>
                      );
                    })}
                    <small>
                      按学段分别绑定，运行时按学生学段自动使用对应知识库；可只绑一个学段，也可都绑。
                      {intakePackage(b) &&
                        " 入学诊断目前仅支持初中学生，映射知识库请绑定初中。"}
                    </small>
                  </>
                )}
                {b.versions && (
                  <label>
                    载入历史版本，保存后生效
                    <Sel
                      options={b.versions.map((x, i) => ({
                        name:
                          "v" +
                          (b.versions.length - i) +
                          " · " +
                          x.created.slice(0, 10),
                        id: x.id,
                      }))}
                      onChange={(id) => {
                        const r = b.versions.find((x) => x.id === id)?.data;
                        if (r)
                          set({
                            ...b,
                            mappingText: "",
                            scoringFile: undefined,
                            scoringStatus: "已载入历史版本，待保存",
                            ...r,
                            ...r.data,
                            ...(skill
                              ? {
                                  knowledge: kbMap(r.data.knowledge, entries),
                                }
                              : {}),
                          });
                      }}
                    />
                  </label>
                )}
                <ResourceFiles skill={skill} b={b} set={set} />
              </>
            )}
          </FormBox>
        )
      )}
    </>
  );
}
export function Manage(props: any) {
  const { page } = props;
  const users = page === "用户管理",
    usage = page === "Token 检测",
    models = page === "模型配置";
  const path = users
    ? "/admin/users"
    : usage
      ? "/admin/usage"
      : models
        ? "/admin/models"
        : "";
  const [v, bump] = useState(0),
    [edit, open] = useState<any>(),
    [term, search] = useState("");
  const list = useData(path, v) || [];
  const people = useData(usage ? "/admin/users" : "") || [];
  const [tab, setTab] = useState("模型渠道");
  if (!path) return <Resources {...props} />;
  if (usage) {
    const filtered = list.filter(
      (r) =>
        !term ||
        r.feature.includes(term) ||
        r.created.includes(term) ||
        people.find((x) => x.id === r.owner)?.name.includes(term),
    );
    const input = filtered.reduce((sum, r) => sum + Number(r.input || 0), 0);
    const output = filtered.reduce((sum, r) => sum + Number(r.output || 0), 0);
    const totals = new Map<string, number>();
    for (const r of filtered)
      totals.set(
        r.feature,
        (totals.get(r.feature) || 0) +
          Number(r.input || 0) +
          Number(r.output || 0),
      );
    return (
      <>
        <div className="pageTitle">
          <h1>{page}</h1>
          <em>已报告用量 · {filtered.length} 次调用</em>
        </div>
        <div className="stats tokenStats">
          {Object.entries({
            "输入 Token": input,
            "输出 Token": output,
            合计: input + output,
          }).map(([label, value]) => (
            <div key={label} className="panel">
              <small>{label}</small>
              <strong>{value.toLocaleString()}</strong>
            </div>
          ))}
        </div>
        {totals.size > 0 && (
          <section className="panel">
            {Array.from(totals, ([name, count]) => (
              <div key={name}>
                <div className="line">
                  <b>{name}</b>
                  {count.toLocaleString()}
                </div>
                <progress value={count} max={input + output || 1} />
              </div>
            ))}
          </section>
        )}
        <section className="panel">
          <div className="line">
            <h3>模型调用明细</h3>
            <input
              placeholder="姓名、日期或功能"
              value={term}
              onChange={(e) => search(e.target.value)}
            />
          </div>
          <small>
            未定价 {filtered.filter((x) => x.cost == null).length} 次
          </small>{" "}
          {filtered.map((r) => (
            <div className="line" key={r.id}>
              <span>
                {r.created.slice(0, 16)} ·{" "}
                {people.find((x) => x.id === r.owner)?.name || r.owner}
              </span>
              <b>
                {r.feature} · 模型 #{r.model}
              </b>
              <span>
                输入 {r.input ?? "未知"} / 输出 {r.output ?? "未知"}
              </span>
              <em>{r.cost == null ? "未定价" : r.cost}</em>
            </div>
          ))}
          {!filtered.length && <Empty />}
        </section>
      </>
    );
  }
  const label = users ? "用户" : "模型";
  return (
    <>
      <div className="pageTitle">
        <h1>{page}</h1>{" "}
        <button
          className="primary"
          onClick={() =>
            open(
              users
                ? { role: "teacher", status: "active" }
                : { features: "*", enabled: false },
            )
          }
        >
          {users ? "新增教师" : "添加模型"}
        </button>
      </div>
      {models && (
        <Tabs tabs={["模型渠道", "功能模型分配"]} value={tab} set={setTab} />
      )}
      {models && tab === "功能模型分配" ? (
        <ModelAssignments version={v} changed={() => bump((x) => x + 1)} />
      ) : (
        <section className={users ? "panel" : "modelList"}>
          <input
            placeholder={"搜索" + label}
            value={term}
            onChange={(e) => search(e.target.value)}
          />
          {list
            .filter((x) =>
              (
                x.name +
                (x.login || "") +
                (models ? x.data.displayName || "" : "")
              ).includes(term),
            )
            .map((x) => (
              <div className={users ? "line" : "panel line"} key={x.id}>
                <div className="row">
                  <b>{users ? x.name : x.data.displayName || x.name}</b>
                  <span>
                    {users
                      ? x.login +
                        " · " +
                        (x.role === "admin" ? "管理员" : "教师")
                      : x.name +
                        " · " +
                        x.data.features +
                        " · " +
                        (x.data.backup ? "备用" : "主模型")}
                  </span>
                  <em>
                    {users
                      ? x.status === "active"
                        ? "正常"
                        : "已停用"
                      : x.enabled
                        ? "已启用"
                        : "未启用"}
                  </em>
                </div>
                <div className="row">
                  {models && (
                    <button
                      onClick={async () => {
                        if (
                          confirm(
                            "将发起一次真实文本请求，可能产生费用。继续？",
                          )
                        ) {
                          try {
                            await api("/admin/models/" + x.id + "/test", {});
                            alert("连接成功");
                          } catch (e) {
                            warn(e);
                          }
                        }
                      }}
                    >
                      测试连接
                    </button>
                  )}
                  <button onClick={() => open({ ...x, ...x.data })}>
                    编辑
                  </button>
                </div>
              </div>
            ))}
          {!list.some((x) =>
            (
              x.name +
              (x.login || "") +
              (models ? x.data.displayName || "" : "")
            ).includes(term),
          ) && <Empty>{term ? "没有匹配记录" : "暂无" + label}</Empty>}
        </section>
      )}
      {edit && models && (
        <ModelEditor
          initial={edit}
          close={() => open(null)}
          saved={() => bump((x) => x + 1)}
        />
      )}
      {edit && users && (
        <FormBox
          inlineErrors
          title={label + "资料"}
          initial={edit}
          close={() => open(null)}
          fields={[
            ["name", "姓名", "text", 1],
            ["login", "登录账号", "text", 1],
            [
              "password",
              edit.id
                ? "重置密码（留空不改，至少 6 位，含英文字母和数字）"
                : "密码（至少 6 位，含英文字母和数字）",
              "password",
              !edit.id,
            ],
            ...(edit.id && edit.role === "teacher"
              ? [
                  [
                    "status",
                    "状态",
                    [
                      { id: "active", name: "正常" },
                      { id: "disabled", name: "停用" },
                      { id: "deleted", name: "删除" },
                    ],
                    1,
                  ],
                ]
              : []),
            ...(edit.id
              ? [
                  [
                    "transfer",
                    "将全部学生移交给",
                    list.filter(
                      (x) => x.id !== edit.id && x.status === "active",
                    ),
                  ],
                ]
              : []),
          ]}
          submit={async (b) => {
            if (
              (b.transfer || b.status === "deleted") &&
              !confirm("确认执行移交或删除操作？")
            )
              throw Error("已取消");
            await api(path, b);
            if (b.password && b.id === props.me.id) {
              props.passwordChanged();
              return;
            }
            bump((x) => x + 1);
          }}
        />
      )}
    </>
  );
}

function ModelEditor({ initial, close, saved }: any) {
  const [m, set] = useState<any>({
    maxTokens: initial.id ? 4096 : 8192,
    timeout: initial.id ? 60 : 120,
    displayName: initial.name || "",
    provider: "",
    ...initial,
    enabled: initial.id ? initial.enabled : true,
  });
  const [busy, wait] = useState(""),
    [notice, report] = useState("");
  function update(k: string, v: any) {
    set({ ...m, [k]: v });
    report("");
  }
  function field(
    k: string,
    label: string,
    placeholder = "",
    type = "text",
    required = false,
    max?: number,
  ) {
    return (
      <label>
        {label}
        <input
          type={type}
          required={required}
          placeholder={placeholder}
          autoComplete={type === "password" ? "new-password" : "off"}
          min={type === "number" ? (max ? 1 : 0) : undefined}
          max={max}
          step={max ? 1 : "any"}
          value={m[k] ?? ""}
          onChange={(e) => update(k, e.target.value)}
        />
      </label>
    );
  }
  function check(k: string, label: string) {
    return (
      <label>
        <input
          type="checkbox"
          checked={!!m[k]}
          onChange={(e) => update(k, e.target.checked)}
        />
        {label}
      </label>
    );
  }
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const test =
      (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") ===
      "test";
    if (
      busy ||
      (test && !confirm("将发起一次真实文本请求，可能产生费用。继续？"))
    )
      return;
    wait(test ? "test" : "save");
    report("");
    try {
      await api(test ? "/admin/models/test" : "/admin/models", m);
      if (test) report("连接成功，配置尚未保存");
      else {
        saved();
        close();
      }
    } catch (err) {
      warn(err.message || "请求失败");
    } finally {
      wait("");
    }
  }
  return (
    <Modal
      open
      width={768}
      title="添加或编辑模型 · OpenAI 兼容接口"
      onCancel={busy ? undefined : close}
      footer={null}
      className="eduModel"
      closable={!busy}
    >
      <form onSubmit={submit}>
        <fieldset disabled={!!busy}>
          <div className="modelHint">
            密钥由服务端加密保存。测试连接会发起真实请求，可能产生费用。
          </div>
          <div className="modelPair">
            {field("displayName", "配置名称", "阅卷模型", "text", true)}
            {field("provider", "服务商 / 渠道", "自定义渠道")}
          </div>
          {field(
            "url",
            "API Base URL",
            "https://api.example.com/v1",
            "url",
            true,
          )}
          {field(
            "secret",
            "API Key",
            initial.id
              ? "留空保留原密钥，更换地址需重新输入"
              : "请输入 API Key",
            "password",
            !initial.id,
          )}
          {field("name", "模型 ID", "", "text", true)}
          <div className="modelChecks">
            <label>
              <input checked readOnly disabled type="checkbox" />
              文本
            </label>
            {check("vision", "视觉")}
            {check("structured", "结构化输出")}
            {["工具调用", "Embedding", "Rerank"].map((x) => (
              <label key={x} title="暂不支持">
                <input type="checkbox" disabled />
                {x}
              </label>
            ))}
          </div>
          <small>
            灰色扩展能力暂不支持。结构化输出要求渠道支持 JSON 模式。
          </small>
          <div className="modelPair">
            {field("maxTokens", "最大输出 Token", "", "number", true, 131072)}
            {field("timeout", "超时（秒）", "", "number", true, 300)}
          </div>
          <div className="modelPair">
            {field(
              "inputPrice",
              "输入价（元 / 百万 Token）",
              "未定价",
              "number",
            )}
            {field(
              "outputPrice",
              "输出价（元 / 百万 Token）",
              "未定价",
              "number",
            )}
          </div>
          <details>
            <summary>
              功能分配 · {m.features === "*" ? "全部功能" : m.features} ·{" "}
              {m.enabled ? "已启用" : "未启用"} · {m.backup ? "备用" : "主模型"}
            </summary>
            {field(
              "features",
              "功能名用逗号分隔，* 表示全部",
              "",
              "text",
              true,
            )}
            <div className="modelChecks">
              {check("enabled", "启用")}
              {check("backup", "备用渠道")}
            </div>
          </details>
          {notice && <div role="status">{notice}</div>}
          <div className="row">
            <button type="submit" value="test">
              {busy === "test" ? "测试中…" : "测试连接"}
            </button>
            <button type="submit" className="primary">
              {busy === "save" ? "保存中…" : "保存配置"}
            </button>
          </div>
        </fieldset>
      </form>
    </Modal>
  );
}

function ModelAssignments({ version, changed }: any) {
  const path = "/admin/model-assignments";
  const data = useData(path, version);
  const [draft, setDraft] = useState<Record<string, any>>({});
  const [busy, wait] = useState(false);
  const [note, notify] = useState("");
  if (!data) return <section className="panel">正在加载模型分配…</section>;
  const dirty = Object.keys(draft).length > 0;
  function update(name: string, pair: any) {
    setDraft((prev) => ({ ...prev, [name]: pair }));
    notify("");
  }
  async function save() {
    wait(true);
    try {
      await api(path, { versions: data.versions, changes: draft });
      setDraft({});
      notify("分配已保存");
      changed();
    } catch (e) {
      warn(e);
    } finally {
      wait(false);
    }
  }
  return (
    <section className="panel">
      <p>
        未指定时沿用模型渠道的默认分配，图片任务默认仅匹配视觉模型。每个功能均可选择全部已启用模型，手选非视觉模型执行图片任务时可能失败。
      </p>
      {data.routes.map((row) => {
        const name = row.name;
        const selected = draft[name] || row;
        const options = data.options;
        return (
          <div
            className="line"
            key={name}
            style={{ flexWrap: "wrap", gap: 12 }}
          >
            <div style={{ minWidth: 140 }}>
              <b>{name}</b>
              <small style={{ display: "block" }}>
                {row.vision ? "需要视觉 · " : ""}
                {selected.auto
                  ? "待恢复默认"
                  : draft[name]
                    ? "待保存"
                    : row.explicit
                      ? "已指定"
                      : "渠道默认"}
              </small>
            </div>
            <div className="row" style={{ flex: 1, flexWrap: "wrap" }}>
              {["primary", "backup"].map((role) => {
                const primary = role === "primary";
                const label = primary ? "主模型" : "备用模型";
                return (
                  <label key={role} style={{ flex: "1 1 190px", minWidth: 0 }}>
                    {label}
                    <select
                      aria-label={name + label}
                      style={{ width: "100%" }}
                      disabled={
                        busy ||
                        !options.length ||
                        (!primary && !selected.primary)
                      }
                      value={selected[role] || ""}
                      onChange={(e) => {
                        const id = e.target.value;
                        update(name, {
                          primary: primary ? id : selected.primary,
                          backup: primary
                            ? selected.backup === id
                              ? ""
                              : selected.backup
                            : id,
                        });
                      }}
                    >
                      <option value="" disabled={primary}>
                        {!options.length
                          ? "暂无可用模型"
                          : primary
                            ? "请选择主模型"
                            : "未设置"}
                      </option>
                      {options
                        .filter((m) => primary || m.id !== selected.primary)
                        .map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.name}
                            {m.name !== m.model ? " · " + m.model : ""} · #
                            {m.id}
                            {row.vision && !m.vision ? "（非视觉）" : ""}
                          </option>
                        ))}
                    </select>
                  </label>
                );
              })}
              {!row.explicit && !draft[name] ? (
                <button
                  disabled={busy || !row.primary}
                  onClick={() =>
                    update(name, { primary: row.primary, backup: row.backup })
                  }
                >
                  固定当前分配
                </button>
              ) : (
                <button
                  disabled={busy || selected.auto}
                  onClick={() => update(name, { auto: true })}
                >
                  恢复默认
                </button>
              )}
            </div>
          </div>
        );
      })}
      <div
        className="row"
        style={{ marginTop: 16, justifyContent: "flex-end" }}
      >
        <small role="status">{dirty ? "分配有未保存的修改" : note}</small>
        <button disabled={!dirty || busy} onClick={() => setDraft({})}>
          取消修改
        </button>
        <button className="primary" disabled={!dirty || busy} onClick={save}>
          {busy ? "保存中…" : "保存分配"}
        </button>
      </div>
    </section>
  );
}

function intakePackage(b: any) {
  return (
    b.feature === "诊断" &&
    b.docs?.["workflow.json"] &&
    b.docs?.["10/SKILL.md"]
  );
}
function ResourceFiles({ skill, b, set }: any) {
  const [part, select] = useState("SKILL.md");
  const [loading, wait] = useState(false);
  const scoring = skill && b.feature === "阅卷评分";
  const authoring = skill && b.text?.includes("name: eduai-physics-author-v04") && !!b.docs?.["workflow.json"];
  const special =
    skill && (authoring || intakePackage(b) || (scoring && b.docs?.["workflow.json"]));
  const current = special && b.docs[part] !== undefined ? part : "SKILL.md";
  const diagnostic = skill && b.feature === "诊断";
  async function upload(e, mapping = false) {
    const f = e.target.files?.[0];
    if (!f) return;
    if (skill) e.target.value = "";
    wait(true);
    set((x) => ({ ...x, reading: true }));
    try {
      if (mapping) {
        const mappingText = await f.text();
        if (!mappingText.trim()) throw Error("映射文件为空");
        set((x) => ({ ...x, mappingText }));
        return;
      }
      const form = new FormData();
      form.append("file", f);
      const docs = skill
        ? await api(
            "/resources/package" +
              (scoring
                ? "?scoring=true"
                : diagnostic
                  ? "?diagnostic=true"
                  : ""),
            form,
          )
        : {};
      const text = skill ? docs["SKILL.md"] : await f.text();
      select("SKILL.md");
      set((x) => ({ ...x, name: x.name || f.name, docs, text,
        ...(scoring ? { scoringFile: f.name, scoringStatus: "解析成功，待保存" } : {}) }));
    } catch (e) {
      warn(e);
    } finally {
      wait(false);
      set((x) => ({ ...x, reading: false }));
    }
  }
  return (
    <>
      <label>
        {scoring
          ? "上传理科评分包（ZIP）"
          : skill
            ? "上传技能（MD / ZIP）"
            : "上传知识库正文（MD）"}
        <input
          type="file"
          hidden={scoring}
          style={scoring ? {display:"none"} : undefined}
          accept={scoring ? ".zip" : skill ? ".md,.zip" : ".md"}
          disabled={loading}
          onChange={(e) => upload(e)}
        />
        {scoring && (
          <span className="row" style={{cursor:"pointer", overflowWrap:"anywhere"}}>
            <span style={{color:"var(--primary, #08796e)", textDecoration:"underline"}}>
              {special ? "重新选择 ZIP" : "选择 ZIP"}
            </span>
            <span role="status">
              {loading ? "正在解析…" : special
                ? [b.scoringStatus || "已保存", b.scoringFile, Object.keys(b.docs).length + " 个文件"].filter(Boolean).join(" · ")
                : "尚未选择评分包"}
            </span>
          </span>
        )}
      </label>
      {scoring && (
        <small>
          启用后自动用于普通 AI 阅卷和入学诊断。个人优先于公共，手动指定的普通阅卷技能优先。无需绑定知识库。同一老师的相同试卷复用细则，保存新版本后重新生成。
        </small>
      )}
      {authoring && <small>绑定对应学段的物理 V2.0 后，助教与错题本共用此包。生活情景需要管理员分配命题插画渠道。</small>}
      {diagnostic && (
        <small>
          入学诊断请上传包含主 SKILL.md、workflow.json 和 01–10 子技能的
          ZIP，再绑定已启用的映射知识库。普通诊断仍可用单个 MD。
        </small>
      )}
      {!skill && ["初中", "高中"].includes(b.stage) && (
        <>
          <label>
            知识模块映射（JSON，{b.stage}物理）
            <small>请选「{b.stage}映射.json」，不要选择目录或编号文件。</small>
            <input
              type="file"
              accept=".json,application/json"
              disabled={loading}
              onChange={(e) => upload(e, true)}
            />
          </label>
          {b.mappingText !== undefined && (b.mappingText || b.pointCount) ? (
            <details>
              <summary>查看与编辑映射 JSON</summary>
              <textarea
                aria-label="映射 JSON"
                rows={10}
                style={{ width: "100%" }}
                value={b.mappingText}
                onChange={(e) => set({ ...b, mappingText: e.target.value })}
              />
            </details>
          ) : (
            <small>
              普通知识库可只上传 MD。入学诊断需配套上传
              JSON，保存时校验编号与名称。
            </small>
          )}
        </>
      )}
      {special ? (
        <label>
          {authoring ? "命题 V0.4 · 编辑模块（"+Object.keys(b.docs).length+" 个文件）" : scoring ? "编辑评分规则与案例" : "编辑诊断模块"}
          <select value={current} onChange={(e) => select(e.target.value)}>
            {[
              "SKILL.md",
              ...Object.keys(b.docs)
                .filter(
                  (k) =>
                    (authoring && k !== "SKILL.md" && k !== "workflow.json") ||
                    k.endsWith("/SKILL.md") ||
                    (scoring && k.startsWith("评分案例/")),
                )
                .sort(),
              "workflow.json",
            ].map((k) => (
              <option key={k} value={k}>
                {k === "SKILL.md"
                  ? "主技能"
                  : k === "workflow.json"
                    ? "执行流程 · workflow.json"
                    : authoring ? k : b.docs[k].split("\n")[0].replace(/^#+\s*/, "") || k}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <small>{Object.keys(b.docs || {}).join(" · ")}</small>
      )}
      <label>
        {special ? current : "正文"}
        <textarea
          rows={10}
          required
          value={(current === "SKILL.md" ? b.text : b.docs[current]) || ""}
          onChange={(e) => {
            const value = e.target.value;
            set({
              ...b,
              ...(current === "SKILL.md" ? { text: value } : {}),
              ...(special ? { docs: { ...b.docs, [current]: value } } : {}),
            });
          }}
        />
      </label>
      {loading && <small>正在读取文件…</small>}
    </>
  );
}
