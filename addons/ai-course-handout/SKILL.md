---
name: ai-course-handout
display_name: 课程讲义编写
display_name_en: Course Handout Production
description: 将课程正文、课件故事板或章节内容制作成实际Word讲义时使用。输出教师参考版与去除练习答案的分发版，可保留来源和知识点编号；普通课堂解释不必启动文档生成。
description_zh: 生成可编辑Word讲义，分开教师答案与学生分发内容，并保留来源对应。
description_en: Produce editable Word handouts with separate teacher answers and student-facing files from verified teaching material.
version: 1.6.1
author: 人工智能概论课程组
---

# 课程讲义编写

服务教师制作讲义；“学生版”指教师要分发的文件，不是另设学生项目或身份模式。按本次要求交付教师版、学生版或两版，未要求分发时不强制另做学生版。复用当前主题、受众和资料，必要输入缺失时再补齐，不重复询问已提供内容。

### 先判断文件用途

只要短练习单、课堂任务纸或附答案的活动时，按[短练习单示例](assets/sample-worksheet.json)构造材料。设置 `meta.kind` 为 `worksheet`。每节写 `title`、学生任务 `task`、必要原文 `materials` 和实际题目 `exercises`。题号用 `id`，题干与教师回答分别用 `q`、`answer`。题量按教师要求，不强加概念、反例或整章小结。要求教师答案时使用同一份输入另存教师版。

短练习单采用 A4 纸，页首标明“学生练习单”或“教师参考”。学生文件每题留两行手写空间。导出后检查学生能否仅凭纸上内容完成任务，原文、题干、题号和作答区域是否齐全。材料较长时按打印预览调整分页，避免题目和答题区域分开。

整章讲义再使用下面的五段结构。两种用途共用同一导出命令。示例仅展示字段，不能代替本次课程正文。

1. 按[课程依据](references/course-context.md)取得正文，确认本次范围。使用已有故事板时，可运行 `from_slides.py 故事板.json -o outputs/v01/讲义骨架.json` 形成待补齐的内部稿，结合教学目标补写为 `outputs/v01/讲义源.json`，不要直接照抄 PPT 讲稿。
2. 采用 `assets/sample-handout.json` 的结构：每节有主要结论、概念及边界、正反例、易错点、分层练习；明确题面和`answer`字段。样例是演示资料，不能当作当前课程权威或核过页码的依据。
3. 符号、案例与解释按实际读到的来源核对，补充内容注明自拟或来源。默认版式见[讲义样式](references/handout-style.md)，用户提供模板或排版要求时优先遵从；这些默认值不是学校规定。
4. 跨课件、讲义、出题和学情统一使用当前项目的知识点映射。显式提供 `--kp "实际编码表.csv"`，CSV列至少为`kp_id,name`，可加`section,order`。没有表时保留输入中的名称和编号，不自动套用单元3；`assets/knowledge-points-example.csv`只供结构示例。
5. 从项目目录运行，`<SKILL_DIR>`替换为真实安装位置：

```text
python "<SKILL_DIR>/scripts/build_handout.py" "outputs/v01/讲义源.json" -o "outputs/v01/讲义-教师版.docx" --md "outputs/v01/讲义-教师版.md" --strict
python "<SKILL_DIR>/scripts/build_handout.py" "outputs/v01/讲义源.json" -o "outputs/v01/讲义-学生版.docx" --student --strict
```

从课件转讲义时，对照 `_source_pages` 里的原页和 `_material` 里的双栏、表格、小结逐项核对。图注无法代替原图。看完 `_todo` 和 `_coverage_missing` 再补充解释与题目。只交付已写好的文件，转换骨架和教师答案留在内部。改稿另存 v02，避免覆盖上一版。

`--student` 默认省略 `sources` 和 `references` 中的内部定位信息，也省略 `teacher_only: true` 的节与练习。可发给学生的引用请单独填写每节 `public_sources` 和顶层 `public_references`，格式与教师来源相同。

需要编码校验时两条命令都加同一个 `--kp`。单独要 Markdown 时只给 `--md` 目标路径。学生文件省略教师参考答案。若正文与一段较长的完整答案重复，程序会停止导出并提示核对。引文与答案相同时，请在教师回答中写清判断及依据，并保留必要的原文材料。短答案、改写后的提示以及图片内容仍须人工复核。

6. 整章讲义检查五段结构，短练习单检查任务、材料、题号和书写空间。两种文件都要检查实际正文、来源及打印预览。无法渲染时说明未检查排版。制作讲义时保留原有课程成绩、学时和考场携带规则。

输出只写项目工作目录，保留原件。默认内部交教师，需要分发时再检查答案、文件属性、备注及个人信息，见[分发检查](references/deid-rules.md)。依赖是 `requirements.txt` 中的python-docx；在项目虚拟环境按需安装，不在Skill加载时自动改环境。
