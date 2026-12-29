import React, { useEffect, useState } from "react";
import { Select } from "antd";
import { api, warn } from "./shared";

type Point = { id: string; name: string; stage: string; count: number };

export function rangeError(value: any) {
  const { difficultyMin: min, difficultyMax: max } = value;
  const valid = (v: any) =>
    v == null ||
    v === "" ||
    /^(?:0?(?:\.\d{1,5})?|1(?:\.0{1,5})?)$/.test(String(v));
  if (!valid(min) || !valid(max)) return "系数范围为 0–1，最多五位小数";
  if (min !== "" && max !== "" && Number(min) > Number(max))
    return "最低系数不能超过最高系数";
  return "";
}

export function selectionParams({ selectedPoints = [], ...rest }: any) {
  return { ...rest, knowledgePointIds: selectedPoints.map((p: Point) => p.id) };
}

function lookupParams(value: any, compose: boolean) {
  const params = new URLSearchParams();
  for (const key of [
    "grade",
    "book",
    "chapter",
    "scope",
    "level",
    "kind",
    "state",
    "q",
    "difficultyMin",
    "difficultyMax",
  ]) {
    if (value[key] != null && value[key] !== "")
      params.set(key, String(value[key]));
  }
  if (compose) {
    params.set("compose", "1");
    for (const chapter of value.chapters) params.append("chapters", chapter);
  }
  return params;
}

export async function matchProposal(req: any, proposal: any) {
  const names = proposal.knowledgePoints ?? [];
  if (
    !Array.isArray(names) ||
    names.length > 30 ||
    names.some((n) => typeof n !== "string" || !n.trim())
  )
    throw Error("请核对 AI 返回的知识点");
  const next = {
    ...req,
    chapters: proposal.chapters.length ? proposal.chapters : req.chapters,
    difficultyMin: proposal.difficultyMin ?? req.difficultyMin,
    difficultyMax: proposal.difficultyMax ?? req.difficultyMax,
  };
  if (rangeError(next)) throw Error(rangeError(next));
  const params = lookupParams(next, true);
  params.set("exact", "true");
  if (names.length) {
    next.selectedPoints = [];
    for (const name of new Set<string>(names)) {
      params.set("term", name);
      const options: Point[] = await api("/questions/points?" + params);
      if (options.length !== 1)
        throw Error("当前范围无法唯一匹配“" + name + "”，请手动选择知识点");
      next.selectedPoints.push(options[0]);
    }
  }
  return next;
}

export function PointInput({
  value,
  change,
  compose = false,
  edit = false,
}: any) {
  const [term, setTerm] = useState("");
  const [options, setOptions] = useState<Point[]>([]);
  const [hint, setHint] = useState("输入关键词查找知识点");
  const params = lookupParams(edit ? { grade: value.grade } : value, compose);
  params.set("term", term.trim());
  const url =
    term.trim() && !rangeError(value) ? "/questions/points?" + params : "";
  useEffect(() => {
    setOptions([]);
    if (!url) {
      setHint("输入关键词查找知识点");
      return;
    }
    let active = true;
    setHint("正在查找…");
    const timer = setTimeout(async () => {
      try {
        const found = await api(url);
        if (active) {
          setOptions(found);
          setHint("当前范围没有匹配的知识点");
        }
      } catch {
        if (active) {
          setHint("");
          warn("查询失败，请重新输入");
        }
      }
    }, 300);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [url]);
  const selected: Point[] = value.selectedPoints || [];
  const keepSearch = !edit && !compose;
  return (
    <Select
      className="pointInput"
      aria-label="知识点"
      mode={edit ? "tags" : "multiple"}
      showSearch
      allowClear
      autoClearSearchValue={!keepSearch}
      onBlur={keepSearch ? () => setTerm("") : undefined}
      onClear={keepSearch ? () => setTerm("") : undefined}
      filterOption={false}
      searchValue={term}
      onSearch={setTerm}
      placeholder={edit ? "输入知识点，回车新增" : "输入关键词搜索，可多选"}
      notFoundContent={hint}
      tokenSeparators={edit ? ["，", "、", ","] : undefined}
      options={options.map((p) => ({
        value: edit ? p.name : p.id,
        label: p.name,
        point: p,
      }))}
      optionRender={({ data }) => (
        <div className="pointOption">
          {data.label}
          {data.point && (
            <small>
              {data.point.stage} · {data.point.count} 道
            </small>
          )}
        </div>
      )}
      labelRender={({ value: id, label }) =>
        edit ? label || id : selected.find((p) => p.id === id)?.name || label
      }
      value={edit ? value.knowledgePoints || [] : selected.map((p) => p.id)}
      onChange={(ids) => {
        if (!keepSearch) setTerm("");
        if (edit) change({ knowledgePoints: ids });
        else
          change({
            selectedPoints: ids
              .map((id) => [...selected, ...options].find((p) => p.id === id))
              .filter(Boolean),
          });
      }}
    />
  );
}

export function QuestionFilters({ value, change, compose = false }: any) {
  return (
    <div className="questionFilters">
      <div className="row">
        <small>难度系数</small>
        {["difficultyMin", "difficultyMax"].map((key, i) => (
          <React.Fragment key={key}>
            {i === 1 && <span>至</span>}
            <input
              type="number"
              min="0"
              max="1"
              step="0.01"
              aria-label={i ? "最高系数" : "最低系数"}
              placeholder={i ? "1.00" : "0.00"}
              value={value[key] ?? ""}
              onBlur={() => {
                const error = rangeError(value);
                if (error) warn(error);
              }}
              onChange={(e) => change({ [key]: e.target.value })}
            />
          </React.Fragment>
        ))}
      </div>
      {compose && (
        <div className="row">
          <small>知识点</small>
          <PointInput value={value} change={change} compose={compose} />
        </div>
      )}
    </div>
  );
}
