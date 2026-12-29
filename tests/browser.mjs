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
from services.worker.run import run_once
from packages.ai_core import gateway
from services.api.db import Session,engine,add,models,orgs,one
from unittest.mock import patch
import json
@app.post("/__test_grade")
def test_grade():
    with Session(engine) as db, db.begin():
        for vision in (True,False):
            add(db,models,org=one(db,orgs)["id"],enabled=True,name="mock"+str(vision),data=dict(vision=vision,backup=False,features="阅卷" if vision else "诊断",roles={}))
    def complete(m,content):
        return dict(choices=[dict(message=dict(content=json.dumps(dict(items=[dict(no="1",answer="B",score=1,reason="test"),dict(no="9",answer="越界",score=5,reason="越界")]))))])
    with patch.object(gateway,"complete",side_effect=complete):
        return run_once()
app.router.routes.insert(0, app.router.routes.pop())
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
  await seed("students",{name:"删除测试",number:"remove-test",book:"八上",stage:"初中",grade:"八年级",status:"在读"});
  await click("学生管理");
  const removeRow = page.locator(".studentScroll tbody tr").filter({hasText:"删除测试"});
  await removeRow.getByRole("button",{name:"删除学生"}).click();
  await page.getByRole("button",{name:/取\s*消/}).click();
  await page.locator(".ant-modal").waitFor({state:"hidden"});
  await removeRow.getByRole("button",{name:"删除学生"}).click();
  await click("永久删除");
  await removeRow.waitFor({state:"detached"});
  await page.getByText("学生8", { exact: true }).waitFor();
  const studentRow = page.locator(".studentScroll tbody tr").filter({hasText:"学生8"});
  await studentRow.getByRole("button",{name:"编辑",exact:true}).click();
  const renewal = page.locator(".ant-modal").getByLabel(/续费次数/);
  assert.equal(await renewal.inputValue(), "0");
  await renewal.fill("3");
  await page.locator(".ant-modal").getByLabel(/状态/).selectOption("暂停");
  await click("保存");
  await studentRow.getByText("暂停",{exact:true}).waitFor();
  assert.equal(await studentRow.locator("td").nth(3).innerText(),"3");
  const statusFilter = page.getByLabel("学生状态");
  await statusFilter.selectOption("暂停");
  assert.equal(await page.locator(".studentScroll tbody tr").count(),1);
  await statusFilter.selectOption("结课");
  await page.getByText("暂无匹配学生").waitFor();
  await statusFilter.selectOption("");
  await studentRow.getByRole("button",{name:"编辑",exact:true}).click();
  await page.locator(".ant-modal").getByLabel(/状态/).selectOption("在读");
  await click("保存");
  await studentRow.getByText("在读",{exact:true}).waitFor();
  await click("题库管理");
  await click("加入试卷");
  await page.locator(".bankCard").getByText("已加入", {exact:true}).first().waitFor();
  await click("工作台");
  await page.getByText("组卷草稿 · 1", {exact:true}).waitFor();
  await click("题库管理");
  await click("清空");
  await page.getByText("撤销清除", {exact:true}).waitFor();
  const draftsLoaded = page.waitForResponse(r => r.url().endsWith("/api/v1/drafts") && r.request().method() === "GET");
  await click("工作台");
  await (await draftsLoaded).finished();
  await page.waitForTimeout(200);
  assert.equal(await page.getByText(/组卷草稿/).count(), 0);
  await click("题库管理");
  await click("加入试卷");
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
  await page.getByText("开始自动批卷", {exact:true}).waitFor();
  await page.locator(".eduMark summary").click();
  await page.locator(".eduMark textarea").fill("1. B");
  await click("开始自动批卷");
  await page.getByText("后台批改中",{exact:true}).waitFor();
  await page.request.post(host+"/__test_grade",{headers:{"X-EduAI":"1"}});
  await page.getByText("查看批改",{exact:true}).waitFor({timeout:12000});
  await click("查看批改");
  assert.equal(await page.locator(".eduMark .markBox textarea").inputValue(),"B");
  const bulk = page.locator(".eduMark .markSummary").getByText("全部已复核", {exact:true});
  const checked = page.locator(".eduMark").getByRole("checkbox", { name:"已复核", exact:true });
  await bulk.click();
  assert.ok(await checked.isChecked());
  await click("取消全部复核");
  assert.ok(!(await checked.isChecked()));
  await bulk.click();
  await page.getByText("取消全部复核",{exact:true}).waitFor();
  const scoreInput = page.locator(".eduMark input[type=number]");
  const originalScore = await scoreInput.inputValue();
  await scoreInput.fill("");
  await checked.check();
  await click("确认成绩并归档错题");
  assert.match(await page.locator(".markSummary [role=alert]").innerText(), /尚未评分/);
  await scoreInput.fill(originalScore);
  await checked.check();
  await click("添加巩固");
  await click("确认成绩并归档错题");
  await click("批改详情");
  await page.locator(".ant-modal-close").click();
  await page.locator(".ant-modal").waitFor({ state: "hidden" });
  await click("查看");
  const paperModal = page.locator(".ant-modal").filter({ hasText: "查看试卷" });
  await paperModal.locator(".sheet").getByText(/速度/).waitFor();
  assert.match(await paperModal.locator(".sheet").innerText(), /满分 5 分/);
  await paperModal.locator(".ant-modal-close").click();
  await paperModal.waitFor({ state: "hidden" });
  await click("错题本");
  await page
    .getByText("待复测", { exact: true })
    .filter({ visible: true })
    .first()
    .waitFor();
  const variantsButton = page.getByRole("button", { name: /AI 变式组卷/ });
  assert(await variantsButton.isDisabled());
  await click("全选当前");
  await variantsButton.click();
  const variantsDialog = page.locator(".ant-modal:visible");
  for (const mode of ["基础巩固","同类变式","逆向变式","情景迁移","综合提升"]) {
    await variantsDialog.getByLabel("变式模式").selectOption(mode);
    await variantsDialog.getByLabel("每道错题生成数量").selectOption("2");
    await variantsDialog.getByText(/预计生成/).waitFor();
  }
  await variantsDialog.locator(".ant-modal-close").click();
  await variantsDialog.waitFor({state:"hidden"});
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
    if (name === "技能") {
      await click("＋ 添加技能");
      const form = page.locator(".ant-modal form");
      await form.getByLabel(/应用功能/).selectOption("阅卷评分");
      await form.getByLabel(/名称/).fill("理科通用评分测试");
      await form.locator("input[type=file]").setInputFiles("skills/science-grading-v1.2.zip");
      await form.getByText(/解析成功，待保存.*science-grading-v1.2.zip/).waitFor();
      const section = form.getByLabel(/编辑评分规则与案例/);
      await section.selectOption("学科规则/物理/SKILL.md");
      assert.match(await form.locator("textarea").inputValue(), /物理专项/);
      await form.getByLabel("启用", {exact:true}).check();
      await click("保存");
      await page.getByText("理科通用评分测试",{exact:true}).waitFor();
      await click("编辑与版本");
      await form.getByText(/已保存.*science-grading-v1.2.zip/).waitFor();
      await section.selectOption("学科规则/物理/SKILL.md");
      await form.locator("textarea").fill("# 物理专项\\n测试更新");
      await click("保存");
      await page.getByText("v2",{exact:true}).waitFor();
      await click("编辑与版本");
      await section.selectOption("学科规则/物理/SKILL.md");
      assert.match(await form.locator("textarea").inputValue(), /测试更新/);
      await click("取消");
    }
    if(name==="用户管理"){
      await click("新增教师")
      const form=page.locator(".ant-modal form")
      await form.waitFor()
      assert.equal(await form.locator("select").count(),0)
      for(const [i,value] of ["测试教师","teacher-demo",pass].entries())await form.locator("input").nth(i).fill(value)
      await click("保存")
      await page.getByText("teacher-demo · 教师",{exact:true}).waitFor()
    }
    if (name === "模型配置") {
      await click("功能模型分配");
      const pick = page.getByLabel("阅卷主模型");
      await pick.waitFor();
      const labels = await pick.locator("option").allInnerTexts();
      assert(labels.some((x) => x.includes("mockFalse")), labels.join("|"));
      assert(labels.some((x) => x.includes("mockTrue")), labels.join("|"));
      assert(labels.some((x) => x.includes("（非视觉）")), labels.join("|"));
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
