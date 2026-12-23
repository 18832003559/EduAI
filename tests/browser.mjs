import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import assert from "node:assert/strict";
const dir = mkdtempSync(join(tmpdir(), "eduai-test-"));
const pass = randomBytes(24).toString("hex");
const server = spawn(
  "python",
  [
    "-u",
    "-c",
    `
import os,socket,uvicorn
from services.api.init import bootstrap
from services.api.main import app
bootstrap("test",os.environ.pop("TEST_PASS"))
s=socket.socket()
s.bind(("127.0.0.1",0))
print(s.getsockname()[1])
uvicorn.Server(uvicorn.Config(app,log_level="error")).run(sockets=[s])
`,
  ],
  {
    env: {
      ...process.env,
      EDUAI_DATA: dir,
      DATABASE_URL: "sqlite:///" + join(dir, "test.db"),
      TEST_PASS: pass,
    },
    stdio: ["ignore", "pipe", "inherit"],
  },
);
let browser;
try {
  const port = await new Promise((resolve, reject) => {
    server.stdout.once("data", (d) => resolve(String(d).trim()));
    server.once("exit", () => reject(Error("Test server stopped")));
  });
  const host = "http://127.0.0.1:" + port;
  browser = await chromium.launch({
    channel: process.env.EDUAI_BROWSER || "msedge",
    headless: true,
    args: ["--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage({
    viewport: { width: 1360, height: 850 },
  });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (r) => {
    if (r.status() >= 400 && !r.url().endsWith("/me"))
      console.log(r.status(), r.url());
  });
  await page.goto(host);
  const click = async (name) =>
    page.getByRole("button", { name, exact: true }).first().click();
  const inputs = page.locator("form input");await inputs.first().waitFor();assert.equal(await inputs.count(),2);
  for (const [i, v] of ["test", pass].entries())
    await inputs.nth(i).fill(v);
  await click("登录");
  await page.locator("aside").waitFor();
  const seed = async (path, data) => {
    const resp = await page.request.post(host + "/api/v1/" + path, {
      data,
      headers: { "X-EduAI": "1" },
    });
    assert.equal(resp.status(), 200);
  };
  for (let i = 1; i <= 8; i++)
    await seed("students", {
      name: "学生" + i,
      number: "S00" + i,
      book: "八上",
      stage: "初中",
      grade: "八年级",
      status: "在读",
    });
  for (let i = 1; i <= 6; i++)
    await seed("questions", {
      stem: "速度" + i,
      kind: "应用题",
      chapter: "机械运动",
      level: "简单",
      grade: "八年级",
      book: "八上",
      answer: "2",
      verified: true,
      points: 5,
    });
  await click("学生管理");
  await page.getByText("学生8", { exact: true }).waitFor();
  await click("题库管理");
  await click("＋ 加入已选");
  await click("预览与出卷");
  const box = page.locator(".names");
  await box.waitFor();
  assert.equal(await box.locator("button").count(), 8);
  assert.equal(await box.evaluate((e) => e.clientHeight), 220);
  const y = await page.evaluate(() => scrollY);
  await box.hover();
  await page.mouse.wheel(0, 900);
  await page.waitForTimeout(300);
  assert.equal(await page.evaluate(() => scrollY), y);
  await page.getByPlaceholder("搜索学生姓名或编号").fill("S001");
  await box.locator("button").click();
  await page
    .locator(".sheet")
    .getByText(/姓名 学生1/)
    .waitFor();
  await click("确认出卷");
  await click("待批改");
  await click("批改");
  await page.locator(".ant-modal input[type=number]").fill("1");
  await page.getByText("已复核", { exact: true }).click();
  await click("添加巩固");
  await click("确认归档");
  await click("批改详情");
  await page.locator(".ant-modal-close").click();
  await click("错题本");
  await page
    .getByText("待复测", { exact: true })
    .filter({ visible: true })
    .first()
    .waitFor();
  await click("重点巩固");
  await page.locator("article").waitFor();
  for (const name of [
    "技能",
    "知识库",
    "模型配置",
    "Token 检测",
    "用户管理",
    "3D 实验室",
    "工作台",
  ]) {
    await click(name);
    if(name==="用户管理"){
      await click("新增教师")
      const form=page.locator(".ant-modal form")
      await form.waitFor()
      assert.equal(await form.locator("select").count(),0)
      for(const [i,value] of ["测试教师","teacher-demo",pass].entries())await form.locator("input").nth(i).fill(value)
      await click("保存")
      await page.getByText("teacher-demo · 教师",{exact:true}).waitFor()
    }
    if (name === "3D 实验室") {
      const lab = page
        .locator(".edu-lab")
        .filter({ has: page.locator("canvas") });
      await lab.locator("canvas").waitFor({ timeout: 15000 });
      await lab.getByText("杠杆平衡", { exact: true }).waitFor();
      await lab.locator("input").first().press("ArrowRight");
      await lab.getByText("左侧力矩较大", { exact: true }).waitFor();
      await click("开始");
      const angle = lab.locator(".line span span");
      await page.waitForFunction(
        () =>
          parseFloat(
            document.querySelector(".edu-lab .line span span").textContent,
          ) > 0,
      );
      await click("暂停");
      const value = await angle.innerText();
      await page.waitForTimeout(180);
      assert.equal(await angle.innerText(), value);
      await click("重置");
      await lab.getByText("0.0°", { exact: true }).waitFor();
      const buttons = page.locator("[data-scene]");
      await page.locator('[data-scene="Collision"]').waitFor();
      assert.equal(await buttons.count(), 55);
      const ids = new Set(["engine-lever"]);
      for (const button of await buttons.all()) {
        if ((await button.getAttribute("data-scene")) === "lever-balance")
          continue;
        await button.click();
        const result = page.locator("div[data-engine]");
        await result.waitFor();
        ids.add(await result.getAttribute("data-engine"));
      }
      assert.equal(ids.size, 22);
      console.log("55 scenes, 22 engines OK");
      console.log("PhysicsOS lever: balance, rotation, pause and reset OK");
    }
    await page.waitForTimeout(300);
  }
  await page.setViewportSize({ width: 390, height: 850 });
  await page.waitForTimeout(300);
  assert(
    await page.evaluate(() => document.documentElement.scrollWidth <= 390),
  );
  assert.deepEqual(errors, []);
  console.log("browser workflow OK");
} finally {
  await browser?.close();
  server.kill();
}
