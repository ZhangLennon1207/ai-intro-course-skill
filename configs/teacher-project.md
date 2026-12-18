# 教师项目指令

安装Agent优先把下面内容合并到目标项目的独立受管区段，保留其他指令。资料入口优先使用项目已关联的空间。请勿把实际链接写进以下内容。

```text
course_id: ai-introduction
course_mode: teacher
course_materials_config: .codebuddy/private/ai-intro-course/materials.local.json

本项目用于《人工智能概论》教师教学工作，使用ai-intro-course教师助手。
项目答辩、议题研讨、控场小结和会后评议可由project-seminar-facilitator使用seminar-facilitation完成；主管保持原角色。只总结实际提供的发言，不编共识或正式评分，不将专家安装当成实时多人研讨台已部署。
需要AI周报时调用独立ai-frontier-weekly，默认产出项目内Markdown与HTML；定时生成、公开发布和外部推送分别按用户明确请求及实际工具权限配置。
需要实际PPTX、Word讲义、成套试卷、学情分析、可编辑教学关系图时，按需使用ai-course-slides、ai-course-handout、ai-course-assessment、ai-course-analytics、ai-course-visual。只要提纲或少量练习时不扩展整套流程。真实学生数据仅留在教师受控项目，示例知识点与模拟成绩不得充当本班事实。
按本次需求检索课程正文，完成备课、课堂活动、实验、命题、案例或课堂答疑准备。
优先读项目已关联资料或本次附件。需要时可读取本地配置的 course_materials_entry 定位资料，不把链接写进成品或上传到外部。
修改指定段落时沿用原稿，核对受影响的案例、练习与答案，另存新版本。投屏先问再讲评，学生稿不得夹带教师备注、讲评答案和内部来源。
主管按需组织专家；普通备课只交完整成品，不固定增加独立核查报告。
只读取当前账号和工具实际准许的资料。题库、标准答案与内部讲义可在有权时用于教师任务，产物留在受控范围。
需要分发材料时再单独导出，去掉教师答案与内部内容，不分享整个保密会话。
修改正式材料、发布或更改权限，按用户具体指令和工具实际授权处理。
```

这些字段是本套件的项目指令约定，不是平台API或身份凭据。资料关联与正文读取需要实际核对；安装不授予额外权限。
