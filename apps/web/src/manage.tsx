import React, { useState } from "react";
import {
  api,
  useData,
  FormBox,
  Sel,
  Empty,
  features,
  grades,
  stages,
  task,
} from "./shared";

function Resources({ admin, me, page }: any) {
  const [v, bump] = useState(0),
    [edit, open] = useState<any>(),
    [term, search] = useState("");
  const entries = useData("/resources", v) || [],
    catalog = useData("/catalog", v) || [];
  const list = entries.filter((x) => x.kind === page && x.name.includes(term));
  const skill = page === "技能";
  const close = () => open(null);
  const done = () => bump((x) => x + 1);
  return (
    <>
      <div className="line">
        <input
          placeholder={"搜索" + page}
          value={term}
          onChange={(e) => search(e.target.value)}
        />
        <div className="row">
          {admin && !skill && (
            <button onClick={() => open({ catalog: true })}>
              维护教材目录
            </button>
          )}
          <button
            className="primary"
            onClick={() =>
              open({ stage: "初中", kind: page, feature: skill ? "诊断" : "" })
            }
          >
            ＋ 新建{page}
          </button>
        </div>
      </div>
      {!list.length && (
        <Empty>
          暂无{page}，支持在线编辑或上传{skill ? " MD / ZIP" : " Markdown"}
        </Empty>
      )}
      {list.map((x) => (
        <section className="panel" key={x.id}>
          <div className="line">
            <b>
              {x.name} · v{x.version}
            </b>
            <em>
              {x.stage} · {x.public ? "公共" : "私有"} ·{" "}
              {x.enabled ? "已启用" : "未启用"}
            </em>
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
                        .filter((c) => c.stage === x.stage && c.kind === "章节")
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
            <button
              onClick={async () => {
                const query = prompt("输入检索词");
                if (query) {
                  const r = await api("/resources/" + x.id + "/search", {
                    query,
                  });
                  alert(
                    r.hits
                      .map(
                        (h) =>
                          "段落 " + h.section + " · " + h.text.slice(0, 200),
                      )
                      .join("\n") || "未命中",
                  );
                }
              }}
            >
              检索测试
            </button>
          )}
          <details>
            <summary>查看内容</summary>
            <pre>{x.data.text}</pre>
          </details>
        </section>
      ))}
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
  if (!path) return <Resources {...props} />;
  if (usage) {
    const filtered = list.filter(
      (r) =>
        !term ||
        r.feature.includes(term) ||
        r.created.includes(term) ||
        people.find((x) => x.id === r.owner)?.name.includes(term),
    );
    return (
      <section className="panel">
        <input
          placeholder="姓名、日期或功能"
          value={term}
          onChange={(e) => search(e.target.value)}
        />
        <h3>模型调用明细 · {filtered.length} 次</h3>
        <p>
          累计已报告{" "}
          {filtered.reduce((a, x) => a + (x.input || 0) + (x.output || 0), 0)}{" "}
          Token · 未定价 {filtered.filter((x) => x.cost == null).length} 次
        </p>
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
        {!list.length && <Empty />}
      </section>
    );
  }
  const label = users ? "用户" : "模型";
  return (
    <section className="panel">
      <div className="line">
        <input
          placeholder={"搜索" + label}
          value={term}
          onChange={(e) => search(e.target.value)}
        />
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
          新增{users ? "教师" : label}
        </button>
      </div>
      {list
        .filter((x) => (x.name + (x.login || "")).includes(term))
        .map((x) => (
          <div className="line" key={x.id}>
            <b>{x.name}</b>
            <span>
              {users
                ? x.login + " · " + (x.role === "admin" ? "管理员" : "教师")
                : x.data.features + " · " + (x.data.backup ? "备用" : "主模型")}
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
            {models && (
              <button
                onClick={async () => {
                  if (confirm("将发起一次真实文本请求，可能产生费用。继续？")) {
                    await api("/admin/models/" + x.id + "/test", {});
                    alert("连接成功");
                  }
                }}
              >
                测试连接
              </button>
            )}
            <button onClick={() => open({ ...x, ...x.data })}>编辑</button>
          </div>
        ))}
      {!list.length && <Empty />}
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
                  ...(edit.id && edit.role === "teacher" ? [
                    ["status", "状态", [
                      { id: "active", name: "正常" },
                      { id: "disabled", name: "停用" },
                      { id: "deleted", name: "删除" },
                    ], 1],
                  ] : []),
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
    </section>
  );
}
