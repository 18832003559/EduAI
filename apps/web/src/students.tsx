import { Reference, ReviewAll, reviewChange, noAnswer } from "./markReview";
import { Intake, IntakeReport } from "./intake";
import { sheetFile } from "./sheetUpload";
import React, { useState } from "react";
import "./grading.css";
import { Sparkles } from "lucide-react";
import { Modal, message } from "antd";
import {
  api,
  warn,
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
const studentStatuses = ["在读", "暂停", "结课"];
const studentFields = [
  ["name", "学生姓名", "text", 1],
  ["number", "学生编号", "text", 1],
  ["book", "", "studentBook"],
  ["status", "状态", studentStatuses, 1],
  ["renewals", "续费次数", "number", 1],
  ["school", "学校"],
  ["enrolled", "入学日期", "date"],
  ["score", "入学成绩", "number"],
  ["total", "满分", "number"],
  ["target", "目标分", "number"],
  ["memo", "备注", "area"],
];
function GradePicker({ initial, student, exams, close, done, setNotice }: any) {
  const profile = useData(exams ? "" : "/students/" + student.id);
  const [id, choose] = useState(initial?.id);
  const papers = (exams || profile?.exams || []).filter(
    (p) =>
      p.status !== "批改中" && (p.status !== "已归档" || p.id === initial?.id),
  );
  const p = papers.find((p) => p.id === id) || papers[0];
  if (!p)
    return (
      <Modal
        open
        title={"批改答卷 · " + student.name}
        onCancel={close}
        footer={null}
      >
        <Empty>
          {(exams || profile?.exams)?.some((x) => x.status === "批改中")
            ? "试卷正在后台批改，请在考试记录中查看进度。"
            : profile || exams
              ? "暂无待批改试卷，请先为学生出卷。"
              : "正在加载试卷…"}
        </Empty>
      </Modal>
    );
  return (
    <Grade
      key={p.id}
      stage={student.stage}
      paper={p}
      papers={papers}
      setNotice={setNotice}
      choose={choose}
      close={close}
      done={done}
    />
  );
}
function maximum(p) {
  return +p.data.items.reduce((sum, q) => sum + Number(q.points), 0).toFixed(2);
}
function PaperView({ paper: p, student, close }: any) {
  const d = p.data || {};
  const items = d.items || [];
  const total = +items
    .reduce((sum: number, q: any) => sum + Number(q.points || 0), 0)
    .toFixed(2);
  const link = (fid: string) =>
    base + "/files/" + fid + "/download?student=" + student;
  return (
    <Modal
      open
      width={850}
      title={"查看试卷 · " + (d.title || "试卷")}
      onCancel={close}
      footer={null}
    >
      <div className="sheet">
        <h2>{d.title}</h2>
        <center>
          {d.name && "姓名 " + d.name + "　"}
          {d.date && d.date + "　"}
          {d.minutes ? d.minutes + " 分钟　" : ""}
          满分 {total} 分
        </center>
        {d.external && (
          <p>
            {d.paperFile && (
              <a target="_blank" rel="noreferrer" href={link(d.paperFile)}>
                查看原题卷
              </a>
            )}
            {d.paperFile && d.keyFile && "　"}
            {d.keyFile && (
              <a target="_blank" rel="noreferrer" href={link(d.keyFile)}>
                查看参考答案
              </a>
            )}
          </p>
        )}
        {items.length ? (
          items.map((q: any, i: number) => (
            <div key={q.id || i}>
              {items[i - 1]?.kind !== q.kind && <h3>{q.kind}</h3>}
              {i + 1}.（{q.points} 分）
              <Stem q={q} student={student} />
            </div>
          ))
        ) : (
          <Empty>这份试卷暂无题目内容</Empty>
        )}
      </div>
    </Modal>
  );
}
function Grade({
  paper: p,
  papers,
  choose,
  close,
  done,
  setNotice,
  stage,
}: any) {
  const archived = p.status === "已归档";
  const versions =
    useData(archived ? "/attempts/" + p.id + "/revisions" : "") || [];
  const [review, set] = useState<any>(
    p.review?.answers
      ? p.review
      : {
          date: today(),
          files: [],
          ...p.review,
          answers: p.data.items.map(() => ({ score: "", confirmed: false })),
        },
  );
  const [pending, wait] = useState(false);
  const [gradeError, setGradeError] = useState("");
  const [checking, show] = useState(archived || !!p.review?.answers);
  const [index, jump] = useState(0);
  const scoreInput = React.useRef<HTMLInputElement>(null);
  const [attempted, setAttempted] = useState(false);
  const [previews, preview] = useState<string[]>([]);
  const link = (fid) =>
    base + "/files/" + fid + "/download?student=" + p.student;
  async function uploadAnswers(files: File[]) {
    setGradeError("");
    wait(true);
    try {
      for (const file of files) {
        const body = new FormData();
        body.append("file", await sheetFile(file));
        const f = await api("/files?student=" + p.student, body);
        set((r) => ({ ...r, files: [...(r.files || []), f.id] }));
        if (f.mime === "image/jpeg") preview((prev) => [...prev, f.id]);
      }
    } catch (error) {
      setGradeError(error.message || "处理失败，请重试");
    } finally {
      wait(false);
    }
  }
  function patch(i, v) {
    set((r) => ({
      ...r,
      answers: r.answers.map((a, n) => (i === n ? { ...a, ...v } : a)),
    }));
  }
  async function read() {
    wait(true);
    try {
      setGradeError("");
      await api("/jobs", {
        student: p.student,
        paper: p.id,
        paperVersion: p.version,
        feature: "阅卷",
        files: review.files,
        skill: review.skill,
        prompt: review.prompt,
      });
      close();
      done();
      setNotice("已提交后台批改，请在学生档案的考试记录查看进度。");
    } catch (error) {
      setGradeError(error.message || "处理失败，请重试");
    } finally {
      wait(false);
    }
  }
  async function save(action) {
    wait(true);
    try {
      setGradeError("");
      await api("/attempts/" + p.id + "/" + action, {
        ...review,
        version: p.version,
      });
      done();
      close();
    } catch (error) {
      setGradeError(error.message || "处理失败，请重试");
    } finally {
      wait(false);
    }
  }
  const items = p.data.items,
    q = items[index],
    a = review.answers[index];
  const scored = (ans) => ans.score !== "" && ans.score != null;
  const lost = (ans, i) =>
    scored(ans) && Number(ans.score) < Number(items[i].points);
  const doubt = (ans) => !!ans?.needsReview && !ans?.confirmed;
  const total = review.answers.reduce((n, v) => n + Number(v.score || 0), 0);
  function problem(v, i) {
    if (!scored(v)) return "尚未评分，请填写得分";
    if (+v.score > 0 && (noAnswer(v.answer) || (v.status && !String(v.answer || "").trim())))
      return "未作答不能得分，请核对作答";
    if (+v.score < 0 || +v.score > +items[i].points)
      return "得分超出范围";
    if (!v.confirmed) return "请确认已复核";
    return "";
  }
  const issues = review.answers.map(problem);
  const invalid = issues.findIndex(Boolean);
  const missingScores = review.answers.flatMap((v, i) => scored(v) ? [] : [i + 1]);
  const attachments = (
    <div className="markFiles">
      {p.data.external &&
        [p.data.paperFile, p.data.keyFile].map(
          (fid, i) =>
            fid && (
              <a key={i} href={link(fid)} target="_blank">
                {i ? "参考标准" : "原题卷"} ↗
              </a>
            ),
        )}
      {review.files?.map((fid, i) => (
        <div key={fid}>
          <a href={link(fid)} target="_blank">
            {!checking && previews.includes(fid) && (
              <img src={link(fid)} alt={"答卷 " + (i + 1)} />
            )}
            查看答卷 {i + 1} ↗
          </a>
          {!checking && (
            <button
              disabled={pending}
              onClick={() =>
                set({ ...review, files: review.files.filter((x) => x !== fid) })
              }
            >
              移除
            </button>
          )}
        </div>
      ))}
    </div>
  );
  if (!checking)
    return (
      <Modal
        open
        className="eduMark"
        width={660}
        title={"批改答卷 · " + p.data.name}
        onCancel={close}
        footer={null}
        maskClosable={false}
        closable={!pending}
        keyboard={!pending}
      >
        {gradeError && <p role="alert">{gradeError}</p>}
        <label>
          关联试卷
          <select
            disabled={pending}
            value={p.id}
            onChange={(e) => {
              const next = e.target.value;
              if (review.files?.length || review.prompt || review.skill) {
                Modal.confirm({
                  title: "切换试卷？",
                  content: "本次未保存的答卷选择和说明会清空。",
                  okText: "切换",
                  cancelText: "取消",
                  onOk: () => choose(next),
                });
              } else choose(next);
            }}
          >
            {papers.map((x) => (
              <option key={x.id} value={x.id}>
                {x.data.title}（{maximum(x)} 分） · {x.data.date} #{x.id}
              </option>
            ))}
          </select>
        </label>
        <label>
          学生答卷（可预览图片）
          <input
            disabled={pending}
            type="file"
            accept="image/*,application/pdf"
            multiple
            onChange={(e) => {
              const files = Array.from(e.target.files || []);
              e.target.value = "";
              if (files.length) uploadAnswers(files);
            }}
          />
        </label>
        {attachments}
        <small>
          支持多张照片或 PDF。保留题号和小问编号，不会的题或空可单独写“××”或“XX”。
        </small>
        <details>
          <summary>作答说明、文字答案与阅卷技能</summary>
          <label>
            作答说明或文字答案
            <textarea
              disabled={pending}
              value={review.prompt || ""}
              onChange={(e) => set({ ...review, prompt: e.target.value })}
            />
          </label>
          <SkillPick
            feature="阅卷"
            stage={stage}
            value={review.skill}
            set={(skill) => set({ ...review, skill })}
          />
        </details>
        <button
          className="primary markStart"
          disabled={pending}
          onClick={() =>
            review.files?.length || review.prompt?.trim()
              ? read()
              : setGradeError("请上传答卷或填写文字答案")
          }
        >
          <Sparkles size={18} />
          {pending ? "正在提交…" : "开始自动批卷"}
        </button>
        <button
          className="linkBtn"
          disabled={pending}
          onClick={() => show(true)}
        >
          {p.review?.answers ? "继续复核" : "手动批改"}
        </button>
      </Modal>
    );
  return (
    <Modal
      open
      className="eduMark"
      width={1060}
      title={"阅卷 · " + p.data.name + " / " + p.data.title}
      onCancel={close}
      footer={null}
      maskClosable={false}
      closable={!pending}
      keyboard={!pending}
    >
      <div className="markNav">
        <div>
          {items.map((item, i) => (
            <button
              key={i}
              aria-current={i === index ? "step" : undefined}
              className={
                doubt(review.answers[i])
                  ? "doubt"
                  : lost(review.answers[i], i)
                    ? "loss"
                    : review.answers[i].confirmed
                      ? "checked"
                      : ""
              }
              onClick={() => jump(i)}
            >
              {i + 1}
            </button>
          ))}
        </div>

        <small>
          绿色为正确，红色为失分题，黄色需要人工复核
          <br />
          已复核 {review.answers.filter((x) => x.confirmed).length} /{" "}
          {items.length}
        </small>
      </div>
      <div className="markGrid">
        <section>
          <h3>第 {index + 1} 题 · 学生答卷</h3>
          <div className="markStem">
            <Stem q={q} columns student={p.student} />
          </div>
          <div className="markBox">
            <label>
              学生作答
              <textarea
                rows={Math.min(
                  18,
                  Math.max(3, String(a.answer || "").split("\n").length + 1),
                )}
                style={{ resize: "vertical", whiteSpace: "pre-wrap" }}
                value={a.answer || ""}
                onChange={(e) =>
                  patch(index, {
                    answer: e.target.value,
                    confirmed: false,
                    needsReview: true,
                  })
                }
              />
            </label>
          </div>
          {a.status && !a.answer?.trim() && (
            <small>请核对缺页和漏识别，作答留空复核后计 0 分。</small>
          )}
          {a.status && !a.answer?.trim() && (
            <button
              disabled={pending}
              onClick={() =>
                patch(index, { answer: "空白", score: 0, confirmed: true })
              }
            >
              确认未作答（0 分）
            </button>
          )}
          {attachments}
          {!archived && (
            <button
              className="linkBtn"
              disabled={pending}
              onClick={() => show(false)}
            >
              返回答卷设置
            </button>
          )}
        </section>
        <section>
          <div className="row">
            <em>{q.kind}</em>
            <em>{q.level || "难度未定"}</em>
            {q.difficulty_value != null && <em>系数 {q.difficulty_value}</em>}
            <small>
              {q.chapter} ·{" "}
              {p.data.external ? "外部试卷" : q.public ? "公共" : "私有"}
            </small>
          </div>
          <button
            className="markFocus"
            aria-label={a.focusSelected ? "已添加巩固" : "添加巩固"}
            aria-pressed={!!a.focusSelected}
            onClick={() => patch(index, { focusSelected: !a.focusSelected })}
          >
            {a.focusSelected ? "已添加巩固" : "添加巩固"}
          </button>
          <div className="markBox">
            <Reference text={q.data.answer} />
            <div>{q.data.analysis}</div>
            {q.data.rubric && <div>采分点　{q.data.rubric}</div>}
          </div>
          <label>
            教师确认得分 · 满分 {q.points} 分
            <input
              type="number"
              min="0"
              max={q.points}
              ref={scoreInput}
              step="0.01"
              value={a.score ?? ""}
              onChange={(e) =>
                patch(index, { score: e.target.value, confirmed: false })
              }
            />
          </label>
          <div className="row">
            <button
              disabled={!!a.status && (!a.answer?.trim() || noAnswer(a.answer))}
              className="checked"
              onClick={() => patch(index, { score: q.points, confirmed: true })}
            >
              判全对
            </button>
            <button
              className="loss"
              onClick={() => patch(index, { score: 0, confirmed: true })}
            >
              判错
            </button>
            <button
              disabled={index === items.length - 1}
              onClick={() => jump(index + 1)}
            >
              下一题
            </button>
            <label>
              <input
                type="checkbox"
                checked={!!a.confirmed}
                onChange={(e) =>
                  patch(index, reviewChange(a, "confirmed", e.target.checked))
                }
              />{" "}
              已复核
            </label>
          </div>
          <label>
            失分原因
            <select
              value={a.lossReason || ""}
              onChange={(e) => patch(index, { lossReason: e.target.value })}
            >
              {[
                "",
                "概念不清",
                "审题错误",
                "公式运用错误",
                "计算错误",
                "单位错误",
                "步骤不完整",
                ...(a.science
                  ? ["推理错误", "表达不规范", "实验分析错误", "作图错误"]
                  : []),
                "未作答",
                "其他",
              ].map((x) => (
                <option key={x} value={x}>
                  {x || "待确认"}
                </option>
              ))}
            </select>
          </label>
          <label>
            批改说明或疑点
            <textarea
              rows={Math.min(
                12,
                Math.max(2, String(a.reason || "").split("\n").length),
              )}
              value={a.reason || ""}
              onChange={(e) => patch(index, { reason: e.target.value })}
            />
          </label>
          {q.data.mistake && (
            <label>
              复测错误原因
              <textarea
                value={a.retestErrorReason || ""}
                onChange={(e) =>
                  patch(index, { retestErrorReason: e.target.value })
                }
              />
            </label>
          )}
        </section>
      </div>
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
      <div className="row">
        <label>
          实际作答日期
          <input
            type="date"
            value={review.date}
            onChange={(e) => set({ ...review, date: e.target.value })}
          />
        </label>
        {archived && (
          <label>
            更正原因
            <input
              value={review.reason || ""}
              onChange={(e) => set({ ...review, reason: e.target.value })}
            />
          </label>
        )}
      </div>
      <div className="markSummary">
        {(gradeError || (attempted && invalid >= 0)) && (
          <div role="alert" style={{ width: "100%", color: "#b42318" }}>
            {gradeError || ("第 " + (invalid + 1) + " 题" + issues[invalid] +
              (missingScores.length ? "。未评分题号：" + missingScores.join("、") : ""))}
          </div>
        )}
        <strong>
          得分 {+total.toFixed(2)} / {maximum(p)} ·{" "}
          {review.answers.filter(lost).length} 道失分
        </strong>
        {!archived && (
          <button disabled={pending} onClick={() => save("save")}>
            保存草稿
          </button>
        )}
        <ReviewAll
          answers={review.answers}
          flag="confirmed"
          update={(answers) => set({ ...review, answers })}
          disabled={pending}
        />
        <button
          className="primary"
          disabled={pending}
          onClick={() => {
            if (invalid >= 0) {
              setGradeError("");
              setAttempted(true);
              jump(invalid);
              requestAnimationFrame(() => {
                scoreInput.current?.focus({ preventScroll: true });
                scoreInput.current?.scrollIntoView({ block: "center" });
              });
              return;
            }
            save(archived ? "correct" : "confirm");
          }}
        >
          {archived ? "提交更正" : "确认成绩并归档错题"}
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
const variantModes = {
  基础巩固: "减少步骤，先检查基础概念或单一物理关系。",
  同类变式: "保留模型和关键解法，改变条件组合或表达方式。",
  逆向变式: "交换已知量和未知量，检查能否反向推理。",
  情景迁移: "用新的生活场景考查同一物理关系。",
  综合提升: "串联至少两个已学考点，设置递进问题。",
};
function Variants({ s, selection, close, go }: any) {
  const [b, set] = useState<any>({
      feature: "变式",
      student: s.id,
      mistakes: selection,
      variantMode: "同类变式",
      perMistake: "5",
      prompt: "保留原题核心考点，针对已有错因设计，避免只换数字。",
    }),
    [items, show] = useState<any[]>([]),
    [job, setJob] = useState(""),
    [busy, wait] = useState(false);
  function update(next: any) {
    set(next);
    show([]);
    setJob("");
  }
  return (
    <Modal
      width={760}
      open
      title={"错题变式 · " + s.name}
      onCancel={close}
      footer={null}
    >
      <fieldset disabled={busy} style={{ border: 0, padding: 0, minWidth: 0 }}>
        <Fields value={b} set={update} fields={[
          ["variantMode", "变式模式", Object.keys(variantModes), true],
          ["perMistake", "每道错题生成数量", ["1", "2", "3", "4", "5"], true],
          ["prompt", "补充要求", "area"],
        ]} />
        <p>{variantModes[b.variantMode]} 预计生成 {selection.length * Number(b.perMistake)} 题。</p>
        <label>命题技能
          <SkillPick value={b.skill} feature="变式" stage={s.stage}
            set={(skill) => update({ ...b, skill })} />
        </label>
        <small>选择已绑定本学段知识库的命题 V0.4，可逐题检索考点并独立盲解。修改设置会清空当前候选。</small>
      </fieldset>
      <button
        disabled={busy || !selection.length || !b.variantMode || !b.perMistake}
        onClick={async () => {
          wait(true);
          show([]);
          setJob("");
          try {
            const r = await task({ ...b, perMistake: Number(b.perMistake) });
            if (r.version === "0.4") setJob(r.job);
            show(r.items.map((x, candidate) => ({ ...x, candidate, mistake: String(x.mistake) })));
          } catch (e) {
            warn(e);
          } finally {
            wait(false);
          }
        }}
      >
        {busy ? "生成中…" : "生成变式题"}
      </button>
      {items.map((q, i) => (
        <div className="panel" key={i}>
          <h3>原错题 #{q.mistake} · {b.variantMode}</h3>
          {job && <>
            <p>{q.knowledgePoints.join(" · ")} ｜ {q.method} ｜ {q.ability}</p>
            <p>{q.design}</p>
            {q.images?.["1"] && <img alt="生成题图，请核对图文" style={{maxWidth:"100%",maxHeight:340}} src={base+"/files/"+q.images["1"]+"/download"} />}
            {q.rubric && <details><summary>难度与评分依据</summary>
              <p>{q.difficulty.name} · {q.difficultyReason}</p>
              <p>{q.structure.join(" → ")}</p>
              <p>{q.rubric.join("；")}</p></details>}
            {q.similarity?.length > 0 && <p>相同模型线索，请核对题目差异：{q.similarity.join("、")}</p>}
            <details>
              <summary>{q.edited ? "已修改，请重新核验" : "查看生成时的盲解及验算"}</summary>
              <p className="prose">{q.blindAnalysis}</p>
              <p>{q.verification || "未执行专项数值验算"}</p>
            </details>
          </>}
          <Fields
            fields={[
              ["stem", "题干", "area"],
              ["options", "选项", "area"],
              ["kind", "题型", [...kinds,"判断题","计算题","简答题","作图题","综合题"]],
              ["level", "难度", levels],
              ["chapter", "章节", chapterOptions(s.book, [q.chapter]), 1],
              ["points", "分值", "number"],
              ["answer", "答案", "area"],
              ["analysis", "解析", "area"],
            ]}
            value={q}
            set={(x) => show(items.map((v, j) => (i === j ? { ...x, edited: true } : v)))}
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
              return warn(Error("原错题关联不一致"));
            wait(true);
            try {
              const r = await api("/profiles/" + s.id + "/variant-drafts", {
                items, job,
              });
              go("题库管理", r.id);
            } catch (e) {
              warn(e);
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
    [studentStatus, setStudentStatus] = useState(""),
    [edit, open] = useState<any>(),
    [v, bump] = useState(0),
    [status, filter] = useState(""),
    [selection, pick] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const info = useData(sid ? "/students/" + sid : "", v);
  const s = info?.student;
  React.useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 6000);
    return () => clearTimeout(timer);
  }, [notice]);
  React.useEffect(() => {
    if (!info?.exams?.some((p) => p.status === "批改中")) return;
    let active = true;
    const timer = setInterval(async () => {
      try {
        const running = info.exams.filter((p) => p.status === "批改中");
        const results = await Promise.all(
          running.map((p) => api("/jobs/" + p.review.gradingJob)),
        );
        if (
          active &&
          results.some((j) => !["queued", "running"].includes(j.state))
        )
          done();
      } catch (e) {
        if (active) {
          clearInterval(timer);
          warn(e);
        }
      }
    }, 4000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [info]);
  function done() {
    refresh();
    bump((x) => x + 1);
  }
  const close = () => open(null);
  const [deleting, removeStudent] = useState<any>(null);
  const [deletingBusy, setDeletingBusy] = useState(false);
  async function confirmDelete() {
    if (!deleting || deletingBusy) return;
    setDeletingBusy(true);
    try {
      await api("/students/" + deleting.id, undefined, "DELETE");
      select(null);
      pick([]);
      close();
      removeStudent(null);
      done();
      message.success("学生及关联数据已删除");
    } catch (error) {
      warn(error);
    } finally {
      setDeletingBusy(false);
    }
  }
  const list = students.filter(
    (x) =>
      (!studentStatus || x.status === studentStatus) &&
      (x.name + x.number).includes(q),
  );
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
      {notice && (
        <div className="panel" role="status">
          {notice}
        </div>
      )}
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
              <select
                aria-label="学生状态"
                style={{ width: 130 }}
                value={studentStatus}
                onChange={(e) => setStudentStatus(e.target.value)}
              >
                <option value="">全部状态</option>
                {studentStatuses.map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
              <small>点击姓名查看完整档案</small>
            </div>
            <div className="studentScroll">
              <table>
                <thead>
                  <tr>
                    {[
                      "学生",
                      "年级 / 教材",
                      "状态",
                      "续费次数",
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
                        </td>
                        <td>{x.status}</td>
                        <td>{x.info?.renewals ?? 0}</td>
                        <td>
                          {x.lastScore == null
                            ? "—"
                            : x.lastScore + "/" + x.lastTotal}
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
                          <button
                            className="linkBtn"
                            onClick={() => open({ type: "student", s: x })}
                          >
                            编辑
                          </button>
                          <button
                            className="linkBtn"
                            style={{ color: "#c33748" }}
                            onClick={() => removeStudent(x)}
                          >
                            删除学生
                          </button>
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
                  onClick={() => removeStudent(s)}
                  style={{ color: "#c33748" }}
                >
                  删除学生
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
                    onClick={() =>
                      open({ type: s.stage === "初中" ? "intake" : "diagnose" })
                    }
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
                      {r.data.intake ? (
                        <IntakeReport
                          student={s.id}
                          r={r.data}
                          id={r.id}
                          name={s.name}
                          date={r.created.slice(0, 10)}
                        />
                      ) : (
                        <Report r={r.data} />
                      )}
                    </details>
                    {!r.data.intake && (
                      <a href={base + "/reports/" + r.id + "/exports"}>
                        下载诊断报告 Word ↓
                      </a>
                    )}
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
                    {p.review?.gradingError && (
                      <small role="alert">{p.review.gradingError}</small>
                    )}
                    {p.status === "批改中" && (
                      <button
                        onClick={async () => {
                          try {
                            await api(
                              "/jobs/" + p.review.gradingJob + "/cancel",
                              {},
                            );
                            done();
                          } catch (e) {
                            setNotice(e.message);
                          }
                        }}
                      >
                        取消批改
                      </button>
                    )}
                    <Downloads id={p.id} />
                    <button onClick={() => open({ type: "paper", p })}>
                      查看
                    </button>
                    <button
                      disabled={p.status === "批改中"}
                      className={p.status === "已归档" ? "linkBtn" : "primary"}
                      onClick={() => open({ type: "grade", p })}
                    >
                      {p.status === "已归档"
                        ? "批改详情"
                        : p.status === "批改中"
                          ? "后台批改中"
                          : p.status === "批改失败"
                            ? "重新批改"
                            : p.review?.answers
                              ? "查看批改"
                              : "批改"}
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
      {deleting && (
        <Modal
          open
          title={"删除学生 · " + deleting.name + "（" + deleting.number + "）"}
          onCancel={() => removeStudent(null)}
          onOk={confirmDelete}
          okText="永久删除"
          cancelText="取消"
          confirmLoading={deletingBusy}
          cancelButtonProps={{ disabled: deletingBusy }}
          okButtonProps={{ danger: true }}
          maskClosable={false}
          keyboard={!deletingBusy}
          closable={!deletingBusy}
        >
          <p>
            将永久删除该学生档案、课堂记录、试卷和答卷、成绩、诊断、错题、复查与巩固记录及相关附件。
          </p>
          <strong>删除后无法恢复，学生编号可重新使用。</strong>
        </Modal>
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
            renewals: 0,
            ...edit.s,
            ...edit.s?.info,
          }}
          fields={studentFields}
          close={close}
          submit={async (b) => {
            const { school, enrolled, score, total, target, memo } = b;
            const renewals = Number(b.renewals);
            if (!Number.isSafeInteger(renewals) || renewals < 0)
              throw Error("续费次数须为非负整数");
            if (
              !b.id &&
              students.some((x) => x.name === b.name) &&
              !confirm("已有同名学生，请确认编号后继续")
            )
              throw Error("已取消");
            await api("/students", {
              ...b,
              info: {
                ...edit.s?.info,
                school,
                enrolled,
                score,
                total,
                target,
                memo,
                renewals,
              },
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
      {edit?.type === "paper" && (
        <PaperView paper={edit.p} student={sid} close={close} />
      )}
      {edit?.type === "grade" && (
        <GradePicker
          setNotice={setNotice}
          initial={edit.p}
          student={edit.student || s}
          exams={edit.p ? info?.exams : undefined}
          close={close}
          done={done}
        />
      )}
      {edit?.type === "intake" && s && (
        <Intake
          key={s.id}
          s={s}
          exams={info.exams.filter((p) => p.draft && p.data?.items?.length)}
          close={close}
          done={done}
          legacy={() => open({ type: "diagnose" })}
        />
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
