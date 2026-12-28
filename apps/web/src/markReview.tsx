import React from "react";
import { Formula } from "./shared";

export function Reference({ text }: any) {
  const value = String(text || "暂无")
    .split("$")
    .map((s, i) =>
      i % 2
        ? s
        : s.replace(
            /(?:[a-zA-Z]\s*=\s*)?\\frac\{[^{}]*\}\{[^{}]*\}/g,
            (m) => "$" + m + "$",
          ),
    )
    .join("$");
  return (
    <div>
      <b>参考答案</b>
      <Formula text={value} />
    </div>
  );
}

export function noAnswer(value) {
  return /^(?:××|XX|空白|未作答)[。.!！]?$/.test(String(value ?? "").trim());
}
export function reviewChange(x, flag, checked) {
  const empty = !String(x.answer ?? "").trim() || noAnswer(x.answer);
  if (checked && empty && (flag === "reviewed" || x.status)) {
    return { [flag]: true, score: 0 };
  }
  return { [flag]: checked };
}

export function ReviewAll({ answers, flag, update, disabled = false }: any) {
  const checked = answers.every((x) => x[flag]);
  return (
    <button
      type="button"
      disabled={disabled || !answers.length}
      onClick={() =>
        update(
          answers.map((x) => ({ ...x, ...reviewChange(x, flag, !checked) })),
        )
      }
    >
      {checked ? "取消全部复核" : "全部已复核"}
    </button>
  );
}
