import React from "react";

export const bankKinds = [
  "单选题",
  "多选题",
  "填空题",
  "判断题",
  "实验题",
  "计算题",
  "作图题",
  "简答题",
  "综合题",
];
const numerals =
  "一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四 十五 十六 十七 十八 十九 二十 二十一 二十二".split(
    " ",
  );

function volume(label: string, grade: string, first: number, titles: string[]) {
  const book =
    "人教版" + label.replaceAll(" ", "").replace(/^选修/, "选择性必修");
  return {
    label,
    stage: grade.startsWith("高") ? "高中" : "初中",
    grade,
    book,
    chapters: titles.map((name, i) => ({
      name,
      label: "第" + numerals[first + i - 1] + "章 " + name,
    })),
  };
}

export const volumes = [
  volume("八年级上册", "八年级", 1, [
    "机械运动",
    "声现象",
    "物态变化",
    "光现象",
    "透镜及其应用",
    "质量与密度",
  ]),
  volume("八年级下册", "八年级", 7, [
    "力",
    "运动和力",
    "压强",
    "浮力",
    "功和机械能",
    "简单机械",
  ]),
  volume("九年级全一册", "九年级", 13, [
    "内能",
    "内能的利用",
    "电流和电路",
    "电压 电阻",
    "欧姆定律",
    "电功率",
    "生活用电",
    "电与磁",
    "信息的传递",
    "能源与可持续发展",
  ]),
  volume("必修 第一册", "高一", 1, [
    "运动的描述",
    "匀变速直线运动的研究",
    "相互作用——力",
    "运动和力的关系",
  ]),
  volume("必修第二册", "高一", 5, [
    "抛体运动",
    "圆周运动",
    "万有引力与宇宙航行",
    "机械能守恒定律",
  ]),
  volume("必修 第三册", "高一", 9, [
    "静电场及其应用",
    "静电场中的能量",
    "电路及其应用",
    "电能 能量守恒定律",
    "电磁感应与电磁波初步",
  ]),
  volume("选修 第一册", "高二", 1, [
    "动量守恒定律",
    "机械振动",
    "机械波",
    "光",
  ]),
  volume("选修 第二册", "高二", 1, [
    "安培力与洛伦兹力",
    "电磁感应",
    "交变电流",
    "电磁振荡与电磁波",
    "传感器",
  ]),
  volume("选修 第三册", "高二", 1, [
    "分子动理论",
    "气体、固体和液体",
    "热力学定律",
    "原子结构和波粒二象性",
    "原子核",
  ]),
];

export const initialQuery = {
  page: 1,
  grade: volumes[0].grade,
  book: volumes[0].book,
  chapter: "",
};

function normalize(text: string) {
  return text
    .replace(/\s/g, "")
    .replace("选择性必修", "选修")
    .replace(/[-—–]+/g, "—");
}
function matchChapter(item: (typeof volumes)[number], title: string) {
  const end = title.indexOf("练习题");
  if (end < 0) return "";
  const text = normalize(title.slice(0, end));
  return (
    item.chapters.find(
      (c) => normalize(c.label) === text || normalize(c.name) === text,
    )?.name || ""
  );
}
export function importedCatalog(title: unknown) {
  const text = typeof title === "string" ? title : "";
  const label = text.split("人教版")[1] || "";
  const item = volumes.find((v) => normalize(v.label) === normalize(label));
  return {
    grade: item?.grade || "",
    book: item?.book || "",
    chapter: item ? matchChapter(item, text) : "",
  };
}

export function findVolume(book = "") {
  const aliases = {
    八上: "八年级上册",
    八下: "八年级下册",
    九全: "九年级全一册",
  };
  const name = normalize(book || "").replace(/^人教版/, "");
  return volumes.find((v) => normalize(v.label) === (aliases[name] || name));
}

export function chapterOptions(book: string, historic: string[] = []) {
  const current = findVolume(book);
  const options = (current?.chapters || []).map((c) => ({
    id: c.name,
    name: c.label,
  }));
  for (const name of historic) {
    if (!name || options.some((o) => o.id === name)) continue;
    const known = volumes
      .flatMap((v) => v.chapters)
      .find((c) => c.name === name);
    options.push({ id: name, name: known?.label || name });
  }
  return options;
}

export function BookFields({
  value,
  change,
  importing = false,
  withStage = false,
  withChapter = true,
  required = importing,
}: any) {
  const current = findVolume(value.book);
  function choose(next: (typeof volumes)[number]) {
    change({
      grade: next.grade,
      book: next.book,
      ...(withStage ? { stage: next.stage } : {}),
      ...(withChapter
        ? {
            chapter:
              importing && typeof value.meta?.pageTitle === "string"
                ? matchChapter(next, value.meta.pageTitle)
                : "",
          }
        : {}),
    });
  }
  const legacy = !current && value.book;
  return (
    <>
      {withStage && (
        <label>
          学段
          <select
            required
            value={value.stage || current?.stage || ""}
            onChange={(e) =>
              choose(volumes.find((v) => v.stage === e.target.value)!)
            }
          >
            <option disabled value="">
              请选择学段
            </option>
            {Array.from(new Set(volumes.map((v) => v.stage))).map((stage) => (
              <option key={stage}>{stage}</option>
            ))}
          </select>
        </label>
      )}
      <label>
        年级
        <select
          required
          value={current?.book || value.book || ""}
          onChange={(e) => choose(findVolume(e.target.value)!)}
        >
          {!current && (
            <option disabled value={value.book || ""}>
              {legacy ? value.grade + " · " + value.book : "请选择年级"}
            </option>
          )}
          {volumes.map((v) => (
            <option key={v.book} value={v.book}>
              {v.label}
            </option>
          ))}
        </select>
      </label>
      <label>
        教材
        <select required defaultValue="人教版">
          <option>人教版</option>
        </select>
      </label>
      {withChapter && (
        <label>
          章节
          <select
            required={required}
            disabled={!current && !legacy}
            value={value.chapter || ""}
            onChange={(e) => change({ chapter: e.target.value })}
          >
            <option value="" disabled={required}>
              {required ? "请选择章节" : "全部章节"}
            </option>
            {chapterOptions(value.book, [value.chapter]).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
      )}
    </>
  );
}
