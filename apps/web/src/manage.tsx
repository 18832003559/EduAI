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
  grades,
  stages,
  task,
} from "./shared";

function KnowledgeDetail({ entry, entries, close }: any) {
  const [query, setQuery] = useState(""),
    [hits, setHits] = useState<any[]>(),
    [busy, setBusy] = useState(false);
  const headings = entry.data.text
    .split(/\r?\n/)
    .filter((line) => /^#{1,6}\s/.test(line));
  const skills = entries
    .filter((x) => x.data.knowledge === entry.id)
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
  const list = entries.filter(
    (x) =>
      x.kind === page && x.name.includes(term) && (!stage || x.stage === stage),
  );
  const skill = page === "技能";
  const close = () => open(null);
  const done = () => bump((x) => x + 1);
  return (
    <>
      <div className="pageTitle">
        <h1>{page}</h1>{" "}
        <div className="row">
          {admin && !skill && (
            <button onClick={() => open({ catalog: true })}>
              维护教材目录
            </button>
          )}
          <button
            className="primary"
            onClick={() =>
              open({
                stage: stage || "初中",
                kind: page,
                feature: skill ? "诊断" : "",
              })
            }
          >
            ＋ {skill ? "添加技能" : "新建知识库"}
          </button>
        </div>
      </div>
      <div className="line">
        {skill ? (
          <small>物理 · 支持导入 Markdown、完整 ZIP 技能包或在线编辑</small>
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
        {list.map((x) => (
          <section className="panel" key={x.id}>
            <div className="line">
              <div className="row">
                <h2>{x.name}</h2>
                <em className="blueTag">{x.stage}物理</em>
                {skill && <em>{x.feature}</em>}
                <em>{x.public ? "公共" : "个人"}</em>
                <em>v{x.version}</em>
                <em className={x.enabled ? "" : "mutedTag"}>
                  {x.enabled ? "已启用" : "未启用"}
                </em>
              </div>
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
            </div>
            {skill && (
              <>
                <p>
                  关联知识库　
                  {entries.find((k) => k.id === x.data.knowledge)?.name || "无"}
                  　模型　{x.data.model ? "#" + x.data.model : "按功能分配"}
                </p>
                <div className="excerpt">{x.data.text?.slice(0, 98)}</div>
              </>
            )}
            <div className="line">
              <small>
                {skill
                  ? x.feature +
                    " · " +
                    Object.keys(x.data.docs || {}).length +
                    " 个文件"
                  : entries.filter((r) => r.data.knowledge === x.id).length +
                    " 个关联技能"}
              </small>
              {skill &&
                ["诊断", "助教", "识题", "生成答案", "组卷"].includes(
                  x.feature,
                ) && (
                  <button
                    onClick={async () => {
                      const promptText = prompt(
                        "输入脱敏试跑材料。将调用模型并记录用量，不写入学生档案。",
                      );
                      if (promptText) {
                        const result = await task({
                          feature: x.feature,
                          trial: true,
                          prompt: promptText,
                          stage: x.stage,
                          skill: x.id,
                          directory: catalog
                            .filter(
                              (c) => c.stage === x.stage && c.kind === "章节",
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
              {!skill && (
                <button className="active" onClick={() => view(x)}>
                  查看与检索
                </button>
              )}{" "}
            </div>
            <details>
              <summary>查看内容</summary>
              <pre>{x.data.text}</pre>
            </details>
          </section>
        ))}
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
          fields={[
            ["kind", "类型", ["教材", "章节", "知识点"], 1],
            ["stage", "学段", stages, 1],
            ["grade", "年级", grades, 1],
            ["name", "名称", "text", 1],
            ["parent", "上级目录", catalog],
          ]}
          close={close}
          submit={async (b) => {
            await api("/catalog", b);
            done();
          }}
        />
      ) : (
        edit && (
          <FormBox
            title={page + "配置"}
            initial={edit}
            fields={[
              ["name", "名称", "text", 1],
              ["stage", "学段", stages, 1],
              ...(skill ? [["feature", "应用功能", features, 1]] : []),
              ["enabled", "启用", "check"],
              ...(admin ? [["public", "全平台公共", "check"]] : []),
            ]}
            close={close}
            submit={async (b) => {
              await api("/resources", {
                ...b,
                versions: undefined,
                data: undefined,
              });
              done();
            }}
          >
            {(b, set) => (
              <>
                {skill && (
                  <label>
                    绑定知识库
                    <Sel
                      options={entries.filter(
                        (x) =>
                          x.kind === "知识库" &&
                          x.stage === b.stage &&
                          x.enabled,
                      )}
                      value={b.knowledge}
                      onChange={(knowledge) => set({ ...b, knowledge })}
                    />
                  </label>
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
                        if (r) set({ ...b, ...r, ...r.data });
                      }}
                    />
                  </label>
                )}
                <label>
                  上传文件
                  <input
                    type="file"
                    accept={skill ? ".md,.zip" : ".md"}
                    onChange={async (e) => {
                      let f = e.target.files[0];
                      if (!f) return;
                      let form = new FormData();
                      form.append("file", f);
                      const docs = skill
                        ? await api("/resources/package", form)
                        : {};
                      set({
                        ...b,
                        name: b.name || f.name,
                        docs,
                        text: skill ? docs["SKILL.md"] : await f.text(),
                      });
                    }}
                  />
                </label>
                <small>{Object.keys(b.docs || {}).join(" · ")}</small>
                <label>
                  正文
                  <textarea
                    rows={9}
                    required
                    value={b.text || ""}
                    onChange={(e) => set({ ...b, text: e.target.value })}
                  />
                </label>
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
        <section className="panel">
          {features.map((feature) => {
            const matches = list.filter(
              (m) =>
                m.enabled &&
                (m.data.features === "*" || m.data.features.includes(feature)),
            );
            return (
              <div className="line" key={feature}>
                <b>{feature}</b>
                <div className="row">
                  {matches.length ? (
                    matches.map((m) => (
                      <button
                        key={m.id}
                        onClick={() => open({ ...m, ...m.data })}
                      >
                        {m.name} · {m.data.backup ? "备用" : "主模型"}
                      </button>
                    ))
                  ) : (
                    <small>尚未分配</small>
                  )}
                  <button
                    onClick={() => open({ features: feature, enabled: false })}
                  >
                    添加渠道
                  </button>
                </div>
              </div>
            );
          })}
        </section>
      ) : (
        <section className={users ? "panel" : "modelList"}>
          <input
            placeholder={"搜索" + label}
            value={term}
            onChange={(e) => search(e.target.value)}
          />
          {list
            .filter((x) => (x.name + (x.login || "")).includes(term))
            .map((x) => (
              <div className={users ? "line" : "panel line"} key={x.id}>
                <div className="row">
                  <b>{x.name}</b>
                  <span>
                    {users
                      ? x.login +
                        " · " +
                        (x.role === "admin" ? "管理员" : "教师")
                      : x.data.features +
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
                          await api("/admin/models/" + x.id + "/test", {});
                          alert("连接成功");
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
          {!list.some((x) => (x.name + (x.login || "")).includes(term)) && (
            <Empty>{term ? "没有匹配记录" : "暂无" + label}</Empty>
          )}
        </section>
      )}
      {edit && (
        <FormBox
          title={label + "资料"}
          initial={edit}
          close={() => open(null)}
          fields={
            users
              ? [
                  ["name", "姓名", "text", 1],
                  ["login", "登录账号", "text", 1],
                  [
                    "password",
                    edit.id ? "重置密码（留空不改）" : "密码（至少十位）",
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
                ]
              : [
                  ["name", "模型 ID", "text", 1],
                  ["url", "HTTPS Base URL（含 /v1）", "url", 1],
                  [
                    "secret",
                    edit.id ? "更换 API Key（留空不改）" : "API Key",
                    "password",
                    !edit.id,
                  ],
                  ["features", "功能名逗号分隔，* 表示全部", "text", 1],
                  ["inputPrice", "每百万输入价格", "number"],
                  ["outputPrice", "每百万输出价格", "number"],
                  ["vision", "支持图片", "check"],
                  ["backup", "备用渠道", "check"],
                  ["enabled", "启用", "check"],
                ]
          }
          submit={async (b) => {
            if (
              (b.transfer || b.status === "deleted") &&
              !confirm("确认执行移交或删除操作？")
            )
              throw Error("已取消");
            await api(path, b);
            bump((x) => x + 1);
          }}
        />
      )}
    </>
  );
}
